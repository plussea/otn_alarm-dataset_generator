"""
Alarm Data Exporter - Exports alarm records to CSV files.
Handles data formatting, file naming, and encoding.

Supports two export modes:
- Legacy: 5 fields (backward compatible)
- Extended: 17 fields (aligned with real OTN data)
"""

import csv
import os
from typing import List, Dict, Any

import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from generator.data_collector import AlarmRecord
from config.config import GeneratorConfig


class AlarmExporter:
    """
    Exports alarm records to CSV format with UTF-8 encoding.

    Supports multiple export modes:
    - legacy: 5 core fields (告警级别, 告警名称, 设备, 定位信息, 最近发生时间)
    - extended: 17 fields (full schema aligned with real OTN data)
    """

    # Export mode constants
    MODE_LEGACY = "legacy"
    MODE_EXTENDED = "extended"

    # Legacy field names (5 columns)
    LEGACY_FIELDNAMES = [
        "告警级别",
        "告警名称",
        "设备",
        "定位信息",
        "最近发生时间"
    ]

    # Extended field names (17 columns)
    EXTENDED_FIELDNAMES = [
        "编号",           # 1
        "图标",           # 2
        "告警级别",       # 3
        "确认状态",       # 4
        "清除状态",       # 5
        "告警名称",       # 6
        "告警源",         # 7
        "设备",           # 8
        "发生时间",       # 9
        "清除时间",       # 10
        "定位信息",       # 11
        "关联当前层业务", # 12
        "关键信息",       # 13
        "前一条告警",     # 14
        "统一告警代码",   # 15
        "告警类型",       # 16
        "闪断次数"        # 17
    ]

    def __init__(self, config: GeneratorConfig = None):
        """
        Initialize the alarm exporter.

        Args:
            config: Configuration instance
        """
        self.config = config or GeneratorConfig()

    def export_to_csv(self, records: List[AlarmRecord],
                     episode_idx: int, step_idx: int,
                     mode: str = None) -> str:
        """
        Export alarm records to CSV file.

        Args:
            records: List of AlarmRecord
            episode_idx: Episode index (starting from 1)
            step_idx: Step index within the episode (starting from 1)
            mode: Export mode ("legacy" or "extended"), defaults to legacy

        Returns:
            Path to the exported CSV file
        """
        if mode is None:
            mode = self.MODE_LEGACY

        # Create filename with mode suffix
        if mode == self.MODE_EXTENDED:
            filename = f"alarm_ep{episode_idx}_step{step_idx}_extended.csv"
        else:
            filename = f"alarm_ep{episode_idx}_step{step_idx}.csv"

        filepath = os.path.join(self.config.alarm_dataset_dir, filename)

        # Select field names based on mode
        if mode == self.MODE_EXTENDED:
            fieldnames = self.EXTENDED_FIELDNAMES
        else:
            fieldnames = self.LEGACY_FIELDNAMES

        # Write to CSV
        with open(filepath, "w", newline="", encoding="utf-8-sig") as csvfile:
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
            writer.writeheader()

            for record in records:
                if mode == self.MODE_EXTENDED:
                    row = self._format_extended_row(record)
                else:
                    row = self._format_legacy_row(record)
                writer.writerow(row)

        print(f"Exported alarm data to: {filepath} ({len(records)} records)")
        return filepath

    def _format_legacy_row(self, record: AlarmRecord) -> Dict[str, str]:
        """Format record for legacy (5-field) export."""
        return {
            "告警级别": record.alarm_level,
            "告警名称": record.alarm_name,
            "设备": record.device,
            "定位信息": record.location_info,
            "最近发生时间": record.occur_time
        }

    def _format_extended_row(self, record: AlarmRecord) -> Dict[str, str]:
        """Format record for extended (17-field) export."""
        return {
            "编号": record.alarm_id,
            "图标": record.icon_type,
            "告警级别": record.alarm_level,
            "确认状态": record.ack_status,
            "清除状态": record.clear_status,
            "告警名称": record.alarm_name,
            "告警源": record.alarm_source,
            "设备": record.device,
            "发生时间": record.occur_time,
            "清除时间": record.clear_time,
            "定位信息": record.location_info,
            "关联当前层业务": record.related_service,
            "关键信息": record.business_key,
            "前一条告警": record.prev_alarm_id if record.prev_alarm_id > 0 else "",
            "统一告警代码": record.unified_code,
            "告警类型": record.alarm_category,
            "闪断次数": record.blink_count
        }

    def export_summary_statistics(self, all_records: List[List[AlarmRecord]],
                                  episode_count: int, steps_per_episode: int) -> str:
        """
        Export summary statistics to CSV.

        Args:
            all_records: List of records per step
            episode_count: Total number of episodes
            steps_per_episode: Steps per episode

        Returns:
            Path to the summary CSV file
        """
        filename = "summary_statistics.csv"
        filepath = os.path.join(self.config.alarm_dataset_dir, filename)

        # Collect per-step statistics
        step_stats = []

        for episode_idx in range(episode_count):
            for step_idx in range(steps_per_episode):
                step_records = all_records[episode_idx * steps_per_episode + step_idx]
                stats = self._calculate_step_statistics(step_records, episode_idx + 1, step_idx + 1)
                step_stats.append(stats)

        # Write summary
        fieldnames = [
            "Episode",
            "Step",
            "Total_Alarms",
            "Critical",
            "Major",
            "Minor",
            "Warning"
        ]

        with open(filepath, "w", newline="", encoding="utf-8-sig") as csvfile:
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
            writer.writeheader()

            for stats in step_stats:
                writer.writerow(stats)

        print(f"Exported statistics to: {filepath}")
        return filepath

    def _calculate_step_statistics(self, records: List[AlarmRecord],
                                  episode_idx: int, step_idx: int) -> Dict[str, Any]:
        """
        Calculate statistics for a single step.

        Args:
            records: Records from a single step
            episode_idx: Episode index
            step_idx: Step index

        Returns:
            Statistics dictionary
        """
        severity_map = {
            "紧急": "Critical",
            "重要": "Major",
            "次要": "Minor",
            "提示": "Warning"
        }

        # Count by severity
        counts = {
            "Critical": 0,
            "Major": 0,
            "Minor": 0,
            "Warning": 0
        }

        for record in records:
            if record.alarm_level in severity_map:
                eng_severity = severity_map[record.alarm_level]
                counts[eng_severity] += 1

        return {
            "Episode": episode_idx,
            "Step": step_idx,
            "Total_Alarms": len(records),
            "Critical": counts["Critical"],
            "Major": counts["Major"],
            "Minor": counts["Minor"],
            "Warning": counts["Warning"]
        }

    def export_extended_statistics(self, all_records: List[List[AlarmRecord]],
                                   episode_count: int, steps_per_episode: int) -> str:
        """
        Export extended statistics including icon and category distributions.

        Args:
            all_records: List of records per step
            episode_count: Total number of episodes
            steps_per_episode: Steps per episode

        Returns:
            Path to the extended statistics CSV file
        """
        filename = "extended_statistics.csv"
        filepath = os.path.join(self.config.alarm_dataset_dir, filename)

        # Collect statistics
        step_stats = []
        level_distribution = {"紧急": 0, "重要": 0, "次要": 0, "提示": 0}
        icon_distribution = {}

        total_records = 0
        for episode_idx in range(episode_count):
            for step_idx in range(steps_per_episode):
                step_records = all_records[episode_idx * steps_per_episode + step_idx]

                # Count by severity
                counts = {"紧急": 0, "重要": 0, "次要": 0, "提示": 0}
                icons = {}

                for record in step_records:
                    if record.alarm_level in counts:
                        counts[record.alarm_level] += 1
                        level_distribution[record.alarm_level] += 1
                    if record.icon_type:
                        icons[record.icon_type] = icons.get(record.icon_type, 0) + 1
                        icon_distribution[record.icon_type] = icon_distribution.get(record.icon_type, 0) + 1

                    total_records += 1

                step_stats.append({
                    "Episode": episode_idx + 1,
                    "Step": step_idx + 1,
                    "Total": len(step_records),
                    "紧急": counts["紧急"],
                    "重要": counts["重要"],
                    "次要": counts["次要"],
                    "提示": counts["提示"]
                })

        # Write statistics
        fieldnames = ["Episode", "Step", "Total", "紧急", "重要", "次要", "提示"]

        with open(filepath, "w", newline="", encoding="utf-8-sig") as csvfile:
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
            writer.writeheader()

            for stats in step_stats:
                writer.writerow(stats)

        # Print distribution summary
        print(f"\n{'='*50}")
        print("Extended Statistics Summary:")
        print(f"Total Records: {total_records}")
        print("\nLevel Distribution:")
        for level, count in level_distribution.items():
            pct = (count / total_records * 100) if total_records > 0 else 0
            print(f"  {level}: {count} ({pct:.1f}%)")
            if level in self.config.SEVERITY_TARGET_RATIOS:
                target = self.config.SEVERITY_TARGET_RATIOS[level] * 100
                print(f"    Target: {target:.1f}%")

        print("\nIcon Distribution:")
        for icon, count in sorted(icon_distribution.items(), key=lambda x: -x[1]):
            pct = (count / total_records * 100) if total_records > 0 else 0
            print(f"  {icon}: {count} ({pct:.1f}%)")

        print(f"\nExtended statistics exported to: {filepath}")
        return filepath

    def export_full_dataset(self, all_records: List[List[AlarmRecord]],
                           filename: str = "full_dataset.csv",
                           mode: str = MODE_LEGACY) -> str:
        """
        Export all records from all steps into a single CSV file.

        Args:
            all_records: List of records per step
            filename: Output filename
            mode: Export mode ("legacy" or "extended")

        Returns:
            Path to the full dataset CSV file
        """
        if mode == self.MODE_EXTENDED:
            base, ext = os.path.splitext(filename)
            filename = f"{base}_extended{ext}"

        filepath = os.path.join(self.config.alarm_dataset_dir, filename)

        # Select field names based on mode
        if mode == self.MODE_EXTENDED:
            fieldnames = ["编号", "图标", "告警级别", "确认状态", "清除状态",
                        "告警名称", "告警源", "设备", "发生时间", "清除时间",
                        "定位信息", "关联当前层业务", "关键信息",
                        "前一条告警", "统一告警代码", "告警类型", "闪断次数",
                        "Episode", "Step"]
        else:
            fieldnames = ["Episode", "Step",
                        "告警级别", "告警名称", "设备", "定位信息", "最近发生时间"]

        with open(filepath, "w", newline="", encoding="utf-8-sig") as csvfile:
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
            writer.writeheader()

            for episode_idx, episode_records in enumerate(all_records):
                for step_idx, step_records in enumerate(episode_records):
                    for record in step_records:
                        if mode == self.MODE_EXTENDED:
                            row = self._format_extended_row(record)
                            row["Episode"] = episode_idx + 1
                            row["Step"] = step_idx + 1
                        else:
                            row = self._format_legacy_row(record)
                            row["Episode"] = episode_idx + 1
                            row["Step"] = step_idx + 1
                        writer.writerow(row)

        total_records = sum(len(step) for episode in all_records for step in episode)
        print(f"Exported full dataset to: {filepath} ({total_records} records)")
        return filepath

    def export_extended_dataset(self, all_records: List[List[AlarmRecord]],
                               filename: str = "sim_alarm_datasets_extended.csv") -> str:
        """
        Export all records in extended mode to a single file.

        This is a convenience method specifically for generating the extended dataset.

        Args:
            all_records: List of records per step
            filename: Output filename

        Returns:
            Path to the dataset CSV file
        """
        return self.export_full_dataset(all_records, filename, self.MODE_EXTENDED)


