"""
Intervention Executor - Runs declarative intervention plans (Phase 2).
Executes each intervention through the simulation engine and composes the
resulting event stream for long-tail patterns: multi-fault, intermittent,
masked and recovery. Time is modeled as minute offsets within the step.
Phase 3: attaches physical-twin state (fault -> state -> alarm) and applies
calibrated time jitter / clear delays from the real-data calibration profile.
"""

import copy
import random
from typing import List, Tuple, Dict, Any, Optional

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.simulation_engine import OTNSimulationEngine, SimulationRequest
from core.enhanced_propagator import EnhancedAlarmEvent
from core.physical_twin import PhysicalTwin
from generator.intervention_sampler import InterventionPlan
from generator.calibration import CalibrationProfile
from generator.truth_builder import format_fault_object

# Minute offsets within a step, per pattern
MULTI_FAULT_GAP_MIN = 10        # Between concurrent interventions
MASKING_DELAY_MIN = 20          # Masking fault fires after the masked one
INTERMITTENT_CYCLE_MIN = 30     # Raise-to-raise cycle length
INTERMITTENT_CLEAR_MIN = 15     # Clear fires this long after each raise
RECOVERY_CLEAR_MIN = 30         # Recovery clears fire this long after raise (fallback)


def execute_intervention_plan(engine: OTNSimulationEngine,
                              plan: InterventionPlan,
                              twin: Optional[PhysicalTwin] = None,
                              calibration: Optional[CalibrationProfile] = None
                              ) -> Tuple[List[EnhancedAlarmEvent], List[Dict[str, Any]],
                                         Dict[str, Any], Optional[Dict[str, Any]]]:
    """
    Execute an intervention plan and compose the step's event stream.

    Args:
        engine: Simulation engine (network and services already initialized)
        plan: InterventionPlan from the sampler
        twin: PhysicalTwin for the current topology (Phase 3, optional)
        calibration: CalibrationProfile for jitter/clear-delay (Phase 3, optional)

    Returns:
        (events, roots, pattern_meta, physical_state):
          events - merged EnhancedAlarmEvent list with event_kind and offsets
          roots - per-intervention root-cause records
          pattern_meta - {"mode": ..., "cycles": ...}
          physical_state - twin state snapshot (None when twin is disabled)
    """
    jitter_std = calibration.time_jitter_min if calibration else 0.0
    clear_delay = calibration.clear_delay_min if calibration else float(RECOVERY_CLEAR_MIN)

    all_events: List[EnhancedAlarmEvent] = []
    roots: List[Dict[str, Any]] = []

    for idx, intervention in enumerate(plan.interventions):
        request = SimulationRequest(
            scenario_id=intervention.scenario_id,
            target_node=intervention.target_node,
            target_edge=tuple(intervention.target_edge) if intervention.target_edge else None,
            service_count=0  # Reuse existing services
        )
        result = engine.execute_simulation(request)
        if not result.success:
            print(f"    Intervention failed: {result.error_message}")
            continue

        run_events = result.generated_alarms
        _prefix_event_ids(run_events, f"r{idx + 1}-")

        offset = _jitter(_base_offset(plan.mode, idx), jitter_std)
        for event in run_events:
            event.occur_offset_min = offset
        all_events.extend(run_events)

        roots.append({
            "root_cause_id": intervention.scenario_id,
            "scenario_name": result.scenario_name,
            "fault_object": format_fault_object(result.target_node, result.target_edge),
            "fault_intensity": intervention.intensity,
            "role": intervention.role
        })

    if plan.mode == "intermittent":
        all_events = _expand_intermittent(all_events, plan.cycles, jitter_std)
    elif plan.clear_at_end:
        all_events = all_events + [
            _make_clear(event, clear_delay) for event in all_events
        ]

    pattern_meta = {"mode": plan.mode, "cycles": plan.cycles}

    physical_state = None
    if twin is not None:
        impairments = [
            {"scenario_id": i.scenario_id, "target_node": i.target_node,
             "target_edge": i.target_edge, "intensity": i.intensity}
            for i in plan.interventions
        ]
        physical_state = twin.compute_state(impairments)

    return all_events, roots, pattern_meta, physical_state


def _jitter(offset_min: float, jitter_std: float) -> float:
    """Add calibrated Gaussian jitter to a minute offset (never negative)."""
    if jitter_std <= 0:
        return float(offset_min)
    return round(max(0.0, offset_min + random.gauss(0, jitter_std)), 2)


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
                         cycles: int, jitter_std: float = 0.0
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
                               jitter_std)
        expanded.extend(_make_clear(e, clear_offset) for e in cycle_raises)
        # Next cycle: duplicate the original raises
        if cycle + 1 < cycles:
            cycle_raises = []
            raise_offset = _jitter((cycle + 1) * INTERMITTENT_CYCLE_MIN, jitter_std)
            for event in events:
                dup = copy.copy(event)
                dup.event_id = f"{event.event_id}-dup{cycle + 1}"
                dup.event_kind = "duplicate"
                dup.occur_offset_min = raise_offset
                cycle_raises.append(dup)
            expanded.extend(cycle_raises)

    return expanded
