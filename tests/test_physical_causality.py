"""
Behavioral contract tests for the physical causal path (fault -> state -> alarm).

Covers the state-driven physical scenarios (S01-S07, S10): with a
PhysicalTwin attached, the engine derives alarms from measured link state
using the configured thresholds; without one, the propagator falls back to
template replay. Thresholds default to config's "default" tier
(rx_power_los=-28, rx_power_low=-25, rx_power_high=-5, osnr_hard=15,
osnr_warn=20).
"""

import random

import pytest

from core.enhanced_propagator import EnhancedAlarmType
from core.physical_twin import PhysicalTwin
from core.physics import OpticalPhysics
from core.simulation_engine import OTNSimulationEngine, SimulationRequest
from generator.intervention_executor import execute_intervention_plan
from generator.intervention_sampler import Intervention, InterventionPlan

SEED = 42
NODE_COUNT = 5


def build_engine(with_twin: bool = True, service_count: int = 8,
                 seed: int = SEED) -> OTNSimulationEngine:
    """Engine with a small ring topology, services, and an optional twin."""
    random.seed(seed)
    engine = OTNSimulationEngine()
    assert engine.initialize_network("RING", NODE_COUNT)
    engine.create_services(service_count, path_type="long")
    if with_twin:
        engine.set_physical_twin(PhysicalTwin(engine.current_network, seed=seed))
    return engine


def service_edge(engine: OTNSimulationEngine):
    """An edge guaranteed to be used by at least one service (mid-path)."""
    service = engine.service_manager.get_all_services()[0]
    path = service.path_sequence
    assert len(path) >= 3
    return (path[1], path[2])


def baseline_rx(engine: OTNSimulationEngine, edge) -> float:
    """Baseline rx power of one link."""
    twin = engine.physical_twin
    baseline = {l["link_id"]: l for l in twin.compute_baseline()["links"]}
    return baseline[f"{min(edge)}-{max(edge)}"]["rx_power_dbm"]


def alarm_types(result):
    return {a.alarm_type for a in result.generated_alarms}


def test_estimate_osnr_rule_of_thumb():
    """The single authoritative OSNR model: 58 + P_ch - NF - 10*log10(N)."""
    physics = OpticalPhysics()
    assert physics.estimate_osnr_db(0.0, 1) == pytest.approx(53.0)
    assert physics.estimate_osnr_db(0.0, 2) == pytest.approx(53.0 - 10 * 0.30103, abs=0.01)
    assert physics.estimate_osnr_db(0.0, 0) == 45.0  # unamplified floor
    assert physics.estimate_osnr_db(0.0, 4, extra_loss_db=100.0) == 0.0  # clamped


def test_thresholds_come_from_config():
    """The config default tier is the single threshold authority."""
    physics = OpticalPhysics()
    t = physics.thresholds
    checks = physics.check_power_levels(t["rx_power_los_dbm"] - 0.1)
    assert checks["is_los"] and checks["is_too_low"]
    checks = physics.check_power_levels((t["rx_power_los_dbm"] + t["rx_power_low_dbm"]) / 2)
    assert not checks["is_los"] and checks["is_too_low"]
    checks = physics.check_power_levels(t["rx_power_high_dbm"] + 0.1)
    assert checks["is_too_high"]
    osnr = physics.check_osnr(t["osnr_hard_db"] - 0.1)
    assert osnr["osnr_collapsed"]
    osnr = physics.check_osnr((t["osnr_hard_db"] + t["osnr_warn_db"]) / 2)
    assert osnr["osnr_warning"] and not osnr["osnr_collapsed"]


def test_s01_fiber_cut_raises_los_and_suppression_is_live():
    engine = build_engine()
    edge = service_edge(engine)

    result = engine.execute_simulation(SimulationRequest(
        scenario_id="S01", target_edge=edge, intensity=1.0
    ))

    assert result.success
    assert result.physical_state is not None
    los_links = [l for l in result.physical_state["links"] if l["status"] == "LOS"]
    assert any(l["link_id"] in (f"{edge[0]}-{edge[1]}", f"{edge[1]}-{edge[0]}")
               for l in los_links)

    primaries = {a.alarm_type for a in result.generated_alarms if a.is_primary}
    assert EnhancedAlarmType.OTS_LOS in primaries

    # Suppression now runs after propagation: downstream OMS_LOS_P on the
    # failed span must be marked suppressed by the span's OTS_LOS.
    propagated = [a for a in result.generated_alarms
                  if a.alarm_type == EnhancedAlarmType.OMS_LOS_P]
    assert propagated, "expected service propagation alarms for a cut mid-path edge"
    assert any(a.suppressed_by == EnhancedAlarmType.OTS_LOS for a in propagated)


