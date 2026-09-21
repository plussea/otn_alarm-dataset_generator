"""
CSV derivation contract tests.

The 5-column legacy CSV is a projection of the dossier alarm entries
(truth_builder output) — there is no intermediate record layer. These
tests pin that projection: column format, severity mapping, clear-event
filtering, explicit (episode, step) pairing in the summary statistics,
and the absence of the old multi-fault scenario mislabeling (rows derive
1:1 from the entries of their own root).
"""

import csv
import random

from config.config import GeneratorConfig
from core.enhanced_propagator import (
    AlarmSeverity, EnhancedAlarmEvent, EnhancedAlarmType
)
from core.physical_twin import PhysicalTwin
from core.simulation_engine import OTNSimulationEngine
from generator.alarm_exporter import (
    AlarmExporter, CSV_FIELDNAMES, build_csv_rows
)
from generator.intervention_executor import execute_intervention_plan
from generator.intervention_sampler import Intervention, InterventionPlan
from generator.truth_builder import (
    alarm_events_to_entries, build_step_dossier, shift_step_time
)

STEP_TIME = "2026/09/05 10:00"


def make_event(node_id, alarm_type, severity, *, event_kind="raise",
               offset=0, location_info=None, scenario_id="S01",
               event_id=None):
    """Minimal EnhancedAlarmEvent for dossier/CSV derivation tests."""
    event = EnhancedAlarmEvent(
        timestamp=0.0, node_id=node_id, alarm_type=alarm_type,
        severity=severity, cause="test", scenario_id=scenario_id,
        is_primary=True, location_info=location_info,
        event_id=event_id or f"{scenario_id}-{node_id}-{alarm_type.value}",
        chain_id=f"{scenario_id}-chain"
    )
    event.event_kind = event_kind
    event.occur_offset_min = offset
    return event


def make_dossier(events, roots):
    """Small hand-built dossier around the given events/roots."""
    return build_step_dossier(
        events, roots,
        episode_idx=1, step_idx=1, step_seed=1,
        topology_id="Topology_test", step_time=STEP_TIME
    )


def make_root(scenario_id, fault_object, role="primary"):
    return {
        "root_cause_id": scenario_id,
        "scenario_name": f"scenario {scenario_id}",
        "fault_object": fault_object,
        "fault_intensity": 1.0,
        "role": role
    }


def test_csv_rows_match_dossier_entries():
    """Rows derive 1:1 from non-clear dossier entries, with mapped fields."""
    full_location = "0-subrack-12-K1UNQ2-1(IN1/OUT1)-OCh:1-ODU2:1"
    events = [
        make_event("NE3", EnhancedAlarmType.OTS_LOS, AlarmSeverity.CRITICAL,
                   location_info=full_location),
        make_event("NE5", EnhancedAlarmType.OSC_LOS,
                   AlarmSeverity.MAJOR, offset=10, location_info=full_location),
        make_event("NE2", EnhancedAlarmType.TEMP_HEAT, AlarmSeverity.WARNING,
                   location_info=full_location),
        make_event("NE3", EnhancedAlarmType.OTS_LOS, AlarmSeverity.CRITICAL,
                   event_kind="clear", offset=30, location_info=full_location,
                   event_id="S01-NE3-clear"),
    ]
    dossier = make_dossier(events, [make_root("S01", "NE3-NE4")])
    entries = dossier["alarms"]

    rows = build_csv_rows(entries, GeneratorConfig())

    # Clear event filtered out
    assert len(rows) == 3
    # Column set and order match the legacy 5-column format
    for row in rows:
        assert list(row.keys()) == CSV_FIELDNAMES

    non_clear = [e for e in entries if e["event_kind"] != "clear"]
    for row, entry in zip(rows, non_clear):
        assert row["告警级别"] == GeneratorConfig.SEVERITY_MAP[entry["severity"]]
        assert row["告警名称"] == entry["alarm_type"]
        assert row["设备"] == entry["node_id"]
        assert row["定位信息"] == entry["location_info"]
        assert row["最近发生时间"] == entry["occur_time"]

    # Severity mapping is English enum value -> Chinese label
    assert rows[0]["告警级别"] == "紧急"
    assert rows[1]["告警级别"] == "重要"
    assert rows[2]["告警级别"] == "提示"
    # Occur time honors the per-event offset
    assert rows[1]["最近发生时间"] == shift_step_time(STEP_TIME, 10)


def test_location_patch_in_truth_entry():
    """The subrack-location patch lives in the dossier serialization."""
    full_location = "2-subrack-4-K1OB1-3(OUT13/OUT14)-ODU4:1"

    # Full location passes through untouched
    entries = alarm_events_to_entries(
        [make_event("NE1", EnhancedAlarmType.OTS_LOS, AlarmSeverity.CRITICAL,
                    location_info=full_location)], STEP_TIME)
    assert entries[0]["location_info"] == full_location

    # Missing location is generated and always contains a subrack level
    entries = alarm_events_to_entries(
        [make_event("NE1", EnhancedAlarmType.OTS_LOS, AlarmSeverity.CRITICAL,
                    location_info=None)], STEP_TIME)
    assert "subrack" in entries[0]["location_info"]

    # Partial location (no subrack) is regenerated to a full one
    entries = alarm_events_to_entries(
        [make_event("NE1", EnhancedAlarmType.OTS_LOS, AlarmSeverity.CRITICAL,
                    location_info="K1UNQ2-1(IN1/OUT1)-OCh:1")], STEP_TIME)
    assert "subrack" in entries[0]["location_info"]


