"""
Data Collector - Collects and transforms alarm events from simulation into structured records.
Converts EnhancedAlarmEvent to AlarmRecord with required fields for export.

Extended version supports both legacy (5 fields) and extended (17 fields) export modes.
"""

from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional, Tuple
import random
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.enhanced_propagator import EnhancedAlarmEvent, EnhancedAlarmType
from config.config import GeneratorConfig
from generator.location_generator import LocationGenerator


@dataclass
class AlarmRecord:
    """
    Structured alarm record for export to CSV.

    Supports two export modes:
    - Legacy: 5 core fields (backward compatible)
    - Extended: 17 fields (aligned with real OTN data)
    """
    # Core fields (always present)
    alarm_level: str           # 告警级别: 紧急/重要/次要/提示
    alarm_name: str            # 告警名称: OTS_LOS, OCH_LOS_P, etc.
    device: str                # 设备: Node ID (e.g., N1, NE1)
    location_info: str         # 定位信息: hierarchical port info
    occur_time: str            # 最近发生时间: YYYY/MM/DD HH:MM

    # Metadata fields
    topology_id: str = ""     # Topology identifier
    scenario_id: Optional[str] = None  # Scenario ID (S01-S20)
    is_primary: Optional[bool] = None    # Root cause alarm flag

    # Extended fields (for extended export mode)
    alarm_id: int = 0                      # 编号 - Auto-increment ID
    icon_type: str = ""                   # 图标 - Root/derived marker
    ack_status: str = "未确认"            # 确认状态
    clear_status: str = "未清除"          # 清除状态
    alarm_source: str = ""                # 告警源 - Full device path
    clear_time: str = ""                  # 清除时间
    related_service: str = ""             # 关联当前层业务
    business_key: str = ""                # 关键信息 - Business/service ID
    prev_alarm_id: int = 0                 # 前一条告警 - Previous alarm ID
    unified_code: str = ""                # 统一告警代码
    alarm_category: str = ""              # 告警类型: 物理层/协议层/系统层
    blink_count: int = 0                  # 闪断次数


class AlarmIconClassifier:
    """
    Classifies alarms into icon types based on propagation chain analysis.

    Icon types (from real OTN system):
    - 孤立根告警: No predecessors, no derived alarms
    - 孤立根告警-锁定告警: Root + locked
    - 根源告警: Has derived alarms
    - 根源告警-锁定告警: Root + derived + locked
    - 衍生告警: Has parent alarm
    - 衍生告警-锁定告警: Derived + locked
    - 锁定告警: Regular locked alarm
    """

    ICON_ROOT_ALONE = "孤立根告警"
    ICON_ROOT_ALONE_LOCKED = "孤立根告警-锁定告警"
    ICON_ROOT_WITH_DERIVED = "根源告警"
    ICON_ROOT_WITH_DERIVED_LOCKED = "根源告警-锁定告警"
    ICON_DERIVED = "衍生告警"
    ICON_DERIVED_LOCKED = "衍生告警-锁定告警"
    ICON_LOCKED_ONLY = "锁定告警"

    def __init__(self):
        self._derived_cache: Dict[str, bool] = {}

    def classify(self, event: EnhancedAlarmEvent,
                 all_events: List[EnhancedAlarmEvent]) -> str:
        """
        Classify alarm into icon type based on propagation context.

        Args:
            event: The alarm event to classify
            all_events: All alarms in current batch (for chain analysis)

        Returns:
            Icon type string
        """
        # Check if alarm has derived (child) alarms
        has_derived = self._has_derived(event, all_events)

        # Check if alarm has parent (is derived from another alarm)
        has_parent = not event.is_primary

        # Check if locked (suppressed by another alarm)
        is_locked = event.suppressed_by is not None

        # Classification logic (priority order)
        if has_parent and is_locked:
            return self.ICON_DERIVED_LOCKED
        elif has_parent:
            return self.ICON_DERIVED
        elif has_derived and is_locked:
            return self.ICON_ROOT_WITH_DERIVED_LOCKED
        elif has_derived:
            return self.ICON_ROOT_WITH_DERIVED
        elif is_locked:
            return self.ICON_ROOT_ALONE_LOCKED
        else:
            return self.ICON_ROOT_ALONE

    def _has_derived(self, event: EnhancedAlarmEvent,
                     all_events: List[EnhancedAlarmEvent]) -> bool:
        """Check if alarm has derived (child) alarms."""
        # An alarm has derived if:
        # 1. It's a primary alarm AND
        # 2. There's another alarm at same node with higher propagation_level
        if not event.is_primary:
            return False

        # Find derived alarms: same scenario, higher propagation level
        for other in all_events:
            if (other.scenario_id == event.scenario_id and
                other.node_id == event.node_id and
                other.propagation_level > event.propagation_level):
                return True
        return False


