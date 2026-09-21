"""
Tests for physical model stage C: time trajectories + the alarm
processing model (hysteresis + soak), from which intermittent and
recovery lifecycles emerge instead of being scripted.

- core/alarm_processing.py: raise/clear with soak times and hysteresis
- PhysicalTwin.compute_state_series: step / ramp / random-walk envelopes
- intervention_executor: physical scenarios derive intermittent/recovery
  event streams from the state series; non-physical scenarios keep the
  scripted fallback
"""

import random

import pytest

from core.alarm_processing import apply_alarm_processing, margin_db
from core.physical_twin import PhysicalTwin
from generator.intervention_executor import (
    INTERMITTENT_CYCLE_MIN, execute_intervention_plan)
from generator.intervention_sampler import Intervention, InterventionPlan

from test_physical_causality import build_engine, service_edge

SEED = 42
THRESHOLDS = {"rx_power_low_dbm": -25.0, "osnr_warn_db": 20.0}


# ----------------------------------------------------------------------
# Alarm processing model
# ----------------------------------------------------------------------

def test_processing_soak_delays_raise():
    """Violation must persist for raise_soak before the raise fires."""
    # violated from t=0 to 4, recovered at 5; soak 2 -> raise dated at 0
    samples = [(t, -1.0 if t < 5 else 5.0) for t in range(0, 11, 1)]
    events = apply_alarm_processing(samples, raise_soak_min=2.0,
                                    clear_soak_min=2.0, hysteresis_db=1.0)
    assert events == [(0, "raise"), (5, "clear")]


def test_processing_ignores_short_blips():
    """A violation shorter than the soak time raises nothing."""
    samples = [(0, 5.0), (5, -1.0), (6, 5.0), (10, 5.0)]
    events = apply_alarm_processing(samples, raise_soak_min=2.0,
                                    clear_soak_min=2.0, hysteresis_db=1.0)
    assert events == []


def test_processing_hysteresis_blocks_early_clear():
    """Margin must exceed +hysteresis (not just 0) to start clearing."""
    samples = [(0, -2.0), (5, 0.5), (10, 0.5), (15, 0.5),
               (20, 2.0), (25, 2.0), (30, 2.0)]
    events = apply_alarm_processing(samples, raise_soak_min=0.0,
                                    clear_soak_min=5.0, hysteresis_db=1.0)
    # raise at 0; margin 0.5 < hysteresis 1.0 keeps the alarm up;
    # recovery run starts at 20, soak 5 -> clear dated at 20
    assert events == [(0, "raise"), (20, "clear")]


def test_processing_flapping_produces_cycles():
    """Oscillating margin -> alternating raise/clear (intermittent shape)."""
    margins = [-1, -1, -1, 3, 3, 3, -1, -1, -1, 3, 3, 3]
    samples = [(float(5 * i), float(m)) for i, m in enumerate(margins)]
    events = apply_alarm_processing(samples, raise_soak_min=5.0,
                                    clear_soak_min=5.0, hysteresis_db=1.0)
    kinds = [k for _, k in events]
    assert kinds == ["raise", "clear", "raise", "clear"]


def test_margin_db_combines_power_and_osnr():
    link = {"rx_power_dbm": -24.0, "osnr_db": 19.0}
    # osnr margin 19-20 = -1 dominates rx margin -24+25 = +1
    assert margin_db(link, THRESHOLDS) == pytest.approx(-1.0)


# ----------------------------------------------------------------------
# Twin time trajectories
# ----------------------------------------------------------------------

def _series_for(trajectory, times, seed=SEED):
    """S02 series on a small engine twin with the given trajectory."""
    engine = build_engine()
    edge = service_edge(engine)
    imp = {"scenario_id": "S02", "target_edge": list(edge),
           "intensity": 1.0, "trajectory": trajectory}
    twin = engine.physical_twin
    states, _effective = twin.compute_state_series([imp], times,
                                                   random.Random(seed))
    return twin, edge, states


def _rx_of(twin, state, edge):
    lid = "-".join(sorted([str(edge[0]), str(edge[1])]))
    link = next(l for l in state["links"] if l["link_id"] == lid)
    d = twin.direction_of(twin._key_by_link_id[lid], str(edge[0]), str(edge[1]))
    return link["directions"][d]["rx_power_dbm"]


def test_step_trajectory_onset_and_clear():
    """Step with clear_min: fault active only in [onset, clear)."""
    times = [0.0, 10.0, 20.0, 30.0, 40.0]
    twin, edge, series = _series_for(
        {"shape": "step", "onset_min": 10.0, "clear_min": 30.0}, times)
    rxs = [_rx_of(twin, s, edge) for s in series]
    assert rxs[0] == rxs[4]  # before onset and after clear: baseline
    assert rxs[1] == rxs[2] < rxs[0]  # active window degraded


