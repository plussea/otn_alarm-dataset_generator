"""
Physical Twin Layer (Phase 3).
Computes continuous physical state (rx power, OSNR, link quality) for every
link in the topology, so a fault becomes "fault -> state -> alarm" instead of
"fault -> alarm". Built on top of core/physics.py (OpticalPhysics).

Each link gets a deterministic fiber length and span/amplifier layout derived
from a seed, so the same episode seed always reproduces the same baseline.
Impairments are mapped from intervention scenarios: physical-layer scenarios
(S01/S02/S03/S05/S06/S07) change link or node state; other scenarios leave
the physical baseline unchanged.
"""

import math
import random
from typing import Dict, List, Optional, Any, Tuple

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.physics import OpticalPhysics

# Received power below this is treated as loss-of-signal (dBm)
LOS_POWER_DBM = -40.0

# Scenario -> physical impairment mapping.
# kind: "link_loss" (extra dB on the target link),
#       "link_cut"  (target link loses signal),
#       "node_tx"   (dB delta on the target node's transmit power)
SCENARIO_IMPAIRMENTS: Dict[str, Dict[str, Any]] = {
    "S01": {"kind": "link_cut"},                                   # Fiber Cut
    "S02": {"kind": "link_loss", "db_per_intensity": 12.0},        # Line Attenuation High
    "S03": {"kind": "node_tx", "db_per_intensity": 5.0},           # Input Power Overload (attenuator removed)
    "S05": {"kind": "node_tx", "db_per_intensity": -8.0},          # Laser Aging
    "S06": {"kind": "node_tx", "db_per_intensity": -60.0},         # ALS Triggered (laser shut)
    "S07": {"kind": "node_tx", "db_per_intensity": -6.0},          # Raman Pump Offline (gain loss approx.)
}


