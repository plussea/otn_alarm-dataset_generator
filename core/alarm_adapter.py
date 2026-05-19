"""
Adapter to convert EnhancedAlarmEvent (new engine) to legacy Alarm dataclass.
This is a transitional layer while the UI still consumes the legacy format.
"""

from datetime import datetime
from typing import List

from .enhanced_propagator import EnhancedAlarmEvent, AlarmSeverity


class LegacyAlarmAdapter:
    """Adapt EnhancedAlarmEvent to legacy Alarm dataclass for UI compatibility."""

    _SEVERITY_MAP = {
        AlarmSeverity.CRITICAL: "紧急",
        AlarmSeverity.MAJOR: "重要",
        AlarmSeverity.MINOR: "次要",
        AlarmSeverity.WARNING: "提示",
    }

    @classmethod
    def to_alarm(cls, event: EnhancedAlarmEvent, alarm_id: int):
        """Convert a single EnhancedAlarmEvent to legacy Alarm."""
        from otn_advanced_sim import Alarm, AlarmType, Direction

        level = cls._SEVERITY_MAP.get(event.severity, "次要")
        latest_time = datetime.fromtimestamp(event.timestamp).strftime(
            "%Y/%m/%d %H:%M"
        )

        alarm_type = AlarmType.ROOT_CAUSE if event.is_primary else AlarmType.DERIVED
        direction = Direction.BOTH
        if event.fiber_direction == "TX":
            direction = Direction.TRANSMIT
        elif event.fiber_direction == "RX":
            direction = Direction.RECEIVE

        return Alarm(
            level=level,
            alarm_id=alarm_id,
            name=event.alarm_type.value,
            source=event.node_id,
            location=event.location_info or "",
            latest_time=latest_time,
            service_id=event.service_id or "",
            port_id="",
            node_id=event.node_id,
            alarm_type=alarm_type,
            direction=direction,
            logic_explanation=event.cause,
            suppressed=event.suppressed_by is not None,
            timestamp=datetime.fromtimestamp(event.timestamp),
        )

    @classmethod
    def to_alarms(
        cls, events: List[EnhancedAlarmEvent], start_id: int = 63600
    ) -> List:
        """Convert a list of EnhancedAlarmEvents to legacy Alarm list."""
        alarms = []
        for i, event in enumerate(events):
            alarms.append(cls.to_alarm(event, start_id + i))
        return alarms
