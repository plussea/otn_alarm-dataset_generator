"""
Alarm Data Exporter - Exports alarm records to CSV files.
Handles data formatting, file naming, and encoding.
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
    """

    def __init__(self, config: GeneratorConfig = None):
        """
        Initialize the alarm exporter.

        Args:
            config: Configuration instance
        """
        self.config = config or GeneratorConfig()

    def export_to_csv(self, records: List[AlarmRecord],
                     episode_idx: int, step_idx: int) -> str:
        """
        Export alarm records to CSV file.

        Args:
            records: List of AlarmRecord
            episode_idx: Episode index (starting from 1)
            step_idx: Step index within the episode (starting from 1)

        Returns:
            Path to the exported CSV file
        """
        # Create filename
        filename = f"alarm_ep{episode_idx}_step{step_idx}.csv"
        filepath = os.path.join(self.config.alarm_dataset_dir, filename)

        # Field names (fixed 6 columns as specified)
        fieldnames = [
            "告警级别",
            "告警名称",
            "设备",
            "定位信息",
            "最近发生时间",
            "拓扑 id"
        ]

        # Write to CSV
        with open(filepath, "w", newline="", encoding="utf-8-sig") as csvfile:
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
            writer.writeheader()

            for record in records:
                writer.writerow({
                    "告警级别": record.alarm_level,
                    "告警名称": record.alarm_name,
                    "设备": record.device,
                    "定位信息": record.location_info,
                    "最近发生时间": record.occur_time,
                    "拓扑 id": record.topology_id
                })

        print(f"Exported alarm data to: {filepath} ({len(records)} records)")
        return filepath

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

    def export_full_dataset(self, all_records: List[List[AlarmRecord]],
                           filename: str = "full_dataset.csv") -> str:
        """
        Export all records from all steps into a single CSV file.

        Args:
            all_records: List of records per step
            filename: Output filename

        Returns:
            Path to the full dataset CSV file
        """
        filepath = os.path.join(self.config.alarm_dataset_dir, filename)

        fieldnames = [
            "Episode",
            "Step",
            "告警级别",
            "告警名称",
            "设备",
            "定位信息",
            "最近发生时间",
            "拓扑 id"
        ]

        with open(filepath, "w", newline="", encoding="utf-8-sig") as csvfile:
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
            writer.writeheader()

            for episode_idx, episode_records in enumerate(all_records):
                for step_idx, step_records in enumerate(episode_records):
                    for record in step_records:
                        writer.writerow({
                            "Episode": episode_idx + 1,
                            "Step": step_idx + 1,
                            "告警级别": record.alarm_level,
                            "告警名称": record.alarm_name,
                            "设备": record.device,
                            "定位信息": record.location_info,
                            "最近发生时间": record.occur_time,
                            "拓扑 id": record.topology_id
                        })

        total_records = sum(len(step) for episode in all_records for step in episode)
        print(f"Exported full dataset to: {filepath} ({total_records} records)")
        return filepath


if __name__ == "__main__":
    # Test exporter (would require real alarm events)
    print("Testing AlarmExporter")
    print("=" * 50)

    print("Note: This test would normally require actual alarm records from simulation.")

    # Create a small number of test records
    from generator.data_collector import AlarmRecord

    test_records = [
        AlarmRecord(
            alarm_level="紧急",
            alarm_name="OTS_LOS",
            device="NE3",
            location_info="0-subrack-12-K1UNQ2-1(IN1/OUT1)-OCh:1-ODU2:1",
            occur_time="2025/10/23 11:06",
            topology_id="Topology_mesh15_1"
        ),
        AlarmRecord(
            alarm_level="重要",
            alarm_name="ODU_SNCP_STA_INDI",
            device="NE5",
            location_info="0-subrack-8-TNG1SL16-2(LINE1/LINE2)-ODU1:1-OTU1:1",
            occur_time="2025/10/23 11:06",
            topology_id="Topology_mesh15_1"
        ),
        AlarmRecord(
            alarm_level="提示",
            alarm_name="TEMP_HEAT",
            device="NE2",
            location_info="1-subrack-3-K1OB1-1(IN1/OUT1)-OCh:10",
            occur_time="2025/10/23 11:06",
            topology_id="Topology_mesh15_1"
        )
    ]

    # Export test records
    exporter = AlarmExporter()
    test_file = exporter.export_to_csv(test_records, episode_idx=1, step_idx=1)

    # Verify file creation
    import os.path
    if os.path.exists(test_file):
        print(f"✓ Test file created successfully: {test_file}")
        # Cleanup test file
        os.remove(test_file)