def test_export_step_csv_file_format(tmp_path):
    """Exported file: UTF-8-SIG, alarm_ep{}_step{}.csv name, 5-column header."""
    config = GeneratorConfig(alarm_dataset_dir=str(tmp_path))
    events = [
        make_event("NE3", EnhancedAlarmType.OTS_LOS, AlarmSeverity.CRITICAL,
                   location_info="0-subrack-1-K1UNQ2-1(IN1/OUT1)-OCh:1"),
        make_event("NE3", EnhancedAlarmType.OTS_LOS, AlarmSeverity.CRITICAL,
                   event_kind="clear", event_id="clear-1"),
    ]
    dossier = make_dossier(events, [make_root("S01", "NE3")])

    exporter = AlarmExporter(config)
    filepath = exporter.export_step_csv(dossier["alarms"], 1, 2)

    assert filepath.endswith("alarm_ep1_step2.csv")
    with open(filepath, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        header = next(reader)
        data_rows = list(reader)
    assert header == CSV_FIELDNAMES
    assert len(data_rows) == 1  # clear filtered
    assert len(data_rows[0]) == 5


def test_summary_statistics_explicit_pairing(tmp_path):
    """Summary pairs (episode, step) explicitly; gaps cannot misalign rows."""
    config = GeneratorConfig(alarm_dataset_dir=str(tmp_path))
    entries_a = alarm_events_to_entries([
        make_event("NE1", EnhancedAlarmType.OTS_LOS, AlarmSeverity.CRITICAL,
                   location_info="0-subrack-1-x"),
        make_event("NE2", EnhancedAlarmType.TEMP_HEAT, AlarmSeverity.MINOR,
                   location_info="0-subrack-1-x"),
    ], STEP_TIME)
    entries_b = alarm_events_to_entries([
        make_event("NE3", EnhancedAlarmType.OSNR_WARNING,
                   AlarmSeverity.WARNING, location_info="0-subrack-1-x"),
    ], STEP_TIME)

    exporter = AlarmExporter(config)
    # Episode 1 step 2 is missing entirely (skipped step); old positional
    # arithmetic would have misaligned or raised IndexError here.
    filepath = exporter.export_summary_statistics([
        (1, 1, entries_a),
        (1, 3, entries_b),
    ])

    with open(filepath, "r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert [(r["Episode"], r["Step"]) for r in rows] == [("1", "1"), ("1", "3")]
    assert rows[0]["Total_Alarms"] == "2"
    assert rows[0]["Critical"] == "1"
    assert rows[0]["Minor"] == "1"
    assert rows[1]["Total_Alarms"] == "1"
    assert rows[1]["Warning"] == "1"


def test_multi_fault_rows_come_from_correct_entries(tmp_path):
    """
    Multi-fault: secondary-root events are exported with their own fields.
    The old AlarmRecord layer stamped every record with roots[0]'s scenario
    id; the derived CSV has no scenario column and each row comes from its
    own dossier entry.
    """
    engine = OTNSimulationEngine(rng=random.Random(42))
    assert engine.initialize_network("RING", 6)
    engine.create_services(5, path_type="long")
    engine.set_physical_twin(PhysicalTwin(engine.current_network, seed=42))
    engine.set_rng(random.Random(42001))

    plan = InterventionPlan(mode="multi_fault", interventions=[
        Intervention(scenario_id="S01", intensity=1.0, role="primary"),
        Intervention(scenario_id="S04", intensity=1.0, role="secondary"),
    ])
    events, roots, pattern, physical_state = execute_intervention_plan(
        engine, plan, calibration=None, rng=random.Random(42001)
    )
    assert events, "plan produced no events"

    # Root records are assembled by truth_builder.build_root_record via the
    # executor: one per intervention, each with its own scenario id
    assert [r["root_cause_id"] for r in roots] == ["S01", "S04"]
    assert roots[1]["role"] == "secondary"

    dossier = build_step_dossier(
        events, roots, pattern=pattern,
        episode_idx=1, step_idx=1, step_seed=42001,
        topology_id="Topology_test", step_time=STEP_TIME,
        physical_state=physical_state
    )
    assert dossier["root_cause_id"] == "S01"
    assert dossier["root_causes"][1]["root_cause_id"] == "S04"

    config = GeneratorConfig(alarm_dataset_dir=str(tmp_path))
    filepath = AlarmExporter(config).export_step_csv(dossier["alarms"], 1, 1)
    with open(filepath, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == CSV_FIELDNAMES  # no scenario_id column
        rows = list(reader)

    non_clear = [e for e in dossier["alarms"] if e["event_kind"] != "clear"]
    assert len(rows) == len(non_clear)
    # Every row matches its own entry exactly — secondary-root events are
    # not relabeled with the primary root's data
    entry_keys = {(e["alarm_type"], e["node_id"], e["location_info"],
                   e["occur_time"]) for e in non_clear}
    for row in rows:
        key = (row["告警名称"], row["设备"], row["定位信息"], row["最近发生时间"])
        assert key in entry_keys
