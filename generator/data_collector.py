"""
Data Collector - Collects and transforms alarm events from simulation into structured records.
Converts EnhancedAlarmEvent to AlarmRecord with required fields for export.
"""

from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional
import random
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.enhanced_propagator import EnhancedAlarmEvent
from config.config import GeneratorConfig
from generator.location_generator import LocationGenerator
from generator.truth_builder import shift_step_time


@dataclass
class AlarmRecord:
    """
    Structured alarm record for export to CSV.
    Contains all fields required for model training.
    """
    alarm_level: str
    alarm_name: str
    device: str
    location_info: str
    occur_time: str
    topology_id: str
    scenario_id: Optional[str] = field(default=None)
    is_primary: Optional[bool] = field(default=None)
    # Ground-truth propagation fields (kept in memory; not written to the 5-column CSV)
    chain_id: Optional[str] = field(default=None)
    parent_alarm_id: Optional[str] = field(default=None)
    is_suppressed: Optional[bool] = field(default=None)
    propagation_level: Optional[int] = field(default=None)
    service_id: Optional[str] = field(default=None)
    event_kind: str = field(default="raise")


class DataCollector:
    """
    Collects alarm events from simulation and transforms them into structured records.
    """

    def __init__(self, config: GeneratorConfig = None, location_generator: LocationGenerator = None):
        """
        Initialize the data collector.

        Args:
            config: Configuration instance
            location_generator: Location information generator
        """
        self.config = config or GeneratorConfig()
        self.location_generator = location_generator or LocationGenerator()

    def collect_from_events(self, alarm_events: List[EnhancedAlarmEvent],
                            topology_id: str, step_time: str,
                            scenario_id: str = None) -> List[AlarmRecord]:
        """
        Collect and transform alarm events into structured records.

        Args:
            alarm_events: List of EnhancedAlarmEvent from simulation
            topology_id: Current topology identifier
            step_time: Formatted step time string (YYYY/MM/DD HH:MM)
            scenario_id: Scenario ID (for tracking purposes)

        Returns:
            List of AlarmRecord objects
        """
        records = []

        for event in alarm_events:
            record = self._transform_event(event, topology_id, step_time, scenario_id)
            records.append(record)

        return records

    def _transform_event(self, event: EnhancedAlarmEvent, topology_id: str,
                        step_time: str, scenario_id: str = None) -> AlarmRecord:
        """
        Transform a single EnhancedAlarmEvent to AlarmRecord.

        Args:
            event: Alarm event from simulation
            topology_id: Topology identifier
            step_time: Formatted step time
            scenario_id: Scenario ID

        Returns:
            AlarmRecord with all fields populated
        """
        # Convert alarm severity to Chinese
        alarm_level = self.config.SEVERITY_MAP.get(
            event.severity.value,
            "提示"
        )

        # Use event.location_info if enriched; otherwise fallback to LocationGenerator
        if event.location_info:
            location_info = event.location_info
            if "subrack" not in location_info:
                location_info = self.location_generator.generate_location(
                    event.node_id,
                    event.alarm_type.value
                )
                if "subrack" not in location_info:
                    location_info = f"0-subrack-1-{location_info}"
        else:
            location_info = self.location_generator.generate_location(
                event.node_id,
                event.alarm_type.value
            )
            if "subrack" not in location_info:
                location_info = f"0-subrack-1-{location_info}"

        occur_offset = getattr(event, "occur_offset_min", 0) or 0

        return AlarmRecord(
            alarm_level=alarm_level,
            alarm_name=event.alarm_type.value,
            device=event.node_id,
            location_info=location_info,
            occur_time=shift_step_time(step_time, occur_offset) if occur_offset else step_time,
            topology_id=topology_id,
            scenario_id=scenario_id or event.scenario_id,
            is_primary=event.is_primary,
            chain_id=event.chain_id,
            parent_alarm_id=event.parent_alarm_id,
            is_suppressed=event.suppressed_by is not None,
            propagation_level=event.propagation_level,
            service_id=event.service_id,
            event_kind=event.event_kind
        )

    def summarize_collection(self, records: List[AlarmRecord]) -> Dict[str, Any]:
        """
        Summarize the collected records.

        Args:
            records: List of AlarmRecord

        Returns:
            Summary statistics dictionary
        """
        # Calculate counts by severity
        severity_counts = {
            level: 0 for level in self.config.SEVERITY_MAP.values()
        }
        severity_counts["其他"] = 0

        # Device and topology statistics
        device_set = set()
        topology_set = set()

        for record in records:
            # Severity count
            if record.alarm_level in severity_counts:
                severity_counts[record.alarm_level] += 1
            else:
                severity_counts["其他"] += 1

            # Device and topology tracking
            device_set.add(record.device)
            topology_set.add(record.topology_id)

        return {
            "total_records": len(records),
            "by_severity": severity_counts,
            "unique_devices": len(device_set),
            "unique_topologies": len(topology_set)
        }


if __name__ == "__main__":
    # Test with sample event (would normally come from simulation)
    print("Testing DataCollector")
    print("=" * 50)

    from core.enhanced_propagator import AlarmSeverity, EnhancedAlarmType

    collector = DataCollector()

    # Create test events (mock data)
    class MockEvent:
        def __init__(self, node_id, alarm_type, severity):
            self.node_id = node_id
            self.alarm_type = alarm_type
            self.severity = severity
            self.is_primary = random.choice([True, False])

    test_events = [
        MockEvent(f"NE{random.randint(1,10)}", random.choice(list(EnhancedAlarmType)),
                  random.choice(list(AlarmSeverity)))
        for _ in range(10)
    ]

    # Collect records
    records = collector.collect_from_events(
        test_events,
        topology_id="Topology_mesh10_1",
        step_time="2025/03/05 10:15"
    )

    print(f"Generated {len(records)} records")
    print("\nFirst 3 records:")
    for i, record in enumerate(records[:3]):
        print(f"\n  Record {i+1}:")
        print(f"    Alarm Level: {record.alarm_level}")
        print(f"    Alarm Name: {record.alarm_name}")
        print(f"    Device: {record.device}")
        print(f"    Location: {record.location_info}")
        print(f"    Occur Time: {record.occur_time}")
        print(f"    Topology: {record.topology_id}")

    summary = collector.summarize_collection(records)
    print("\nCollection Summary:")
    print(summary)