def test_s02_mild_attenuation_produces_no_alarms():
    """Low intensity (+3.6 dB) keeps power/OSNR in range: no alarm at all."""
    engine = build_engine()
    edge = service_edge(engine)

    result = engine.execute_simulation(SimulationRequest(
        scenario_id="S02", target_edge=edge, intensity=0.3
    ))

    assert result.success
    assert result.generated_alarms == []


def test_s02_severe_attenuation_escalates_to_los():
    """+36 dB extra loss pushes any link below the LOS threshold."""
    engine = build_engine()
    edge = service_edge(engine)

    result = engine.execute_simulation(SimulationRequest(
        scenario_id="S02", target_edge=edge, intensity=3.0
    ))

    assert result.success
    assert EnhancedAlarmType.OTS_LOS in alarm_types(result)


def test_s02_moderate_attenuation_raises_in_pwr_low_with_evidence():
    """Impaired rx between LOS and low-power thresholds -> IN_PWR_LOW only."""
    engine = build_engine()
    edge = service_edge(engine)
    t = engine.physical_twin.thresholds
    base_rx = baseline_rx(engine, edge)
    if base_rx <= t["rx_power_low_dbm"]:
        pytest.skip("baseline already below the low-power threshold")

    # Land the impaired rx halfway between the LOS and low-power thresholds
    target_rx = (t["rx_power_los_dbm"] + t["rx_power_low_dbm"]) / 2
    intensity = (base_rx - target_rx) / 12.0  # S02: 12 dB per intensity

    result = engine.execute_simulation(SimulationRequest(
        scenario_id="S02", target_edge=edge, intensity=intensity
    ))

    assert result.success
    types = alarm_types(result)
    assert EnhancedAlarmType.IN_PWR_LOW in types
    assert EnhancedAlarmType.OTS_LOS not in types

    # Derivation evidence: which quantity crossed which threshold
    alarm = next(a for a in result.generated_alarms
                 if a.alarm_type == EnhancedAlarmType.IN_PWR_LOW)
    assert alarm.evidence["quantity"] == "rx_power_dbm"
    assert alarm.evidence["measured"] <= t["rx_power_low_dbm"]
    assert alarm.evidence["los_threshold"] == t["rx_power_los_dbm"]


def test_s04_mux_failure_state_gated():
    """Mild mux failure keeps the link up; severe failure adds OCH_OCI."""
    engine = build_engine()
    edge = service_edge(engine)

    mild = engine.execute_simulation(SimulationRequest(
        scenario_id="S04", target_edge=edge, intensity=0.3  # +3 dB
    ))
    assert mild.success
    # Hardware-intrinsic primary always fires
    assert EnhancedAlarmType.MUT_LOS in alarm_types(mild)
    # Link unaffected -> no OCH_OCI, no service propagation
    assert EnhancedAlarmType.OCH_OCI not in alarm_types(mild)

    engine2 = build_engine()
    severe = engine2.execute_simulation(SimulationRequest(
        scenario_id="S04", target_edge=edge, intensity=3.0  # +30 dB -> LOS
    ))
    types = alarm_types(severe)
    assert EnhancedAlarmType.MUT_LOS in types
    assert EnhancedAlarmType.OCH_OCI in types
    assert EnhancedAlarmType.OUT_PWR_LOW in types


def test_s06_als_alarms_with_los_propagation():
    """ALS (-60 dB tx) kills the node's incident links and propagates."""
    engine = build_engine()
    edge = service_edge(engine)
    node = edge[0]

    result = engine.execute_simulation(SimulationRequest(
        scenario_id="S06", target_node=node, intensity=1.0
    ))

    assert result.success
    types = alarm_types(result)
    assert EnhancedAlarmType.ALS_TRIGGERED in types
    assert EnhancedAlarmType.LASER_SHUT in types
    # The node's incident links are all LOS in the physical state
    los_ids = {l["link_id"] for l in result.physical_state["links"]
               if l["status"] == "LOS"}
    assert any(node in lid.split("-") for lid in los_ids)
    # Representative link is LOS, so the fault propagates along services
    assert any(a.service_id for a in result.generated_alarms)