def test_ramp_trajectory_grows_monotonically():
    """Ramp: the rx drop deepens linearly until the ramp completes."""
    times = [0.0, 10.0, 20.0, 30.0]
    twin, edge, series = _series_for(
        {"shape": "ramp", "onset_min": 0.0, "ramp_min": 20.0}, times)
    rxs = [_rx_of(twin, s, edge) for s in series]
    assert rxs[0] > rxs[1] > rxs[2]
    assert rxs[2] == pytest.approx(rxs[3], abs=0.01)  # ramp complete


def test_random_walk_reproducible_per_seed():
    """Same seed -> same fluctuation series; different seed -> different."""
    times = [float(5 * i) for i in range(12)]
    traj = {"shape": "random_walk", "onset_min": 0.0, "walk_std_db": 1.5}
    _, edge, s1 = _series_for(traj, times, seed=1)
    twin2, edge2, s2 = _series_for(traj, times, seed=1)
    _, _, s3 = _series_for(traj, times, seed=7)
    assert [_rx_of(twin2, s, edge2) for s in s1] == \
           [_rx_of(twin2, s, edge2) for s in s2]
    rx1 = [_rx_of(twin2, s, edge2) for s in s1]
    rx3 = [_rx_of(twin2, s, edge2) for s in s3]
    assert rx1 != rx3


# ----------------------------------------------------------------------
# Emergent executor lifecycles
# ----------------------------------------------------------------------

def test_intermittent_emerges_from_walk_near_threshold():
    """Marginal S02 + random walk: raise/clear cycles emerge; the scripted
    30/15-min grid is gone (offsets come from the state series)."""
    engine = build_engine()
    edge = service_edge(engine)
    twin = engine.physical_twin
    t = twin.thresholds
    # Choose intensity so the mean margin straddles the low-power threshold
    key = twin._link_key(str(edge[0]), str(edge[1]))
    base = {l["link_id"]: l for l in twin.compute_baseline()["links"]}
    base_rx = base[f"{key[0]}-{key[1]}"]["rx_power_dbm"]
    intensity = (base_rx - t["rx_power_low_dbm"]) / 12.0  # mean drop lands on threshold
    if intensity <= 0:
        pytest.skip("baseline already below the low-power threshold")

    plan = InterventionPlan(mode="intermittent", cycles=3, interventions=[
        Intervention(scenario_id="S02", target_edge=list(edge),
                     intensity=intensity, role="primary"),
    ])
    events, roots, meta, _ = execute_intervention_plan(
        engine, plan, rng=random.Random(SEED))

    assert meta["emergent"] is True
    kinds = {e.event_kind for e in events}
    assert "duplicate" in kinds and "clear" in kinds
    # Emergent timing: not the scripted grid (30/15-min marks)
    offsets = sorted({e.occur_offset_min for e in events})
    assert any(o % INTERMITTENT_CYCLE_MIN != 0 for o in offsets)


def test_recovery_clear_emerges_after_soak():
    """Recovery: clear fires at repair time + clear soak, not at the
    scripted clear_delay."""
    engine = build_engine()
    edge = service_edge(engine)
    clear_delay = 30.0

    plan = InterventionPlan(mode="recovery", clear_at_end=True, interventions=[
        Intervention(scenario_id="S02", target_edge=list(edge),
                     intensity=1.0, role="primary"),
    ])
    events, roots, meta, _ = execute_intervention_plan(
        engine, plan, rng=random.Random(SEED))

    assert meta["emergent"] is True
    clears = [e for e in events if e.event_kind == "clear"]
    raises = [e for e in events if e.event_kind == "raise"]
    assert raises and clears
    # Clear must follow the repair (clear_delay) plus the clear soak
    assert all(c.occur_offset_min >= clear_delay for c in clears)
    assert all(c.occur_offset_min > r.occur_offset_min
               for c, r in zip(clears, raises))


def test_intermittent_scripted_fallback_without_twin():
    """Non-physical path: no twin -> scripted duplicate/clear expansion."""
    engine = build_engine(with_twin=False)
    edge = service_edge(engine)
    plan = InterventionPlan(mode="intermittent", cycles=2, interventions=[
        Intervention(scenario_id="S02", target_edge=list(edge),
                     intensity=1.0, role="primary"),
    ])
    events, _, meta, _ = execute_intervention_plan(
        engine, plan, rng=random.Random(SEED))
    assert meta["emergent"] is False
    kinds = {e.event_kind for e in events}
    assert "duplicate" in kinds and "clear" in kinds


def test_intermittent_scripted_fallback_for_protocol_scenario():
    """S15 (protocol, kind none in the twin) keeps scripted expansion even
    with a twin attached."""
    engine = build_engine()
    plan = InterventionPlan(mode="intermittent", cycles=2, interventions=[
        Intervention(scenario_id="S15", intensity=1.0, role="primary"),
    ])
    events, _, meta, _ = execute_intervention_plan(
        engine, plan, rng=random.Random(SEED))
    assert meta["emergent"] is False
    kinds = {e.event_kind for e in events}
    assert "duplicate" in kinds and "clear" in kinds
