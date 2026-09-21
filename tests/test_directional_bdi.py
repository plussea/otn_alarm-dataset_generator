"""
Tests for physical model stage B: direction-aware link state and
emergent AIS/BDI propagation.

Link state is per-direction (each strand of the fiber pair carries one
direction). Directional impairments (fiber cut, attenuation) hit one
strand: only the receiving end sees LOS; aligned services get downstream
AIS plus upstream BDI (OCH_BDI); services flowing on the intact reverse
strand are unaffected. Without a twin, template replay is unchanged.
"""

import pytest

from core.enhanced_propagator import EnhancedAlarmType
from core.service_manager import ServicePath
from core.simulation_engine import SimulationRequest

from test_physical_causality import build_engine, service_edge

SEED = 42


def add_service(engine, path, service_id, wavelength="Ch3"):
    """Register a hand-built service path (bypasses random creation)."""
    svc = ServicePath(service_id=service_id, path_sequence=list(path),
                      source=path[0], target=path[-1],
                      assigned_wavelength=wavelength)
    engine.service_manager.services[service_id] = svc
    return svc


def find_bidirectional_test_edge(engine):
    """An edge on the ring plus both service orientations over it."""
    path = None
    for svc in engine.service_manager.get_all_services():
        if len(svc.path_sequence) >= 4:
            path = svc.path_sequence
            break
    assert path is not None, "need a long-path service"
    i = 1  # mid-path edge so both upstream and downstream exist
    u, v = path[i], path[i + 1]
    return path, (u, v)


# ----------------------------------------------------------------------
# Directional twin state
# ----------------------------------------------------------------------

def test_s01_cut_is_single_direction():
    """A fiber cut kills only the strand matching the target-edge direction."""
    engine = build_engine()
    edge = service_edge(engine)

    result = engine.execute_simulation(SimulationRequest(
        scenario_id="S01", target_edge=edge, intensity=1.0
    ))
    assert result.success
    link = next(l for l in result.physical_state["links"]
                if set(l["link_id"].split("-")) == set(edge))
    twin = engine.physical_twin
    key = twin._key_by_link_id[link["link_id"]]
    cut_dir = twin.direction_of(key, edge[0], edge[1])
    intact_dir = "backward" if cut_dir == "forward" else "forward"
    assert link["directions"][cut_dir]["status"] == "LOS"
    assert link["directions"][intact_dir]["status"] == "UP"
    # Aggregate reports the worse direction
    assert link["status"] == "LOS"


def test_s02_attenuation_is_directional_but_aggregate_matches():
    """+36 dB on one strand: that strand goes LOS, the other stays up;
    the aggregate rx equals the impaired direction."""
    engine = build_engine()
    edge = service_edge(engine)
    twin = engine.physical_twin
    key = twin._link_key(edge[0], edge[1])
    base = {l["link_id"]: l for l in twin.compute_baseline()["links"]}
    base_rx = base[f"{key[0]}-{key[1]}"]["rx_power_dbm"]

    result = engine.execute_simulation(SimulationRequest(
        scenario_id="S02", target_edge=edge, intensity=3.0
    ))
    link = next(l for l in result.physical_state["links"]
                if l["link_id"] == f"{key[0]}-{key[1]}")
    hit_dir = twin.direction_of(key, edge[0], edge[1])
    assert link["directions"][hit_dir]["rx_power_dbm"] == pytest.approx(base_rx - 36.0, abs=0.01)
    other = "backward" if hit_dir == "forward" else "forward"
    assert link["directions"][other]["rx_power_dbm"] == pytest.approx(base_rx, abs=0.01)
    assert link["rx_power_dbm"] == pytest.approx(base_rx - 36.0, abs=0.01)


def test_node_tx_hits_only_the_leaving_direction():
    """S06 (laser shut) at a node: incident links die only on the strand
    carrying signal *out of* the node."""
    engine = build_engine()
    edge = service_edge(engine)
    node = edge[0]

    result = engine.execute_simulation(SimulationRequest(
        scenario_id="S06", target_node=node, intensity=1.0
    ))
    twin = engine.physical_twin
    for link in result.physical_state["links"]:
        if node not in link["link_id"].split("-"):
            continue
        out_dir = twin._direction_leaving(link["link_id"], node)
        in_dir = "backward" if out_dir == "forward" else "forward"
        assert link["directions"][out_dir]["status"] == "LOS"
        assert link["directions"][in_dir]["status"] == "UP"


