"""
Intervention Executor - Runs declarative intervention plans (Phase 2).
Executes each intervention through the simulation engine and composes the
resulting event stream for long-tail patterns: multi-fault, intermittent,
masked and recovery. Time is modeled as minute offsets within the step.
Phase 3: physical state is computed inside the engine (fault -> state ->
alarm); the executor threads cumulative impairments through each request so
later interventions see the damage left by earlier ones, and applies
calibrated time jitter / clear delays from the real-data calibration profile.
Stage C: for physical scenarios, intermittent/recovery lifecycles emerge from
the twin's time trajectory + the alarm processing model (hysteresis + soak)
instead of scripted duplicate/clear expansion; non-physical scenarios keep
the scripted fallback.
"""

import copy
import random
from typing import List, Tuple, Dict, Any, Optional

from config.config import GeneratorConfig
from core.alarm_processing import apply_alarm_processing
from core.simulation_engine import OTNSimulationEngine, SimulationRequest
from core.enhanced_propagator import EnhancedAlarmEvent
from generator.intervention_sampler import InterventionPlan
from generator.calibration import CalibrationProfile
from generator.truth_builder import build_root_record

# Minute offsets within a step, per pattern
MULTI_FAULT_GAP_MIN = 10        # Between concurrent interventions
MASKING_DELAY_MIN = 20          # Masking fault fires after the masked one
INTERMITTENT_CYCLE_MIN = 30     # Raise-to-raise cycle length
INTERMITTENT_CLEAR_MIN = 15     # Clear fires this long after each raise
RECOVERY_CLEAR_MIN = 30         # Recovery clears fire this long after raise (fallback)


def execute_intervention_plan(engine: OTNSimulationEngine,
                              plan: InterventionPlan,
                              calibration: Optional[CalibrationProfile] = None,
                              rng: Optional[random.Random] = None,
                              config: Optional[GeneratorConfig] = None
                              ) -> Tuple[List[EnhancedAlarmEvent], List[Dict[str, Any]],
                                         Dict[str, Any], Optional[Dict[str, Any]]]:
    """
    Execute an intervention plan and compose the step's event stream.

    Args:
        engine: Simulation engine (network and services already initialized;
                physical twin attached via engine.set_physical_twin if enabled)
        plan: InterventionPlan from the sampler
        calibration: CalibrationProfile for jitter/clear-delay (Phase 3, optional)
        rng: Randomness source for jitter/offset sampling; None falls back
            to the global ``random`` module (legacy behavior)
        config: GeneratorConfig for the alarm-processing model (stage C);
            None uses the config defaults

    Returns:
        (events, roots, pattern_meta, physical_state):
          events - merged EnhancedAlarmEvent list with event_kind and offsets
          roots - per-intervention root-cause records
          pattern_meta - {"mode": ..., "cycles": ..., "emergent": bool}
          physical_state - cumulative twin state snapshot after the last
            physical intervention (None when no twin is attached or no
            physical scenario ran)
    """
    r = rng if rng is not None else random
    config = config or GeneratorConfig()
    jitter_std = calibration.time_jitter_min if calibration else 0.0
    clear_delay = calibration.clear_delay_min if calibration else float(RECOVERY_CLEAR_MIN)

    all_events: List[EnhancedAlarmEvent] = []
    roots: List[Dict[str, Any]] = []
    prior_impairments: List[Dict[str, Any]] = []
    physical_state: Optional[Dict[str, Any]] = None
    emergent_done = False  # stage C: lifecycle emerged from physics

    for idx, intervention in enumerate(plan.interventions):
        request = SimulationRequest(
            scenario_id=intervention.scenario_id,
            target_node=intervention.target_node,
            target_edge=tuple(intervention.target_edge) if intervention.target_edge else None,
            service_count=0,  # Reuse existing services
            intensity=intervention.intensity,
            prior_impairments=prior_impairments
        )
        log_mark = len(engine.propagator.alarm_log)
        result = engine.execute_simulation(request)
        if not result.success:
            print(f"    Intervention failed: {result.error_message}")
            continue

        run_events = result.generated_alarms
        _prefix_event_ids(run_events, f"r{idx + 1}-")

        offset = _jitter(_base_offset(plan.mode, idx), jitter_std, r)

        # Stage C: for physical scenarios, derive the intermittent/recovery
        # lifecycle from the twin's time trajectory + alarm processing model
        lifecycle = None
        if (engine.physical_twin is not None and result.physical_state is not None
                and (plan.mode == "intermittent" or plan.clear_at_end)):
            lifecycle = _emergent_lifecycle(
                engine, intervention, result, plan,
                offset, clear_delay, config, r, prefix=f"r{idx + 1}-")
        if lifecycle is not None:
            # The emergent stream replaces the mean-state run; drop that
            # run's log entries so the log matches the emitted stream
            del engine.propagator.alarm_log[log_mark:log_mark + len(run_events)]
            all_events.extend(lifecycle)
            emergent_done = True
        else:
            for event in run_events:
                event.occur_offset_min = offset
            all_events.extend(run_events)

        roots.append(build_root_record(intervention, result))

        if result.physical_state is not None:
            # Cumulative state (with resolved injection points) already
            # includes this intervention; carry it into the next request
            physical_state = result.physical_state
            prior_impairments = list(result.physical_state.get("impairments",
                                                               prior_impairments))

    if plan.mode == "intermittent" and not emergent_done:
        all_events = _expand_intermittent(all_events, plan.cycles, jitter_std, r)
    elif plan.clear_at_end and not emergent_done:
        all_events = all_events + [
            _make_clear(event, clear_delay) for event in all_events
        ]

    pattern_meta = {"mode": plan.mode, "cycles": plan.cycles,
                    "emergent": emergent_done}

    return all_events, roots, pattern_meta, physical_state


