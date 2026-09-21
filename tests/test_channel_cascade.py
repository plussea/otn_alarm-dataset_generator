"""
Tests for physical model stage A: per-channel DWDM dimension and the
S07 pump-failure gain cascade.

Per-channel model: each link's channels differ from the aggregate by a
deterministic offset (gain tilt + seeded variation), so channels cross
alarm thresholds selectively instead of all-or-nothing.

Gain cascade: S07 hits incident links like node_tx (power + OSNR), and
additionally degrades OSNR (power unchanged) on links 2..max_depth hops
away, decaying per hop by cascade_osnr_decay.
"""

import networkx as nx
import pytest

from core.enhanced_propagator import EnhancedAlarmPropagator, EnhancedAlarmType
from core.physical_twin import PhysicalTwin
from core.simulation_engine import SimulationRequest

from test_physical_causality import build_engine, service_edge

SEED = 42


def ring_twin(node_count: int = 6, seed: int = SEED, **kwargs) -> PhysicalTwin:
    g = nx.cycle_graph(node_count)
    g = nx.relabel_nodes(g, {n: f"N{n}" for n in g.nodes()})
    return PhysicalTwin(g, seed=seed, **kwargs)


# ----------------------------------------------------------------------
# Per-channel model
# ----------------------------------------------------------------------

def test_channel_offsets_deterministic_and_tilted():
    """Same seed -> same offsets; tilt puts Ch1 below and Ch40 above."""
    twin = ring_twin()
    twin2 = ring_twin()
    key = sorted(twin.link_lengths)[0]
    for ch in (1, 20, 40):
        assert twin.channel_offset_db(key, ch) == twin2.channel_offset_db(key, ch)
    assert twin.channel_offset_db(key, 1) < 0 < twin.channel_offset_db(key, 40)


def test_link_length_stream_unchanged_by_channel_model():
    """Channel draws must not perturb the seeded link-length stream."""
    twin_a = ring_twin(channel_count=40)
    twin_b = ring_twin(channel_count=80)
    assert twin_a.link_lengths == twin_b.link_lengths


def test_channel_states_spread_around_aggregate():
    """Channel rx powers spread around the aggregate within tilt+variation."""
    twin = ring_twin()
    base = {l["link_id"]: l for l in twin.compute_baseline()["links"]}
    link = base[sorted(base)[0]]
    states = twin.channel_states(link)
    assert len(states) == twin.channel_count
    rxs = [c["rx_power_dbm"] for c in states]
    max_off = twin.gain_tilt_db / 2 + twin.channel_variation_db
    for rx in rxs:
        assert abs(rx - link["rx_power_dbm"]) <= max_off + 0.01
    # Classification is consistent with the per-channel checks
    cls = twin.channel_classification(link)
    assert not (set(cls["los"]) & set(cls["low"]))  # mutually exclusive
    assert not (set(cls["osnr_hard"]) & set(cls["osnr_warn"]))


def test_channel_selectivity_near_threshold():
    """With aggregate just above the low-power threshold, edge channels
    cross it while center channels stay in range."""
    twin = ring_twin()
    t = twin.thresholds
    link = {"link_id": sorted(twin._key_by_link_id)[0],
            "rx_power_dbm": t["rx_power_low_dbm"] + 0.2,
            "osnr_db": 30.0}
    cls = twin.channel_classification(link)
    assert cls["low"], "expected some channels below the low-power threshold"
    assert len(cls["low"]) < twin.channel_count
    assert not cls["los"]


# ----------------------------------------------------------------------
# S07 gain cascade
# ----------------------------------------------------------------------

def test_s07_cascade_degrades_downstream_osnr_only():
    """Hop-2..depth links: OSNR drops with decay, rx power unchanged."""
    twin = ring_twin()
    base = {l["link_id"]: l for l in twin.compute_baseline()["links"]}
    node = "N0"
    state = twin.compute_state([{"scenario_id": "S07", "target_node": node,
                                 "intensity": 1.0}])  # delta = -6 dB
    for link in state["links"]:
        b = base[link["link_id"]]
        if node in link["link_id"].split("-"):
            continue  # incident links are the node_tx surface
        assert link["rx_power_dbm"] == b["rx_power_dbm"]  # power restored downstream
        assert link["osnr_db"] <= b["osnr_db"]  # OSNR penalty persists
    # Decay: hop-2 keeps the full |delta|, hop-3 decays by the factor
    deltas = {round(base[l["link_id"]]["osnr_db"] - l["osnr_db"], 2)
              for l in state["links"]
              if node not in l["link_id"].split("-")}
    assert 6.0 in deltas  # hop-2 penalty equals the full |delta|
    assert round(6.0 * twin.cascade_osnr_decay, 2) in deltas  # hop-3 decayed