# ----------------------------------------------------------------------
# Emergent AIS / BDI
# ----------------------------------------------------------------------

def test_s01_primaries_at_receiving_end_only():
    """Directional cut: both primary alarms sit at the receiving end."""
    engine = build_engine()
    edge = service_edge(engine)

    result = engine.execute_simulation(SimulationRequest(
        scenario_id="S01", target_edge=edge, intensity=1.0
    ))
    primaries = [a for a in result.generated_alarms if a.is_primary]
    assert primaries
    assert all(a.node_id == edge[1] for a in primaries)


def test_s01_aligned_service_gets_ais_and_bdi():
    """Aligned service: downstream AIS (OMS/OCH_LOS_P) + upstream OCH_BDI."""
    engine = build_engine()
    path, edge = find_bidirectional_test_edge(engine)
    svc = next(s for s in engine.service_manager.get_all_services()
               if s.path_sequence == path)

    result = engine.execute_simulation(SimulationRequest(
        scenario_id="S01", target_edge=edge, intensity=1.0
    ))
    svc_alarms = [a for a in result.generated_alarms
                  if a.service_id == svc.service_id]
    assert svc_alarms
    downstream = {a.node_id for a in svc_alarms
                  if a.alarm_type in (EnhancedAlarmType.OMS_LOS_P,
                                      EnhancedAlarmType.OCH_LOS_P)}
    upstream = {a.node_id for a in svc_alarms
                if a.alarm_type == EnhancedAlarmType.OCH_BDI}
    # Failure point is path[i+1]; AIS lands strictly after it, BDI before it
    failure_point = edge[1]
    idx = path.index(failure_point)
    assert downstream and all(path.index(n) > idx for n in downstream)
    assert upstream and all(path.index(n) < idx for n in upstream)


def test_s01_reverse_direction_service_unaffected():
    """A service flowing opposite to the cut rides the intact strand."""
    engine = build_engine(service_count=0)
    path = [n for n in engine.current_network.nodes()][:4]
    fwd = add_service(engine, path, "svc_fwd")
    rev = add_service(engine, list(reversed(path)), "svc_rev")
    edge = (path[1], path[2])  # cut carries path[1] -> path[2]

    result = engine.execute_simulation(SimulationRequest(
        scenario_id="S01", target_edge=edge, intensity=1.0
    ))
    fwd_alarms = [a for a in result.generated_alarms if a.service_id == "svc_fwd"]
    rev_alarms = [a for a in result.generated_alarms if a.service_id == "svc_rev"]
    assert fwd_alarms, "aligned service must see AIS/BDI"
    assert rev_alarms == [], "reverse-direction service rides the intact strand"


def test_node_fault_emits_bdi_upstream():
    """S06 at a mid-path node: OCH_BDI appears at nodes toward the source."""
    engine = build_engine()
    service = engine.service_manager.get_all_services()[0]
    path = service.path_sequence
    assert len(path) >= 3
    node = path[1]  # mid-path: has both upstream and downstream

    result = engine.execute_simulation(SimulationRequest(
        scenario_id="S06", target_node=node, intensity=1.0
    ))
    bdi = [a for a in result.generated_alarms
           if a.alarm_type == EnhancedAlarmType.OCH_BDI
           and a.service_id == service.service_id]
    assert bdi
    # BDI lands at the failed node itself (BDI from the downstream neighbor)
    # and at nodes toward the source
    assert all(path.index(a.node_id) <= 1 for a in bdi)


def test_template_replay_has_no_bdi():
    """Without a twin: legacy behavior (no direction, no BDI)."""
    engine = build_engine(with_twin=False)
    edge = service_edge(engine)

    result = engine.execute_simulation(SimulationRequest(
        scenario_id="S01", target_edge=edge, intensity=1.0
    ))
    assert result.success
    assert not any(a.alarm_type == EnhancedAlarmType.OCH_BDI
                   for a in result.generated_alarms)
    # Both endpoints still carry primaries in template mode
    primary_nodes = {a.node_id for a in result.generated_alarms if a.is_primary}
    assert primary_nodes == set(edge)