def _emergent_lifecycle(engine: OTNSimulationEngine, intervention, result,
                        plan: InterventionPlan,
                        offset: float, clear_delay: float,
                        config: GeneratorConfig,
                        rng: random.Random,
                        prefix: str) -> Optional[List[EnhancedAlarmEvent]]:
    """Derive raise/clear timing from the physical time series (stage C).

    Builds the intervention's trajectory (random-walk for intermittent,
    step-with-repair for recovery), samples the twin state over the step,
    and runs the alarm processing model on the decision link's margin.
    The alarm *set* is re-derived at the first raise time (the mean state
    may show no symptom while the trajectory's dips cross the threshold).
    Returns None when the scenario has no physical observable (the caller
    falls back to scripted expansion).
    """
    twin = engine.physical_twin
    impairments = list(result.physical_state.get("impairments", []))
    if not impairments:
        return None

    interval = config.trajectory_sample_interval_min
    traj: Dict[str, Any] = {"onset_min": offset}
    if plan.mode == "intermittent":
        traj["shape"] = "random_walk"
        traj["walk_std_db"] = config.intermittent_walk_std_db
        horizon = offset + max(1, plan.cycles) * INTERMITTENT_CYCLE_MIN
    else:  # recovery: the fault is repaired clear_delay after onset
        traj["shape"] = "step"
        traj["clear_min"] = offset + clear_delay
        horizon = offset + clear_delay + config.alarm_clear_soak_min + 2 * interval

    target = dict(impairments[-1])
    target["trajectory"] = traj
    series_imps = impairments[:-1] + [target]

    times = []
    t = offset
    while t <= horizon:
        times.append(round(t, 2))
        t += interval
    states, effective = twin.compute_state_series(series_imps, times, rng)

    samples = []
    for t, state in zip(times, states):
        if rng.random() < config.measurement_missing_prob:
            continue  # stage D: telemetry dropout, this poll never happened
        margin = twin.representative_margin_db(
            state, intervention.scenario_id,
            target.get("target_node"), target.get("target_edge"))
        if margin is None:
            return None  # no physical observable -> scripted fallback
        samples.append((t, margin))

    lifecycle_events = apply_alarm_processing(
        samples, raise_soak_min=config.alarm_raise_soak_min,
        clear_soak_min=config.alarm_clear_soak_min,
        hysteresis_db=config.alarm_hysteresis_db)
    raises = [t for t, kind in lifecycle_events if kind == "raise"]
    if not raises:
        return []  # never crossed a threshold: no alarms at all

    # Re-derive the alarm set from the state at the first raise time. The
    # initial (trajectory-free) run may have produced no alarms at all when
    # the mean fault level is sub-threshold. This run's log entries are kept
    # (they are the emitted stream); the caller drops the initial run's.
    raise_idx = times.index(raises[0])
    raise_run = engine.execute_simulation(SimulationRequest(
        scenario_id=intervention.scenario_id,
        target_node=target.get("target_node"),
        target_edge=tuple(target["target_edge"]) if target.get("target_edge") else None,
        service_count=0,
        intensity=0.0,  # raise-time state carried entirely by prior_impairments
        prior_impairments=effective[raise_idx]
    ))
    raise_events = raise_run.generated_alarms
    _prefix_event_ids(raise_events, prefix)

    out: List[EnhancedAlarmEvent] = []
    raise_count = 0
    last_cycle: List[EnhancedAlarmEvent] = []
    for t, kind in lifecycle_events:
        if kind == "raise":
            if raise_count == 0:
                for e in raise_events:
                    e.occur_offset_min = t
                last_cycle = list(raise_events)
            else:
                last_cycle = []
                for e in raise_events:
                    dup = copy.copy(e)
                    dup.event_id = f"{e.event_id}-dup{raise_count}"
                    dup.event_kind = "duplicate"
                    dup.occur_offset_min = t
                    last_cycle.append(dup)
            out.extend(last_cycle)
            raise_count += 1
        else:
            for e in last_cycle:
                out.append(_make_clear(e, t))
    return out