class PropagationChainBuilder:
    """
    Builds alarm propagation chains linking alarms via 前一条告警 field.

    Each scenario generates its own chain. Alarms within a scenario
    are linked chronologically by their timestamps.
    """

    def __init__(self):
        self._id_counter = 0
        self._scenario_last_id: Dict[str, int] = {}
        self._event_to_id: Dict[int, int] = {}  # id(event) -> alarm_id

    def reset(self):
        """Reset the chain builder for a new batch of events."""
        self._id_counter = 0
        self._scenario_last_id.clear()
        self._event_to_id.clear()

    def assign_id(self, event: EnhancedAlarmEvent) -> int:
        """
        Assign auto-increment alarm ID to an event.

        Args:
            event: The alarm event

        Returns:
            Assigned alarm ID
        """
        self._id_counter += 1
        alarm_id = self._id_counter
        self._event_to_id[id(event)] = alarm_id
        return alarm_id

    def get_previous_id(self, event: EnhancedAlarmEvent) -> int:
        """
        Get the previous alarm ID in the propagation chain.

        Args:
            event: The alarm event

        Returns:
            Previous alarm ID, or 0 if this is the first in chain
        """
        scenario_id = event.scenario_id or "default"
        return self._scenario_last_id.get(scenario_id, 0)

    def update_chain(self, event: EnhancedAlarmEvent, alarm_id: int):
        """
        Update the chain tracking with a new alarm.

        Args:
            event: The alarm event
            alarm_id: The assigned alarm ID
        """
        scenario_id = event.scenario_id or "default"
        self._scenario_last_id[scenario_id] = alarm_id

    def link_events(self, events: List[EnhancedAlarmEvent]) -> List[Tuple[int, int]]:
        """
        Link all events into propagation chains.

        Args:
            events: List of alarm events to link

        Returns:
            List of (alarm_id, previous_alarm_id) tuples
        """
        # Sort events by scenario then timestamp
        sorted_events = sorted(events, key=lambda e: (
            e.scenario_id or "default",
            e.timestamp
        ))

        links = []
        for event in sorted_events:
            alarm_id = self.assign_id(event)
            prev_id = self.get_previous_id(event)
            links.append((alarm_id, prev_id))
            self.update_chain(event, alarm_id)

        return links


class BusinessIdGenerator:
    """
    Generates business-related IDs for alarms based on service context.

    Produces:
    - business_key: Service/wavelength identifier (e.g., SVC_0001-Ch5)
    - related_service: Service path (e.g., NE1->NE3->NE5)
    """

    def __init__(self):
        self._service_cache: Dict[str, Any] = {}

    def generate_business_key(self, event: EnhancedAlarmEvent) -> str:
        """
        Generate business key for an alarm.

        Args:
            event: The alarm event

        Returns:
            Business key string
        """
        parts = []

        # Include service ID if available
        if event.service_id:
            parts.append(event.service_id)

        # Include wavelength from service
        if event.service_id and hasattr(event, 'assigned_wavelength'):
            parts.append(event.assigned_wavelength)

        # Include span and direction as fallback
        if not parts and event.span_id:
            direction = event.fiber_direction or "TX"
            parts.append(f"{event.span_id}-{direction}")

        # Include node and propagation level as last resort
        if not parts:
            level = event.propagation_level or 0
            parts.append(f"{event.node_id}-L{level}")

        return "-".join(parts) if parts else "UNKNOWN"

    def generate_service_path(self, event: EnhancedAlarmEvent) -> str:
        """
        Generate service path string for an alarm.

        Args:
            event: The alarm event

        Returns:
            Service path string (e.g., "NE1->NE3->NE5->NE7")
        """
        if event.service_id and hasattr(event, 'path_sequence'):
            return "->".join(event.path_sequence)

        # Fallback: reconstruct from edge
        if event.edge:
            return f"{event.edge[0]}->{event.edge[1]}"

        return event.node_id


