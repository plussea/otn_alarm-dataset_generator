"""
Tests for physical model stage D: the measurement model.

Telemetry != truth: threshold checks, alarm gating, evidence and the
stage-C margin series all run on measured values (Gaussian readout noise
+ quantization), and series polls can drop out entirely (missing samples).
"""

import random

import pytest

from core.physical_twin import PhysicalTwin
from core.simulation_engine import SimulationRequest
from generator.intervention_executor import execute_intervention_plan
from generator.intervention_sampler import Intervention, InterventionPlan

from test_channel_cascade import ring_twin
from test_physical_causality import build_engine, service_edge

SEED = 42


# ----------------------------------------------------------------------
# Measurement function
# ----------------------------------------------------------------------

def test_measurement_quantizes_and_noises():
    """Measured values snap to the quantization step and scatter by ~std."""
    twin = ring_twin(measurement_noise_std_db=0.3, measurement_quant_step_db=0.1)
    readings = [twin._measure_value(-20.0) for _ in range(400)]
    # All readings are multiples of the 0.1 step
    assert all(abs(r / 0.1 - round(r / 0.1)) < 1e-6 for r in readings)
    mean = sum(readings) / len(readings)
    var = sum((r - mean) ** 2 for r in readings) / len(readings)
    assert abs(mean - (-20.0)) < 0.05
    assert var ** 0.5 == pytest.approx(0.3, abs=0.05)


def test_measurement_deterministic_per_seed():
    """Same twin seed -> same measurement stream."""
    t1 = ring_twin()
    t2 = ring_twin()
    assert [t1._measure_value(-20.0) for _ in range(20)] == \
           [t2._measure_value(-20.0) for _ in range(20)]


def test_zero_noise_gives_pure_quantization():
    """std=0: measured == quantized(true), no scatter."""
    twin = ring_twin(measurement_noise_std_db=0.0, measurement_quant_step_db=0.1)
    assert twin._measure_value(-20.04) == pytest.approx(-20.0)
    assert twin._measure_value(-20.06) == pytest.approx(-20.1)
    assert twin._measure_value(-20.04) == twin._measure_value(-20.04)


# ----------------------------------------------------------------------
# Decision points use measured values
# ----------------------------------------------------------------------

def test_checks_consistent_with_measured_values():
    """extract_context checks track the measured value, not the truth."""
    twin = ring_twin()
    state = twin.compute_state([{"scenario_id": "S02", "target_node": "N0",
                                 "intensity": 1.0}])
    ctx = twin.extract_context(state, "S02", target_node="N0")
    link = ctx.get("link") or ctx.get("representative_link")
    assert "rx_power_meas_dbm" in link and "osnr_meas_dbm" in link
    t = twin.thresholds
    assert link["checks"]["is_los"] == (link["rx_power_meas_dbm"] <= t["rx_power_los_dbm"])
    assert link["checks"]["is_too_low"] == (link["rx_power_meas_dbm"] <= t["rx_power_low_dbm"])
    assert link["checks"]["osnr_warning"] == \
        (t["osnr_hard_db"] < link["osnr_meas_dbm"] <= t["osnr_warn_db"])


def test_evidence_reports_measured_value():
    """Alarm evidence carries the measured telemetry value."""
    engine = build_engine()
    edge = service_edge(engine)
    t = engine.physical_twin.thresholds
    base = {l["link_id"]: l for l in engine.physical_twin.compute_baseline()["links"]}
    key = "-".join(sorted([str(edge[0]), str(edge[1])]))
    base_rx = base[key]["rx_power_dbm"]
    if base_rx <= t["rx_power_low_dbm"]:
        pytest.skip("baseline already below the low-power threshold")
    target_rx = (t["rx_power_los_dbm"] + t["rx_power_low_dbm"]) / 2
    intensity = (base_rx - target_rx) / 12.0

    result = engine.execute_simulation(SimulationRequest(
        scenario_id="S02", target_edge=edge, intensity=intensity))

    from core.enhanced_propagator import EnhancedAlarmType
    alarm = next((a for a in result.generated_alarms
                  if a.alarm_type == EnhancedAlarmType.IN_PWR_LOW), None)
    assert alarm is not None
    measured = alarm.evidence["measured"]
    assert measured <= t["rx_power_low_dbm"]
    # Measured is close to (but generally not equal to) the truth
    assert abs(measured - target_rx) < 1.0


def test_margin_uses_measured_values():
    """representative_margin_db reflects the measured values in ctx."""
    twin = ring_twin(measurement_noise_std_db=0.0)
    state = twin.compute_state([])
    margin = twin.representative_margin_db(state, "S02", target_node="N0")
    ctx = twin.extract_context(state, "S02", target_node="N0")
    link = ctx.get("link") or ctx.get("representative_link")
    t = twin.thresholds
    expected = min(link["rx_power_meas_dbm"] - t["rx_power_low_dbm"],
                   link["osnr_meas_dbm"] - t["osnr_warn_db"])
    assert margin == pytest.approx(expected, abs=0.01)


# ----------------------------------------------------------------------
# Missing samples in the series path
# ----------------------------------------------------------------------

def test_series_polls_drop_out_with_missing_prob():
    """missing_prob=1: every poll drops -> no violation ever observed -> no alarms."""
    engine = build_engine()
    edge = service_edge(engine)
    from config.config import GeneratorConfig
    config = GeneratorConfig(measurement_missing_prob=1.0)

    plan = InterventionPlan(mode="recovery", clear_at_end=True, interventions=[
        Intervention(scenario_id="S02", target_edge=list(edge),
                     intensity=3.0, role="primary"),
    ])
    events, _, meta, _ = execute_intervention_plan(
        engine, plan, rng=random.Random(SEED), config=config)
    assert meta["emergent"] is True
    assert events == []  # nothing was ever measured -> nothing raised