def _jitter(offset_min: float, jitter_std: float,
            rng: Optional[random.Random] = None) -> float:
    """Add calibrated Gaussian jitter to a minute offset (never negative).

    rng None falls back to the global ``random`` module (legacy behavior).
    """
    if jitter_std <= 0:
        return float(offset_min)
    r = rng if rng is not None else random
    return round(max(0.0, offset_min + r.gauss(0, jitter_std)), 2)


def _prefix_event_ids(events: List[EnhancedAlarmEvent], prefix: str) -> None:
    """Prefix event ids of one intervention run to keep them unique per step."""
    id_map = {}
    for event in events:
        if event.event_id:
            id_map[event.event_id] = prefix + event.event_id
    for event in events:
        if event.event_id in id_map:
            event.event_id = id_map[event.event_id]
        if event.chain_id:
            for old, new in id_map.items():
                if event.chain_id == old or event.chain_id.startswith(old + "|"):
                    event.chain_id = new + event.chain_id[len(old):]
                    break
        if event.parent_alarm_id in id_map:
            event.parent_alarm_id = id_map[event.parent_alarm_id]


def _base_offset(mode: str, intervention_idx: int) -> int:
    """Minute offset at which an intervention's raises fire."""
    if mode == "multi_fault":
        return intervention_idx * MULTI_FAULT_GAP_MIN
    if mode == "masked":
        return intervention_idx * MASKING_DELAY_MIN
    return 0


def _make_clear(event: EnhancedAlarmEvent, offset_min: float) -> EnhancedAlarmEvent:
    """Create the clear (recovery) counterpart of a raise event."""
    clear = copy.copy(event)
    clear.event_id = f"{event.event_id}-clear"
    clear.event_kind = "clear"
    clear.parent_alarm_id = event.event_id
    clear.occur_offset_min = offset_min
    return clear


def _expand_intermittent(events: List[EnhancedAlarmEvent],
                         cycles: int, jitter_std: float = 0.0,
                         rng: Optional[random.Random] = None
                         ) -> List[EnhancedAlarmEvent]:
    """
    Expand raise events into raise/clear cycles:
    cycle 0 keeps the original raises, later cycles are duplicates.
    """
    expanded = list(events)
    cycle_raises = list(events)

    for cycle in range(cycles):
        # Clear this cycle's raises
        clear_offset = _jitter(cycle * INTERMITTENT_CYCLE_MIN + INTERMITTENT_CLEAR_MIN,
                               jitter_std, rng)
        expanded.extend(_make_clear(e, clear_offset) for e in cycle_raises)
        # Next cycle: duplicate the original raises
        if cycle + 1 < cycles:
            cycle_raises = []
            raise_offset = _jitter((cycle + 1) * INTERMITTENT_CYCLE_MIN, jitter_std, rng)
            for event in events:
                dup = copy.copy(event)
                dup.event_id = f"{event.event_id}-dup{cycle + 1}"
                dup.event_kind = "duplicate"
                dup.occur_offset_min = raise_offset
                cycle_raises.append(dup)
            expanded.extend(cycle_raises)

    return expanded