class PhysicalTwin:
    """
    Computes baseline and impaired physical state for a network graph.

    Args:
        graph: networkx Graph of the current topology
        tx_power_dbm: launch power per link
        link_length_range_km: (min, max) fiber length assigned per link
        span_length_km: fiber span length between amplifiers
        seed: seed for deterministic link-length assignment
    """

    def __init__(self, graph, tx_power_dbm: float = 0.0,
                 link_length_range_km: Tuple[float, float] = (40.0, 120.0),
                 span_length_km: float = 80.0, seed: int = 0):
        self.graph = graph
        self.physics = OpticalPhysics()
        self.tx_power_dbm = tx_power_dbm
        self.span_length_km = span_length_km

        rng = random.Random(seed)
        lo, hi = link_length_range_km
        self.link_lengths: Dict[Tuple[str, str], float] = {}
        for u, v in sorted(graph.edges()):
            key = (str(u), str(v)) if str(u) <= str(v) else (str(v), str(u))
            self.link_lengths[key] = round(rng.uniform(lo, hi), 1)

    def _link_key(self, u: str, v: str) -> Tuple[str, str]:
        return (u, v) if u <= v else (v, u)

    def _compute_osnr(self, spans: int, extra_loss_db: float = 0.0,
                      tx_delta_db: float = 0.0) -> float:
        """
        OSNR via the standard rule-of-thumb (GNPy-lite): each amplifier
        contributes OSNR = 58 + P_ch - NF (0.1nm ref); N amplifiers degrade
        by 10*log10(N). Unamplified links get a typical 45 dB floor.
        Extra span loss degrades OSNR 1:1.
        """
        amps = max(0, spans - 1)
        if amps == 0:
            base = 45.0 + tx_delta_db
        else:
            p_ch = self.tx_power_dbm + tx_delta_db
            single = 58.0 + p_ch - self.physics.amp_params.noise_figure_db
            base = single - 10 * math.log10(amps)
        return max(0.0, base - extra_loss_db)

    def _baseline_link_state(self, key: Tuple[str, str]) -> Dict[str, Any]:
        """Baseline (no impairment) physical state of one link."""
        length = self.link_lengths[key]
        spans = max(1, math.ceil(length / self.span_length_km))
        amps = max(0, spans - 1)
        budget = self.physics.calculate_link_budget(length, spans, self.tx_power_dbm)
        osnr = self._compute_osnr(spans)
        rx_power = budget["received_power_dbm"]
        quality = self.physics.evaluate_link_quality(length, rx_power, osnr)
        return {
            "link_id": f"{key[0]}-{key[1]}",
            "length_km": length,
            "spans": spans,
            "amplifiers": amps,
            "rx_power_dbm": round(rx_power, 2),
            "osnr_db": round(osnr, 2),
            "quality_level": quality["quality_level"],
            "status": "UP"
        }

    def compute_baseline(self) -> Dict[str, Any]:
        """Physical state of all links without any impairment."""
        links = [self._baseline_link_state(key) for key in sorted(self.link_lengths)]
        return {"links": links, "impairments": [], "summary": _summarize(links)}

    def compute_state(self, impairments: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Physical state under a list of impairments.

        Args:
            impairments: records with scenario_id / target_node / target_edge /
                         intensity (as produced from an InterventionPlan)

        Returns:
            {"links": [...], "impairments": [...], "summary": {...}}
        """
        # Aggregate per-link extra loss / cut flags and per-node tx deltas
        link_extra_loss: Dict[Tuple[str, str], float] = {}
        link_cut: set = set()
        node_tx_delta: Dict[str, float] = {}
        applied: List[Dict[str, Any]] = []

        for imp in impairments:
            spec = SCENARIO_IMPAIRMENTS.get(imp.get("scenario_id"))
            if not spec:
                continue  # Non-physical scenario: baseline unchanged
            intensity = imp.get("intensity", 1.0)
            target_edge = imp.get("target_edge")
            target_node = imp.get("target_node")

            if spec["kind"] in ("link_loss", "link_cut"):
                key = None
                if target_edge:
                    candidate = self._link_key(str(target_edge[0]), str(target_edge[1]))
                    if candidate in self.link_lengths:
                        key = candidate
                if key is None and target_node:
                    # Fall back to the first link incident to the target node
                    node = str(target_node)
                    key = next((k for k in sorted(self.link_lengths) if node in k), None)
                if key is None:
                    continue
                if spec["kind"] == "link_cut":
                    link_cut.add(key)
                    delta = "CUT"
                else:
                    delta = round(spec["db_per_intensity"] * intensity, 2)
                    link_extra_loss[key] = link_extra_loss.get(key, 0.0) + delta
                applied.append({**imp, "physical_effect": f"link {key[0]}-{key[1]} {spec['kind']}",
                                "delta_db": delta})
            elif spec["kind"] == "node_tx" and target_node:
                node = str(target_node)
                delta = spec["db_per_intensity"] * intensity
                node_tx_delta[node] = node_tx_delta.get(node, 0.0) + delta
                applied.append({**imp, "physical_effect": f"node {node} tx power",
                                "delta_db": round(delta, 2)})

        links = []
        for key in sorted(self.link_lengths):
            state = self._baseline_link_state(key)
            tx_delta = node_tx_delta.get(key[0], 0.0)
            extra_loss = link_extra_loss.get(key, 0.0)
            if key in link_cut:
                state["rx_power_dbm"] = LOS_POWER_DBM
                state["osnr_db"] = 0.0
                state["quality_level"] = "CRITICAL"
                state["status"] = "LOS"
            elif tx_delta or extra_loss:
                rx = state["rx_power_dbm"] + tx_delta - extra_loss
                osnr = self._compute_osnr(state["spans"], extra_loss, tx_delta)
                quality = self.physics.evaluate_link_quality(state["length_km"], rx, osnr)
                state["rx_power_dbm"] = round(rx, 2)
                state["osnr_db"] = round(osnr, 2)
                state["quality_level"] = quality["quality_level"]
                if rx <= LOS_POWER_DBM:
                    state["status"] = "LOS"
                elif not quality["power_acceptable"] or not quality["osnr_acceptable"]:
                    state["status"] = "DEGRADED"
            links.append(state)

        return {"links": links, "impairments": applied, "summary": _summarize(links)}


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
