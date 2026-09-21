"""
Truth Builder - Assembles ground-truth fields for each simulation step.
Builds the five field groups defined in the rebuild PRD:
sample identity, root cause, propagation, business impact, evaluation.
Phase 2: supports multi-root intervention plans and event kinds
(raise / clear / duplicate) with per-event time offsets.
"""

from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional

from core.enhanced_propagator import EnhancedAlarmEvent, AlarmSeverity
from config.config import GeneratorConfig
from generator.location_generator import LocationGenerator

STEP_TIME_FORMAT = "%Y/%m/%d %H:%M"


def format_fault_object(target_node: Optional[str],
                        target_edge) -> str:
    """Format the fault injection point as a stable fault object id."""
    if target_edge:
        return f"{target_edge[0]}-{target_edge[1]}"
    if target_node:
        return target_node
    return "system-wide"


def shift_step_time(step_time: str, offset_min: float) -> str:
    """Shift a formatted step time by a minute offset."""
    dt = datetime.strptime(step_time, STEP_TIME_FORMAT) + timedelta(minutes=offset_min)
    return dt.strftime(STEP_TIME_FORMAT)


def build_root_record(intervention, result) -> Dict[str, Any]:
    """
    Assemble the root-cause record for one executed intervention.

    Args:
        intervention: Intervention from the plan (scenario id, intensity, role)
        result: SimulationResult from the engine (scenario name, resolved target)

    Returns:
        Root-cause dict consumed by build_step_dossier
    """
    return {
        "root_cause_id": intervention.scenario_id,
        "scenario_name": result.scenario_name,
        "fault_object": format_fault_object(result.target_node, result.target_edge),
        "fault_intensity": intervention.intensity,
        "role": intervention.role
    }


def build_step_dossier(events: List[EnhancedAlarmEvent],
                       roots: List[Dict[str, Any]], *,
                       pattern: Dict[str, Any] = None,
                       episode_idx: int, step_idx: int,
                       step_seed: int, topology_id: str, step_time: str,
                       total_services: int = 0,
                       physical_state: Dict[str, Any] = None,
                       scenario_catalog: Dict[str, Any] = None,
                       config: GeneratorConfig = None) -> Dict[str, Any]:
    """
    Build the ground-truth dossier for a single simulation step.

    Args:
        events: Merged alarm events for this step (all event kinds)
        roots: Root-cause records (one per intervention); first is primary
        pattern: {"mode": ..., "cycles": ...} of the intervention plan
        episode_idx: Episode index (1-based)
        step_idx: Step index within the episode (1-based)
        step_seed: Derived random seed actually used for this step
        topology_id: Topology identifier
        step_time: Formatted step time string
        total_services: Total services in the episode network
        physical_state: Physical-twin state snapshot (Phase 3, optional)
        scenario_catalog: Scenario definitions for template cross-check
            (propagator.active_scenarios; optional)
        config: GeneratorConfig for thresholds and caps

    Returns:
        Dossier dictionary with the five truth field groups
    """
    config = config or GeneratorConfig()
    pattern = pattern or {"mode": "normal", "cycles": 1}
    primary_root = roots[0]

    episode_id = f"ep{episode_idx:03d}"
    trace_id = f"{episode_id}-step{step_idx:04d}"

    # --- Group: propagation (per-alarm truth) ---
    location_generator = LocationGenerator()
    alarm_entries = [_alarm_to_truth_entry(a, step_time, location_generator)
                     for a in events]

    # --- Group: business impact (raise events only; clears carry no impact) ---
    raise_events = [e for e in events if e.event_kind != "clear"]
    affected_service_ids = sorted({e.service_id for e in raise_events if e.service_id})
    impact_level = _classify_impact(len(affected_service_ids), total_services)

    # --- Group: evaluation ---
    false_roots = _collect_false_root_candidates(raise_events,
                                                 config.false_root_candidate_cap)
    difficulty = _classify_difficulty(raise_events,
                                      config.difficulty_alarm_thresholds,
                                      pattern, len(roots))

    return {
        # Sample identity
        "episode_id": episode_id,
        "trace_id": trace_id,
        "random_seed": step_seed,
        "topology_id": topology_id,
        "step_time": step_time,
        # Root cause (primary root keeps Phase-1-compatible flat fields)
        "root_cause_id": primary_root["root_cause_id"],
        "scenario_name": primary_root.get("scenario_name", ""),
        "fault_object": primary_root["fault_object"],
        "fault_intensity": primary_root["fault_intensity"],
        # All roots (multi-fault / masked patterns have more than one)
        "root_causes": roots,
        "pattern": pattern,
        # Physical twin state (Phase 3: fault -> state -> alarm evidence)
        "physical_state": physical_state,
        # Propagation truth lives on each alarm entry
        "alarms": alarm_entries,
        # Template cross-check warnings (state-derived vs expected alarms)
        "validation_warnings": validate_against_template(scenario_catalog, roots, events),
        # Business impact
        "business_impact": {
            "affected_service_ids": affected_service_ids,
            "affected_services": len(affected_service_ids),
            "total_services": total_services,
            "protection_switch": False,  # Protection switching not simulated in Phase 1
            "impact_level": impact_level
        },
        # Evaluation
        "evaluation": {
            "top1_truth": primary_root["fault_object"],
            "secondary_truths": [r["fault_object"] for r in roots[1:]],
            "false_root_candidates": false_roots,
            "difficulty_level": difficulty
        }
    }


def _patch_location_info(alarm: EnhancedAlarmEvent,
                         location_generator: LocationGenerator) -> str:
    """
    Ensure the alarm carries a full subrack-level location string.
    Enriched locations (containing "subrack") pass through; missing or
    partial ones are regenerated via LocationGenerator.
    """
    location_info = alarm.location_info
    if location_info and "subrack" in location_info:
        return location_info
    location_info = location_generator.generate_location(
        alarm.node_id,
        alarm.alarm_type.value
    )
    if "subrack" not in location_info:
        location_info = f"0-subrack-1-{location_info}"
    return location_info