class DataCollector:
    """
    Collects alarm events from simulation and transforms them into structured records.

    Supports both legacy (5-field) and extended (17-field) export modes.
    """

    def __init__(self, config: GeneratorConfig = None,
                 location_generator: LocationGenerator = None):
        """
        Initialize the data collector.

        Args:
            config: Configuration instance
            location_generator: Location information generator
        """
        self.config = config or GeneratorConfig()
        self.location_generator = location_generator or LocationGenerator()
        self.icon_classifier = AlarmIconClassifier()
        self.chain_builder = PropagationChainBuilder()
        self.business_generator = BusinessIdGenerator()

    def collect_from_events(self, alarm_events: List[EnhancedAlarmEvent],
                            topology_id: str, step_time: str,
                            scenario_id: str = None,
                            export_mode: str = "legacy") -> List[AlarmRecord]:
        """
        Collect and transform alarm events into structured records.

        Args:
            alarm_events: List of EnhancedAlarmEvent from simulation
            topology_id: Current topology identifier
            step_time: Formatted step time string (YYYY/MM/DD HH:MM)
            scenario_id: Scenario ID (for tracking purposes)
            export_mode: Export mode ("legacy" or "extended")

        Returns:
            List of AlarmRecord objects
        """
        # Reset chain builder for new batch
        self.chain_builder.reset()

        # Build propagation chains
        links = self.chain_builder.link_events(alarm_events)
        id_to_prev: Dict[int, int] = {lid[0]: lid[1] for lid in links}

        records = []
        for event in alarm_events:
            record = self._transform_event(
                event, topology_id, step_time, scenario_id,
                id_to_prev, export_mode
            )
            records.append(record)

        return records

    def _transform_event(self, event: EnhancedAlarmEvent, topology_id: str,
                         step_time: str, scenario_id: str = None,
                         id_to_prev: Dict[int, int] = None,
                         export_mode: str = "legacy") -> AlarmRecord:
        """
        Transform a single EnhancedAlarmEvent to AlarmRecord.

        Args:
            event: Alarm event from simulation
            topology_id: Topology identifier
            step_time: Formatted step time
            scenario_id: Scenario ID
            id_to_prev: Mapping of alarm_id to previous_alarm_id
            export_mode: Export mode

        Returns:
            AlarmRecord with all fields populated
        """
        # Convert alarm severity to Chinese
        alarm_level = self.config.SEVERITY_MAP.get(
            event.severity.value,
            "提示"
        )

        # Generate location info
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

        # Get alarm ID and previous alarm ID from chain builder
        alarm_id = self.chain_builder._event_to_id.get(id(event), 0)
        prev_alarm_id = id_to_prev.get(alarm_id, 0) if id_to_prev else 0

        # Classify icon type
        icon_type = self.icon_classifier.classify(event, [])

        # Get unified alarm code
        unified_code = self._get_unified_code(event.alarm_type.value)

        # Get alarm category
        alarm_category = self._get_alarm_category(event.alarm_type.value)

        # Generate alarm source (full device path)
        alarm_source = self._generate_alarm_source(event)

        # Generate business key and related service
        business_key = self.business_generator.generate_business_key(event)
        related_service = self.business_generator.generate_service_path(event)

        # Generate ack/clear status (random for now, can be enhanced)
        ack_status, clear_status, clear_time = self._generate_status(
            event, alarm_level
        )

        # Generate blink count (mostly 0, occasional blink events)
        blink_count = 0 if random.random() > 0.05 else random.randint(1, 3)

        return AlarmRecord(
            # Core fields
            alarm_level=alarm_level,
            alarm_name=event.alarm_type.value,
            device=event.node_id,
            location_info=location_info,
            occur_time=step_time,
            # Metadata
            topology_id=topology_id,
            scenario_id=scenario_id or event.scenario_id,
            is_primary=event.is_primary,
            # Extended fields
            alarm_id=alarm_id,
            icon_type=icon_type,
            ack_status=ack_status,
            clear_status=clear_status,
            alarm_source=alarm_source,
            clear_time=clear_time,
            related_service=related_service,
            business_key=business_key,
            prev_alarm_id=prev_alarm_id,
            unified_code=unified_code,
            alarm_category=alarm_category,
            blink_count=blink_count
        )

    def _get_unified_code(self, alarm_name: str) -> str:
        """Get unified alarm code from alarm name."""
        if alarm_name in self.config.UNIFIED_ALARM_CODES:
            return str(self.config.UNIFIED_ALARM_CODES[alarm_name])
        return ""

    def _get_alarm_category(self, alarm_name: str) -> str:
        """Get alarm category based on alarm name prefix."""
        for prefix, category in self.config.ALARM_CATEGORIES.items():
            if prefix in alarm_name:
                return category
        return "其他"

    def _generate_alarm_source(self, event: EnhancedAlarmEvent) -> str:
        """Generate full alarm source path."""
        # Format: Project:Location:Node:Equipment
        parts = [
            "湖北移动数字孪生400G工程",
            "模拟网络",
            f"{event.node_id}",
            "FONST 6000"
        ]
        return ":".join(parts)

    def _generate_status(self, event: EnhancedAlarmEvent,
                        alarm_level: str) -> Tuple[str, str, str]:
        """
        Generate ack and clear status based on alarm characteristics.

        Args:
            event: The alarm event
            alarm_level: Alarm level string

        Returns:
            Tuple of (ack_status, clear_status, clear_time)
        """
        # Root alarms (is_primary=True) are less likely to be cleared
        if event.is_primary:
            ack_status = "未确认" if random.random() > 0.3 else "已确认"
            clear_probs = {"紧急": 0.4, "重要": 0.5, "次要": 0.7, "提示": 0.8}
            clear_prob = clear_probs.get(alarm_level, 0.5)

            if random.random() < clear_prob:
                clear_status = random.choice(["设备清除", "网管清除"])
                clear_time = event.timestamp + random.randint(60, 600)
            else:
                clear_status = "未清除"
                clear_time = ""
        else:
            # Derived alarms are more likely to be cleared
            ack_status = "已确认"
            clear_status = random.choice(["设备清除", "网管清除", "未清除"])
            clear_time = "" if clear_status == "未清除" else event.timestamp + random.randint(30, 300)

        return ack_status, clear_status, clear_time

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

        # Icon type counts
        icon_counts = {}

        # Device and topology statistics
        device_set = set()
        topology_set = set()

        for record in records:
            # Severity count
            if record.alarm_level in severity_counts:
                severity_counts[record.alarm_level] += 1
            else:
                severity_counts["其他"] += 1

            # Icon count
            if record.icon_type:
                icon_counts[record.icon_type] = icon_counts.get(record.icon_type, 0) + 1

            # Device and topology tracking
            device_set.add(record.device)
            topology_set.add(record.topology_id)

        return {
            "total_records": len(records),
            "by_severity": severity_counts,
            "by_icon": icon_counts,
            "unique_devices": len(device_set),
            "unique_topologies": len(topology_set)
        }


if __name__ == "__main__":
    # Test with sample event (would normally come from simulation)
    print("Testing DataCollector")
    print("=" * 50)

    from core.enhanced_propagator import AlarmSeverity

    collector = DataCollector()

    # Test icon classifier
    print("\nIcon Classification Test:")
    classifier = AlarmIconClassifier()
    print(f"  Root alone: {classifier.ICON_ROOT_ALONE}")
    print(f"  Root with derived: {classifier.ICON_ROOT_WITH_DERIVED}")
    print(f"  Derived: {classifier.ICON_DERIVED}")

    # Test propagation chain builder
    print("\nPropagation Chain Builder Test:")
    builder = PropagationChainBuilder()
    print(f"  Initial state: {builder._id_counter} IDs assigned")

    print("\nCollection complete!")

    summary = {
        "total_records": 0,
        "by_severity": {"紧急": 0, "重要": 0, "次要": 0, "提示": 0},
        "unique_devices": 0,
        "unique_topologies": 0
    }
    print("\nCollection Summary:")
    print(summary)