def test_s10_alc_fail_routed_to_link_with_state_gating():
    """S10 with a twin surfaces on the resolved link, not system-wide."""
    engine = build_engine()
    edge = service_edge(engine)

    result = engine.execute_simulation(SimulationRequest(
        scenario_id="S10", target_edge=edge, intensity=1.0  # +4 dB
    ))

    assert result.success
    types = alarm_types(result)
    assert EnhancedAlarmType.ALC_ADJUST_FAIL in types
    # +4 dB loss degrades the link vs baseline -> gain-not-achieved follows
    assert EnhancedAlarmType.OA_GAIN_NOT_ACHIEVED in types
    # Injection point recorded as the resolved link
    assert tuple(result.target_edge) == tuple(edge) or \
           tuple(result.target_edge) == (edge[1], edge[0])


def test_multi_fault_cumulative_state_through_executor():
    """Second intervention on the same link sees the first one's damage."""
    engine = build_engine()
    twin = engine.physical_twin
    t = twin.thresholds
    baseline = {l["link_id"]: l for l in twin.compute_baseline()["links"]}

    # Pick a service edge with enough headroom: +12 dB stays in range,
    # cumulative +24 dB crosses the LOS threshold
    edge = None
    link_id = None
    for service in engine.service_manager.get_all_services():
        path = service.path_sequence
        for i in range(len(path) - 1):
            candidate = (path[i], path[i + 1])
            lid = f"{min(candidate)}-{max(candidate)}"
            if lid in baseline and baseline[lid]["rx_power_dbm"] >= -10.0:
                edge, link_id = candidate, lid
                break
        if edge:
            break
    assert edge is not None, "no service edge with enough power headroom"
    base_rx = baseline[link_id]["rx_power_dbm"]

    plan = InterventionPlan(mode="multi_fault", interventions=[
        Intervention(scenario_id="S02", target_edge=list(edge), intensity=1.0,
                     role="primary"),
        Intervention(scenario_id="S02", target_edge=list(edge), intensity=1.0,
                     role="secondary"),
    ])
    events, roots, pattern, physical_state = execute_intervention_plan(engine, plan)

    assert physical_state is not None
    final = {l["link_id"]: l for l in physical_state["links"]}[link_id]
    # +12 dB per intervention, cumulative
    assert final["rx_power_dbm"] == pytest.approx(base_rx - 24.0, abs=0.01)

    # First intervention (+12 dB) stays within tolerance -> no r1- alarms;
    # the cumulative +24 dB crosses the LOS threshold in the second run.
    r1_types = {e.alarm_type for e in events if e.event_id.startswith("r1-")}
    r2_types = {e.alarm_type for e in events if e.event_id.startswith("r2-")}
    assert not (r1_types & {EnhancedAlarmType.IN_PWR_LOW, EnhancedAlarmType.OTS_LOS})
    assert EnhancedAlarmType.OTS_LOS in r2_types


def test_alarm_log_and_statistics_recorded():
    """simulate_scenario appends to alarm_log; statistics are non-zero."""
    engine = build_engine()
    edge = service_edge(engine)

    result = engine.execute_simulation(SimulationRequest(
        scenario_id="S01", target_edge=edge, intensity=1.0
    ))

    log = engine.propagator.alarm_log
    assert len(log) == len(result.generated_alarms) > 0
    # Per-run statistics on the result
    assert result.statistics["total_alarms"] == len(result.generated_alarms)
    assert result.statistics["scenario_distribution"].get("S01", 0) > 0
    # Cumulative statistics over the log
    cumulative = engine.propagator.get_alarm_statistics()
    assert cumulative["total_alarms"] == len(log)


def test_template_replay_when_no_twin_attached():
    """Without a twin, physical scenarios keep the legacy template behavior."""
    engine = build_engine(with_twin=False)
    edge = service_edge(engine)

    result = engine.execute_simulation(SimulationRequest(
        scenario_id="S02", target_edge=edge, intensity=0.3
    ))

    assert result.success
    assert result.physical_state is None
    # Template replay raises IN_PWR_LOW regardless of intensity
    assert EnhancedAlarmType.IN_PWR_LOW in alarm_types(result)