def alarm_events_to_entries(events: List[EnhancedAlarmEvent],
                            step_time: str,
                            location_generator: LocationGenerator = None
                            ) -> List[Dict[str, Any]]:
    """
    Serialize raw alarm events into dossier-style alarm entries.
    Standalone helper for callers that need the dossier alarm
    representation without building a full step dossier (e.g. the UI).
    """
    location_generator = location_generator or LocationGenerator()
    return [_alarm_to_truth_entry(e, step_time, location_generator) for e in events]


def _alarm_to_truth_entry(alarm: EnhancedAlarmEvent, step_time: str,
                          location_generator: LocationGenerator = None
                          ) -> Dict[str, Any]:
    """Serialize one alarm event with its propagation truth fields."""
    offset = getattr(alarm, "occur_offset_min", 0) or 0
    return {
        "event_id": alarm.event_id,
        "event_kind": alarm.event_kind,
        "node_id": alarm.node_id,
        "alarm_type": alarm.alarm_type.value,
        "severity": alarm.severity.value,
        "occur_time": shift_step_time(step_time, offset),
        "occur_offset_min": offset,
        "chain_id": alarm.chain_id,
        "parent_alarm_id": alarm.parent_alarm_id,
        "is_primary": alarm.is_primary,
        "is_suppressed": alarm.suppressed_by is not None,
        "suppressed_by": alarm.suppressed_by.value if alarm.suppressed_by else None,
        "propagation_level": alarm.propagation_level,
        "service_id": alarm.service_id,
        "edge": f"{alarm.edge[0]}-{alarm.edge[1]}" if alarm.edge else None,
        "location_info": _patch_location_info(alarm, location_generator
                                              or LocationGenerator()),
        "cause": alarm.cause,
        # Derivation evidence for state-driven alarms (None for template alarms)
        "evidence": getattr(alarm, "evidence", None)
    }


def validate_against_template(scenario_catalog: Optional[Dict[str, Any]],
                              roots: List[Dict[str, Any]],
                              events: List[EnhancedAlarmEvent]) -> List[str]:
    """
    Cross-check state-derived alarms against each scenario's template
    (expected primary/derivative alarm lists). Deviations are expected under
    state-driven gating (e.g. mild S02 attenuation raises nothing) — they are
    recorded as warnings in the dossier so dataset consumers can audit the
    derivation. Returns [] when no catalog is provided.
    """
    if not scenario_catalog:
        return []
    warnings = []
    for root in roots:
        sid = root.get("root_cause_id")
        scenario = scenario_catalog.get(sid)
        if scenario is None:
            continue
        expected_primary = {a.value for a in scenario.primary_alarms}
        expected_all = expected_primary | {a.value for a in scenario.derivative_alarms}
        own = [e for e in events if e.event_kind != "clear" and e.scenario_id == sid]
        raised = {e.alarm_type.value for e in own}
        raised_primary = {e.alarm_type.value for e in own if e.is_primary}
        for name in sorted(expected_primary - raised):
            warnings.append(
                f"{sid}: template primary alarm {name} not raised (state-driven gating)"
            )
        for name in sorted(raised_primary - expected_all):
            warnings.append(
                f"{sid}: state-derived primary alarm {name} outside template list"
            )
    return warnings


def _classify_impact(affected_services: int, total_services: int) -> str:
    """Classify business impact from the affected-service ratio."""
    if affected_services == 0 or total_services == 0:
        return "none"
    ratio = affected_services / total_services
    if ratio <= 0.25:
        return "low"
    if ratio <= 0.6:
        return "medium"
    return "high"


def _collect_false_root_candidates(alarms: List[EnhancedAlarmEvent],
                                   cap: int) -> List[Dict[str, str]]:
    """
    Collect plausible but incorrect root-cause candidates:
    non-primary CRITICAL/MAJOR raise alarms, deduplicated by (node, alarm type).
    """
    candidates = []
    seen = set()
    for alarm in alarms:
        if alarm.is_primary or alarm.event_kind != "raise":
            continue
        if alarm.severity not in (AlarmSeverity.CRITICAL, AlarmSeverity.MAJOR):
            continue
        key = (alarm.node_id, alarm.alarm_type.value)
        if key in seen:
            continue
        seen.add(key)
        candidates.append({"node_id": alarm.node_id, "alarm_type": alarm.alarm_type.value})
        if len(candidates) >= cap:
            break
    return candidates


def _classify_difficulty(alarms: List[EnhancedAlarmEvent],
                         thresholds, pattern: Dict[str, Any],
                         root_count: int) -> str:
    """
    Classify sample difficulty from alarm count, propagation depth,
    suppression, and long-tail pattern complexity.
    """
    if not alarms:
        return "easy"
    low_t, high_t = thresholds
    alarm_count = len(alarms)
    max_level = max(a.propagation_level for a in alarms)
    has_suppression = any(a.suppressed_by for a in alarms)

    if alarm_count >= high_t or max_level >= 4:
        level = "hard"
    elif alarm_count >= low_t or max_level >= 2 or has_suppression:
        level = "medium"
    else:
        level = "easy"

    # Long-tail patterns promote difficulty
    mode = pattern.get("mode", "normal")
    if mode != "normal":
        if mode == "multi_fault" and root_count >= 3:
            return "hard"
        if mode == "intermittent" and pattern.get("cycles", 1) >= 3:
            return "hard"
        level = {"easy": "medium", "medium": "hard", "hard": "hard"}[level]
    return level