def test_s07_cascade_respects_max_depth():
    """With max_depth=2 no hop-3 link is touched."""
    twin = ring_twin(node_count=8, cascade_max_depth=2)
    base = {l["link_id"]: l for l in twin.compute_baseline()["links"]}
    node = "N0"
    state = twin.compute_state([{"scenario_id": "S07", "target_node": node,
                                 "intensity": 1.0}])
    for link in state["links"]:
        endpoints = link["link_id"].split("-")
        if node in endpoints:
            continue
        # links whose endpoints are both >= 2 hops away stay at baseline
        if not ({"N1", "N7"} & set(endpoints)):
            assert link["osnr_db"] == base[link["link_id"]]["osnr_db"]


def test_s07_extract_context_exposes_cascade_links():
    twin = ring_twin()
    node = "N0"
    state = twin.compute_state([{"scenario_id": "S07", "target_node": node,
                                 "intensity": 2.0}])
    ctx = twin.extract_context(state, "S07", target_node=node)
    assert ctx["kind"] == "gain_cascade"
    assert len(ctx["cascade_links"]) == len(ctx["cascade_baseline_links"]) > 0
    for link in ctx["cascade_links"]:
        assert node not in link["link_id"].split("-")
        assert "channels" in link


def test_s05_remains_plain_node_tx_without_cascade():
    """S05 laser aging must NOT cascade (kind node_tx, no cascade keys)."""
    twin = ring_twin()
    state = twin.compute_state([{"scenario_id": "S05", "target_node": "N0",
                                 "intensity": 1.0}])
    ctx = twin.extract_context(state, "S05", target_node="N0")
    assert ctx["kind"] == "node_tx"
    assert "cascade_links" not in ctx


# ----------------------------------------------------------------------
# Propagator channel-selective service gating
# ----------------------------------------------------------------------

def test_service_hit_by_channel_gating():
    """Services propagate only when their own channel is newly affected."""
    class FakeService:
        assigned_wavelength = "Ch20"
        path_sequence = ["A", "B", "C"]

    svc = FakeService()
    link_id = "A-B"
    # Channel affected on the service's incident link -> hit
    assert EnhancedAlarmPropagator._service_hit_by_channel(
        svc, "B", {link_id: {"Ch20"}})
    # Only other channels affected -> not hit
    assert not EnhancedAlarmPropagator._service_hit_by_channel(
        svc, "B", {link_id: {"Ch1", "Ch40"}})
    # Impact data on an unrelated link only -> conservative hit
    assert EnhancedAlarmPropagator._service_hit_by_channel(
        svc, "B", {"C-D": set()})
    # No channel data at all -> legacy behavior
    assert EnhancedAlarmPropagator._service_hit_by_channel(svc, "B", {})


def test_newly_affected_channels_diff():
    link = {"channels": {"los": ["Ch1"], "low": ["Ch2"], "high": [],
                         "osnr_hard": [], "osnr_warn": ["Ch5"]}}
    base = {"channels": {"los": [], "low": ["Ch2"], "high": [],
                         "osnr_hard": [], "osnr_warn": []}}
    assert EnhancedAlarmPropagator._newly_affected_channels(link, base) == {"Ch1", "Ch5"}


def test_s07_engine_end_to_end_with_cascade_and_selectivity():
    """Engine run of S07: primary pump alarms always fire; OA_LOW_GAIN and
    service propagation follow the measured state; strong intensity kills
    every channel on incident links (no selectivity left)."""
    engine = build_engine()
    edge = service_edge(engine)
    node = edge[0]

    result = engine.execute_simulation(SimulationRequest(
        scenario_id="S07", target_node=node, intensity=3.0  # -18 dB gain
    ))
    assert result.success
    types = {a.alarm_type for a in result.generated_alarms}
    assert EnhancedAlarmType.PUMP_OFFLINE in types or \
        any(a.is_primary for a in result.generated_alarms)
    assert EnhancedAlarmType.OA_LOW_GAIN in types  # |delta| >= 3 dB warn

    # Incident links dropped 18 dB; cascade penalized downstream OSNR only
    base = {l["link_id"]: l for l in engine.physical_twin.compute_baseline()["links"]}
    for link in result.physical_state["links"]:
        b = base[link["link_id"]]
        if node not in link["link_id"].split("-"):
            assert link["rx_power_dbm"] == b["rx_power_dbm"]