if __name__ == "__main__":
    # Test exporter
    print("Testing AlarmExporter")
    print("=" * 50)

    exporter = AlarmExporter()

    # Test legacy export format
    print("\nLegacy mode fieldnames:")
    print(exporter.LEGACY_FIELDNAMES)
    print(f"Count: {len(exporter.LEGACY_FIELDNAMES)}")

    # Test extended export format
    print("\nExtended mode fieldnames:")
    print(exporter.EXTENDED_FIELDNAMES)
    print(f"Count: {len(exporter.EXTENDED_FIELDNAMES)}")

    # Create test records
    test_records = [
        AlarmRecord(
            alarm_level="紧急",
            alarm_name="OTS_LOS",
            device="NE3",
            location_info="0-subrack-12-K1UNQ2-1(IN1/OUT1)-OCh:1-ODU2:1",
            occur_time="2025/10/23 11:06",
            topology_id="Topology_mesh15_1",
            alarm_id=1,
            icon_type="孤立根告警",
            ack_status="未确认",
            clear_status="未清除",
            alarm_source="湖北移动数字孪生400G工程:模拟网络:NE3:FONST 6000",
            unified_code="6120",
            alarm_category="物理层故障"
        ),
        AlarmRecord(
            alarm_level="重要",
            alarm_name="OCH_LOS_P",
            device="NE5",
            location_info="0-subrack-8-TNG1SL16-2(LINE1/LINE2)-ODU1:1-OTU1:1",
            occur_time="2025/10/23 11:06",
            topology_id="Topology_mesh15_1",
            alarm_id=2,
            icon_type="衍生告警",
            prev_alarm_id=1,
            ack_status="已确认",
            clear_status="设备清除",
            alarm_source="湖北移动数字孪生400G工程:模拟网络:NE5:FONST 6000",
            unified_code="5914",
            alarm_category="物理层故障"
        )
    ]

    # Test row formatting
    print("\nLegacy row sample:")
    print(exporter._format_legacy_row(test_records[0]))

    print("\nExtended row sample:")
    print(exporter._format_extended_row(test_records[0]))

    print("\nExporter test complete!")

    # Cleanup test file if exists
    import os
    test_file = os.path.join(exporter.config.alarm_dataset_dir, "alarm_ep1_step1.csv")
    if os.path.exists(test_file):
        os.remove(test_file)
        print(f"Cleaned up test file: {test_file}")