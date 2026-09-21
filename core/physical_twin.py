"""
Physical Twin Layer (Phase 3).
Computes continuous physical state (rx power, OSNR, link quality) for every
link in the topology, so a fault becomes "fault -> state -> alarm" instead of
"fault -> alarm". Built on top of core/physics.py (OpticalPhysics).

Each link gets a deterministic fiber length and span/amplifier layout derived
from a seed, so the same episode seed always reproduces the same baseline.
Impairments are mapped from intervention scenarios: all ten physical-layer
scenarios (S01-S10) have an impairment mapping; S08/S09 are logical failures
with no optical effect. The mapping itself lives in core/scenario_registry.py
(single source of truth) and is re-exported here. Alarm-derivation thresholds
come from config.config.get_thresholds() (single authority).

The twin is the single authority on physical state: the engine computes the
state under cumulative impairments, and `extract_context` packages the
decision material (measured values + threshold checks) that the alarm
propagator uses to derive alarms from state.

Physical model stage A additions:
- Per-channel DWDM dimension: each link carries `channel_count` channels whose
  rx power / OSNR differ from the aggregate by a deterministic offset (EDFA
  gain tilt across the band + per-channel mux/connector insertion-loss
  variation). `channel_states()` exposes the per-channel view; aggregate link
  state is unchanged, so dossier snapshots stay compact.
- "gain_cascade" impairment kind (S07 pump failure): the gain loss hits the
  incident links like "node_tx", and additionally cascades downstream as an
  OSNR-only penalty (downstream amplifiers restore launch power but cannot
  restore OSNR), decaying per hop up to `cascade_max_depth`.
"""

import math
import random
from typing import Dict, List, Optional, Any, Tuple

from config.config import get_thresholds
from core.alarm_processing import margin_db
from core.physics import OpticalPhysics
# Re-exported from the scenario registry (single source of truth); the
# existing `from core.physical_twin import SCENARIO_IMPAIRMENTS` path keeps working.
from core.scenario_registry import SCENARIO_IMPAIRMENTS, STATE_GATED_SCENARIOS

# Received power assigned when a link is cut (far below any LOS threshold)
CUT_RX_POWER_DBM = -60.0


class PhysicalTwin:
    """
    Computes baseline and impaired physical state for a network graph.

    Args:
        graph: networkx Graph of the current topology
        tx_power_dbm: launch power per link
        link_length_range_km: (min, max) fiber length assigned per link
        span_length_km: fiber span length between amplifiers
        seed: seed for deterministic link-length assignment
        thresholds: state->alarm thresholds (defaults to config's default tier)
        channel_count: DWDM channels per link (stage A per-channel model)
        gain_tilt_db: EDFA gain tilt, edge-to-edge across the band
        channel_variation_db: per-channel insertion-loss variation amplitude (±)
        cascade_max_depth: downstream hops a gain_cascade OSNR penalty reaches
        cascade_osnr_decay: per-hop decay factor of the cascade OSNR penalty
    """

    def __init__(self, graph, tx_power_dbm: float = 0.0,
                 link_length_range_km: Tuple[float, float] = (40.0, 120.0),
                 span_length_km: float = 80.0, seed: int = 0,
                 thresholds: Optional[Dict[str, float]] = None,
                 channel_count: int = 40,
                 gain_tilt_db: float = 2.0,
                 channel_variation_db: float = 0.5,
                 cascade_max_depth: int = 3,
                 cascade_osnr_decay: float = 0.6,
                 measurement_noise_std_db: float = 0.3,
                 measurement_quant_step_db: float = 0.1):
        self.graph = graph
        self.thresholds = dict(thresholds) if thresholds else get_thresholds()
        self.physics = OpticalPhysics(self.thresholds)
        self.tx_power_dbm = tx_power_dbm
        self.span_length_km = span_length_km
        self.channel_count = channel_count
        self.gain_tilt_db = gain_tilt_db
        self.channel_variation_db = channel_variation_db
        self.cascade_max_depth = cascade_max_depth
        self.cascade_osnr_decay = cascade_osnr_decay
        self.measurement_noise_std_db = measurement_noise_std_db
        self.measurement_quant_step_db = measurement_quant_step_db
        # Stage D measurement readouts are drawn from their own seeded stream
        self._measure_rng = random.Random(seed * 7919 + 13)

        rng = random.Random(seed)
        lo, hi = link_length_range_km
        self.link_lengths: Dict[Tuple[str, str], float] = {}
        keys = []
        for u, v in sorted(graph.edges()):
            key = (str(u), str(v)) if str(u) <= str(v) else (str(v), str(u))
            keys.append(key)
            self.link_lengths[key] = round(rng.uniform(lo, hi), 1)
        # Channel variations are drawn after all link lengths so the seeded
        # link-length stream is identical to the pre-channel-model one
        self._channel_variation: Dict[Tuple[str, str], List[float]] = {}
        for key in keys:
            v_db = channel_variation_db
            self._channel_variation[key] = [
                round(rng.uniform(-v_db, v_db), 3) for _ in range(channel_count)
            ]
        self._key_by_link_id = {f"{k[0]}-{k[1]}": k for k in self.link_lengths}

    def _link_key(self, u: str, v: str) -> Tuple[str, str]:
        return (u, v) if u <= v else (v, u)

    # ------------------------------------------------------------------
    # Measurement model (stage D): telemetry != truth
    # ------------------------------------------------------------------

    def _measure_value(self, value: float) -> float:
        """Telemetry reading of a true value: Gaussian readout noise plus
        quantization to the telemetry step. Deterministic per twin seed."""
        noise = (self._measure_rng.gauss(0.0, self.measurement_noise_std_db)
                 if self.measurement_noise_std_db > 0 else 0.0)
        step = self.measurement_quant_step_db
        if step > 0:
            return round(round((value + noise) / step) * step, 2)
        return round(value + noise, 2)

    # ------------------------------------------------------------------
    # Per-channel DWDM model (stage A)
    # ------------------------------------------------------------------

    def channel_offset_db(self, key: Tuple[str, str], channel: int) -> float:
        """Deterministic per-channel offset from the link aggregate, in dB.

        Combines a linear EDFA gain tilt across the band (Ch1 lowest,
        ChN highest, edge-to-edge `gain_tilt_db`) with a seeded per-channel
        insertion-loss variation. `channel` is 1-based (Ch1..ChN).
        """
        n = self.channel_count
        tilt = self.gain_tilt_db * ((channel - 1) / (n - 1) - 0.5) if n > 1 else 0.0
        return tilt + self._channel_variation[key][channel - 1]

    def channel_states(self, link_state: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Per-channel rx power / OSNR / threshold checks for one link state.

        The offset moves the channel's signal power; ASE is ~unchanged, so
        OSNR moves by the same dB amount as the power. Threshold checks run
        on measured telemetry values (stage D measurement model).
        """
        key = self._key_by_link_id[link_state["link_id"]]
        base_rx = link_state["rx_power_dbm"]
        base_osnr = link_state["osnr_db"]
        states = []
        for ch in range(1, self.channel_count + 1):
            offset = self.channel_offset_db(key, ch)
            rx = round(base_rx + offset, 2)
            osnr = round(max(0.0, base_osnr + offset), 2)
            rx_meas = self._measure_value(rx)
            osnr_meas = self._measure_value(osnr)
            checks = dict(self.physics.check_power_levels(rx_meas))
            checks.update(self.physics.check_osnr(osnr_meas))
            states.append({
                "channel": f"Ch{ch}",
                "rx_power_dbm": rx,
                "osnr_db": osnr,
                "checks": checks,
            })
        return states

    def channel_classification(self, link_state: Dict[str, Any]) -> Dict[str, List[str]]:
        """Compact per-channel threshold classification (for alarm gating)."""
        cls: Dict[str, List[str]] = {"los": [], "low": [], "high": [],
                                     "osnr_hard": [], "osnr_warn": []}
        for cs in self.channel_states(link_state):
            c = cs["checks"]
            if c["is_los"]:
                cls["los"].append(cs["channel"])
            elif c["is_too_low"]:
                cls["low"].append(cs["channel"])
            if c["is_too_high"]:
                cls["high"].append(cs["channel"])
            if c["osnr_collapsed"]:
                cls["osnr_hard"].append(cs["channel"])
            elif c["osnr_warning"]:
                cls["osnr_warn"].append(cs["channel"])
        return cls

    def _compute_osnr(self, spans: int, extra_loss_db: float = 0.0,
                      tx_delta_db: float = 0.0) -> float:
        """OSNR of a link, delegating to the authoritative model in physics.py."""
        amps = max(0, spans - 1)
        p_ch = self.tx_power_dbm + tx_delta_db
        return self.physics.estimate_osnr_db(
            p_ch, amps, extra_loss_db, nominal_tx_dbm=self.tx_power_dbm
        )

    def _baseline_link_state(self, key: Tuple[str, str]) -> Dict[str, Any]:
        """Baseline (no impairment) physical state of one link."""
        length = self.link_lengths[key]
        spans = max(1, math.ceil(length / self.span_length_km))
        amps = max(0, spans - 1)
        budget = self.physics.calculate_link_budget(length, spans, self.tx_power_dbm)
        osnr = self._compute_osnr(spans)
        rx_power = budget["received_power_dbm"]
        quality = self.physics.evaluate_link_quality(length, rx_power, osnr)
        dir_state = {"rx_power_dbm": round(rx_power, 2), "osnr_db": round(osnr, 2),
                     "status": "UP", "quality_level": quality["quality_level"]}
        return {
            "link_id": f"{key[0]}-{key[1]}",
            "length_km": length,
            "spans": spans,
            "amplifiers": amps,
            "rx_power_dbm": round(rx_power, 2),
            "osnr_db": round(osnr, 2),
            "quality_level": quality["quality_level"],
            "status": "UP",
            # Baseline is symmetric: both strands share the same length/layout
            "directions": {"forward": dict(dir_state), "backward": dict(dir_state)},
        }

    def compute_baseline(self) -> Dict[str, Any]:
        """Physical state of all links without any impairment."""
        links = [self._baseline_link_state(key) for key in sorted(self.link_lengths)]
        return {"links": links, "impairments": [], "summary": _summarize(links)}

    def _apply_gain_cascade(self, node: str, delta_db: float,
                            link_osnr_penalty: Dict[Tuple[Tuple[str, str], str], float]) -> None:
        """S07 pump failure: the gain loss also degrades OSNR downstream.

        Hop-1 (incident) links are handled via the node_tx delta itself
        (power and OSNR both drop). On hops 2..cascade_max_depth the
        downstream amplifiers restore the launch power but cannot restore
        OSNR, so those links get an OSNR-only penalty of
        delta_db * cascade_osnr_decay ** (hop - 2). The penalty is
        directional: it applies to the direction pointing away from the
        failed node (the degraded signal flows downstream).
        """
        # BFS hop distance (in nodes) from the failed node
        dist = {node: 0}
        frontier = [node]
        while frontier:
            cur = frontier.pop(0)
            if dist[cur] >= self.cascade_max_depth:
                continue
            for nbr in self.graph.neighbors(cur):
                nbr = str(nbr)
                if nbr not in dist:
                    dist[nbr] = dist[cur] + 1
                    frontier.append(nbr)
        for key in self.link_lengths:
            d0, d1 = dist.get(key[0], math.inf), dist.get(key[1], math.inf)
            hop = min(d0, d1) + 1
            if not (2 <= hop <= self.cascade_max_depth):
                continue
            penalty = round(delta_db * (self.cascade_osnr_decay ** (hop - 2)), 2)
            if d0 <= d1:  # direction key[0] -> key[1] carries the degraded signal
                fwd = (key, "forward")
                link_osnr_penalty[fwd] = round(link_osnr_penalty.get(fwd, 0.0) + penalty, 2)
            if d1 <= d0:
                bwd = (key, "backward")
                link_osnr_penalty[bwd] = round(link_osnr_penalty.get(bwd, 0.0) + penalty, 2)

    def direction_of(self, key: Tuple[str, str], source: str, target: str) -> str:
        """Direction name for the strand carrying source -> target."""
        return "forward" if (source, target) == key else "backward"

    # ------------------------------------------------------------------
    # Time trajectories (stage C)
    # ------------------------------------------------------------------

    @staticmethod
    def _trajectory_envelope(traj: Dict[str, Any], t: float,
                             walks: Dict[int, float], walk_key: int,
                             rng: random.Random) -> Tuple[float, float]:
        """(envelope, fluctuation_db) of an impairment's trajectory at time t.

        Shapes: "step" (0 before onset, 1 after, 0 after clear_min), "ramp"
        (linear onset -> onset+ramp_min), "random_walk" (full level plus a
        mean-reverting fluctuation for intermittent faults). The walk state
        advances only while the fault is active, keeping the series
        reproducible for a given rng seed.
        """
        onset = traj.get("onset_min", 0.0)
        if t < onset:
            return 0.0, 0.0
        clear_at = traj.get("clear_min")
        if clear_at is not None and t >= clear_at:
            return 0.0, 0.0
        shape = traj.get("shape", "step")
        if shape == "ramp":
            ramp = max(traj.get("ramp_min", 1.0), 1e-6)
            return min(1.0, (t - onset) / ramp), 0.0
        if shape == "random_walk":
            prev = walks.get(walk_key, 0.0)
            w = 0.7 * prev + rng.gauss(0.0, traj.get("walk_std_db", 1.5))
            walks[walk_key] = w
            return 1.0, w
        return 1.0, 0.0

    def compute_state_series(self, impairments: List[Dict[str, Any]],
                             sample_times_min: List[float],
                             rng: Optional[random.Random] = None
                             ) -> Tuple[List[Dict[str, Any]], List[List[Dict[str, Any]]]]:
        """Physical state at each sample time under time-varying impairments.

        Impairments may carry a "trajectory" dict (see _trajectory_envelope);
        the trajectory scales the effective intensity and adds a fluctuation
        (extra_db, symmetric around the fault level). Impairments without a
        trajectory are constant.

        Returns (states, effective): one state per sample time, plus the
        effective (trajectory-resolved, trajectory-key-stripped) impairment
        list that produced each state — so callers can re-derive the alarm
        set at a chosen time through the engine.
        """
        rng = rng if rng is not None else random.Random(0)
        walks: Dict[int, float] = {}
        states: List[Dict[str, Any]] = []
        effective_series: List[List[Dict[str, Any]]] = []
        for t in sample_times_min:
            effective = []
            for idx, imp in enumerate(impairments):
                traj = imp.get("trajectory")
                if not traj:
                    effective.append(imp)
                    continue
                env, walk = self._trajectory_envelope(traj, t, walks, idx, rng)
                if env <= 0.0:
                    continue  # not yet active, or already repaired
                eff = dict(imp)
                eff.pop("trajectory", None)
                eff["intensity"] = imp.get("intensity", 1.0) * env
                if walk:
                    # Symmetric fluctuation around the fault level
                    eff["extra_db"] = imp.get("extra_db", 0.0) + walk
                effective.append(eff)
            states.append(self.compute_state(effective))
            effective_series.append(effective)
        return states, effective_series

    def representative_margin_db(self, state: Dict[str, Any], scenario_id: str,
                                 target_node: Optional[str] = None,
                                 target_edge: Optional[Tuple[str, str]] = None
                                 ) -> Optional[float]:
        """Alarm margin (dB, negative = violated) of the scenario's decision
        link in the given state, via extract_context. None when the scenario
        cannot be mapped to a link."""
        ctx = self.extract_context(state, scenario_id, target_node, target_edge)
        link = ctx.get("link") or ctx.get("representative_link")
        if link is None:
            return None
        # Margin on the measured telemetry values (stage D)
        measured = {"rx_power_dbm": link.get("rx_power_meas_dbm", link["rx_power_dbm"]),
                    "osnr_db": link.get("osnr_meas_dbm", link["osnr_db"])}
        return margin_db(measured, self.thresholds)

    def compute_state(self, impairments: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Physical state under a list of impairments.

        Args:
            impairments: records with scenario_id / target_node / target_edge /
                         intensity (as produced from an InterventionPlan).
                         Link impairments are directional: target_edge (u, v)
                         hits the strand carrying u -> v (default: forward).

        Returns:
            {"links": [...], "impairments": [...], "summary": {...}}
            Each link dict carries a "directions" sub-dict with per-direction
            rx power / OSNR / status; the aggregate fields report the worse
            direction (what a direction-blind monitor would see).
        """
        # Aggregate per-link per-direction extra loss / cut flags, per-node tx
        # deltas and per-link per-direction cascade OSNR penalties
        link_extra_loss: Dict[Tuple[str, str], Dict[str, float]] = {}
        link_cut: set = set()  # (key, direction)
        node_tx_delta: Dict[str, float] = {}
        link_osnr_penalty: Dict[Tuple[Tuple[str, str], str], float] = {}
        applied: List[Dict[str, Any]] = []

        for imp in impairments:
            spec = SCENARIO_IMPAIRMENTS.get(imp.get("scenario_id"))
            if not spec:
                continue  # Non-physical scenario: baseline unchanged
            intensity = imp.get("intensity", 1.0)
            target_edge = imp.get("target_edge")
            target_node = imp.get("target_node")

            if spec["kind"] == "none":
                applied.append({**imp, "physical_effect": "no optical impairment",
                                "delta_db": 0.0})
                continue

            if spec["kind"] in ("link_loss", "link_cut"):
                key = None
                direction = "forward"
                if target_edge:
                    candidate = self._link_key(str(target_edge[0]), str(target_edge[1]))
                    if candidate in self.link_lengths:
                        key = candidate
                        direction = self.direction_of(key, str(target_edge[0]),
                                                      str(target_edge[1]))
                if key is None and target_node:
                    # Fall back to the first link incident to the target node
                    node = str(target_node)
                    key = next((k for k in sorted(self.link_lengths) if node in k), None)
                if key is None:
                    continue
                if spec["kind"] == "link_cut":
                    link_cut.add((key, direction))
                    delta = "CUT"
                else:
                    delta = round(spec["db_per_intensity"] * intensity
                                  + imp.get("extra_db", 0.0), 2)
                    per_dir = link_extra_loss.setdefault(key, {})
                    per_dir[direction] = per_dir.get(direction, 0.0) + delta
                applied.append({**imp, "physical_effect":
                                f"link {key[0]}-{key[1]} {spec['kind']} ({direction})",
                                "delta_db": delta})
            elif spec["kind"] in ("node_tx", "gain_cascade") and target_node:
                node = str(target_node)
                delta = (spec["db_per_intensity"] * intensity
                         + imp.get("extra_db", 0.0))
                node_tx_delta[node] = node_tx_delta.get(node, 0.0) + delta
                if spec["kind"] == "gain_cascade":
                    self._apply_gain_cascade(node, delta, link_osnr_penalty)
                applied.append({**imp, "physical_effect": f"node {node} tx power",
                                "delta_db": round(delta, 2)})

        los_threshold = self.thresholds["rx_power_los_dbm"]
        links = []
        for key in sorted(self.link_lengths):
            base = self._baseline_link_state(key)
            dir_states = {}
            for dname, src in (("forward", key[0]), ("backward", key[1])):
                # Direction dname carries the signal src -> other endpoint, so
                # it is exposed to src's tx-power delta and its own strand's
                # impairments
                tx_delta = node_tx_delta.get(src, 0.0)
                extra_loss = link_extra_loss.get(key, {}).get(dname, 0.0)
                osnr_penalty = link_osnr_penalty.get((key, dname), 0.0)
                if (key, dname) in link_cut:
                    dir_states[dname] = {"rx_power_dbm": CUT_RX_POWER_DBM,
                                         "osnr_db": 0.0, "status": "LOS",
                                         "quality_level": "CRITICAL"}
                    continue
                rx = base["rx_power_dbm"] + tx_delta - extra_loss
                osnr = self._compute_osnr(base["spans"], extra_loss, tx_delta) + osnr_penalty
                quality = self.physics.evaluate_link_quality(base["length_km"], rx, osnr)
                status = ("LOS" if rx <= los_threshold
                          else "DEGRADED" if not (quality["power_acceptable"]
                                                  and quality["osnr_acceptable"])
                          else "UP")
                dir_states[dname] = {"rx_power_dbm": round(rx, 2),
                                     "osnr_db": round(osnr, 2),
                                     "status": status,
                                     "quality_level": quality["quality_level"]}

            # Aggregate = the worse direction (direction-blind monitor view)
            def _rank(d: Dict[str, Any]) -> Tuple[int, float]:
                return (0 if d["status"] == "LOS" else 1 if d["status"] == "DEGRADED"
                        else 2, d["rx_power_dbm"])

            worst_name = min(dir_states, key=lambda d: _rank(dir_states[d]))
            worst = dir_states[worst_name]
            state = dict(base)
            state["rx_power_dbm"] = worst["rx_power_dbm"]
            state["osnr_db"] = worst["osnr_db"]
            state["quality_level"] = worst["quality_level"]
            state["status"] = worst["status"]
            state["directions"] = dir_states
            links.append(state)

        return {"links": links, "impairments": applied, "summary": _summarize(links)}

    @staticmethod
    def _project_direction(link: Dict[str, Any], direction: Optional[str]) -> Dict[str, Any]:
        """Project a link state onto one direction (the affected strand).

        Returns the link dict with rx power / OSNR / status taken from that
        direction's sub-state; without a direction (or direction data) the
        aggregate is returned unchanged.
        """
        if not direction or "directions" not in link:
            return link
        d = link["directions"][direction]
        return {**link, "rx_power_dbm": d["rx_power_dbm"], "osnr_db": d["osnr_db"],
                "status": d["status"], "quality_level": d["quality_level"],
                "direction": direction}

    def _direction_leaving(self, link_id: str, node: str) -> str:
        """Direction of the strand carrying node -> other endpoint."""
        key = self._key_by_link_id[link_id]
        return "forward" if key[0] == node else "backward"

    def extract_context(self, state: Dict[str, Any], scenario_id: str,
                        target_node: Optional[str] = None,
                        target_edge: Optional[Tuple[str, str]] = None) -> Dict[str, Any]:
        """
        Extract the decision material the alarm propagator needs for one
        physical scenario: the affected link state(s) plus threshold checks,
        so the propagator derives alarms from measured state instead of
        replaying scenario templates. Returns {"kind": "none"} for logical
        scenarios and {} when the target cannot be mapped to any link.

        Link scenarios get {"kind", "link", "baseline", "thresholds"};
        node_tx / gain_cascade scenarios additionally get "node", "links",
        "baseline_links", "representative_link", "representative_edge" (the
        worst affected incident link: LOS first, then lowest rx power) and
        "delta_db". gain_cascade also gets "cascade_links" /
        "cascade_baseline_links" (non-incident links whose OSNR the cascade
        degraded). Every link entry carries a "channels" threshold
        classification from the per-channel model (stage A).
        """
        spec = SCENARIO_IMPAIRMENTS.get(scenario_id)
        if not spec:
            return {}
        if spec["kind"] == "none":
            return {"kind": "none", "thresholds": dict(self.thresholds)}

        baseline_by_id = {l["link_id"]: l for l in self.compute_baseline()["links"]}

        def _with_checks(link: Dict[str, Any]) -> Dict[str, Any]:
            # Stage D: threshold checks run on the *measured* telemetry
            # values (noise + quantization), not on ground truth
            rx_meas = self._measure_value(link["rx_power_dbm"])
            osnr_meas = self._measure_value(link["osnr_db"])
            checks = dict(self.physics.check_power_levels(rx_meas))
            checks.update(self.physics.check_osnr(osnr_meas))
            return {**link, "rx_power_meas_dbm": rx_meas,
                    "osnr_meas_dbm": osnr_meas, "checks": checks,
                    "channels": self.channel_classification(link)}

        if spec["kind"] in ("link_loss", "link_cut"):
            link = None
            direction = None
            if target_edge:
                key = self._link_key(str(target_edge[0]), str(target_edge[1]))
                link = next((l for l in state["links"]
                             if l["link_id"] == f"{key[0]}-{key[1]}"), None)
                if link is not None:
                    direction = self.direction_of(key, str(target_edge[0]),
                                                  str(target_edge[1]))
            if link is None and target_node:
                node = str(target_node)
                link = next((l for l in state["links"]
                             if node in l["link_id"].split("-")), None)
            if link is None:
                return {}
            return {
                "kind": spec["kind"],
                "direction": direction,
                "link": _with_checks(self._project_direction(link, direction)),
                "baseline": _with_checks(self._project_direction(
                    baseline_by_id[link["link_id"]], direction)),
                "thresholds": dict(self.thresholds),
            }

        # node_tx / gain_cascade scenarios: the tx delta hits every incident
        # link on the direction *leaving* the node (its own transmitter)
        node = str(target_node) if target_node else None
        if node is None and target_edge:
            node = str(target_edge[0])
        incident = [self._project_direction(l, self._direction_leaving(l["link_id"], node))
                    for l in state["links"]
                    if node and node in l["link_id"].split("-")]
        if not incident:
            return {}

        def _severity_rank(link: Dict[str, Any]) -> Tuple[int, float]:
            return (0 if link["status"] == "LOS"
                    else 1 if link["status"] == "DEGRADED"
                    else 2, link["rx_power_dbm"])

        representative = min(incident, key=_severity_rank)
        rep_parts = representative["link_id"].split("-")
        # Orient the representative edge as (node, other): the fault travels
        # out of the node's transmitter, so the receiving end (`other`) is
        # where loss-of-signal is detected and BDI flows back toward `node`
        other = rep_parts[1] if rep_parts[0] == node else rep_parts[0]
        delta_db = sum(i.get("delta_db", 0.0) for i in state["impairments"]
                       if isinstance(i.get("delta_db"), (int, float))
                       and i.get("target_node") is not None
                       and str(i["target_node"]) == node)
        context = {
            "kind": spec["kind"],
            "node": node,
            "direction": self._direction_leaving(representative["link_id"], node),
            "delta_db": round(delta_db, 2),
            "links": [_with_checks(l) for l in incident],
            "baseline_links": [_with_checks(self._project_direction(
                baseline_by_id[l["link_id"]],
                self._direction_leaving(l["link_id"], node))) for l in
                (b for b in state["links"] if node in b["link_id"].split("-"))],
            "representative_link": _with_checks(representative),
            "representative_edge": (node, other),
            "thresholds": dict(self.thresholds),
        }
        if spec["kind"] == "gain_cascade":
            # Downstream links beyond hop 1 whose OSNR the cascade degraded;
            # project each onto its penalized (worse-OSNR) direction
            cascade_pairs = [
                (l, baseline_by_id[l["link_id"]]) for l in state["links"]
                if node not in l["link_id"].split("-")
                and l["osnr_db"] < baseline_by_id[l["link_id"]]["osnr_db"]
            ]

            def _penalized_direction(link: Dict[str, Any]) -> str:
                dirs = link.get("directions") or {}
                if not dirs:
                    return "forward"
                return min(dirs, key=lambda d: dirs[d]["osnr_db"])

            context["cascade_links"] = [
                _with_checks(self._project_direction(l, _penalized_direction(l)))
                for l, _ in cascade_pairs]
            context["cascade_baseline_links"] = [
                _with_checks(self._project_direction(b, _penalized_direction(l)))
                for l, b in cascade_pairs]
        return context


def _summarize(links: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Aggregate link states into a step-level physical summary."""
    if not links:
        return {"link_count": 0, "min_osnr_db": None, "min_rx_power_dbm": None,
                "impaired_link_count": 0, "los_link_count": 0}
    return {
        "link_count": len(links),
        "min_osnr_db": min(l["osnr_db"] for l in links),
        "min_rx_power_dbm": min(l["rx_power_dbm"] for l in links),
        "impaired_link_count": sum(1 for l in links if l["status"] != "UP"),
        "los_link_count": sum(1 for l in links if l["status"] == "LOS"),
    }
