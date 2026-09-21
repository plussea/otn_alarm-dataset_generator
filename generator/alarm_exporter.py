"""
Alarm Data Exporter - Derives the legacy 5-column CSV from dossier alarm
entries (truth_builder output). There is no separate record layer: the
dossier representation is the single serialization authority, and the CSV
is a projection of it (non-clear events only).
"""

import csv
import os
from typing import Dict, List, Tuple, Any

from config.config import GeneratorConfig

# Field names (fixed 5 columns as specified)
CSV_FIELDNAMES = [
    "告警级别",
    "告警名称",
    "设备",
    "定位信息",
    "最近发生时间"
]


def build_csv_rows(alarm_entries: List[Dict[str, Any]],
                   config: GeneratorConfig = None) -> List[Dict[str, str]]:
    """
    Derive 5-column CSV rows from dossier alarm entries.

    Only non-clear events are exported (legacy CSV compatibility);
    severity is mapped to Chinese via config.SEVERITY_MAP.

    Args:
        alarm_entries: Dossier alarm entry dicts (truth_builder output)
        config: Configuration instance

    Returns:
        List of row dicts keyed by the Chinese CSV column names
    """
    config = config or GeneratorConfig()
    rows = []
    for entry in alarm_entries:
        if entry.get("event_kind", "raise") == "clear":
            continue
        rows.append({
            "告警级别": config.SEVERITY_MAP.get(entry["severity"], "提示"),
            "告警名称": entry["alarm_type"],
            "设备": entry["node_id"],
            "定位信息": entry["location_info"],
            "最近发生时间": entry["occur_time"]
        })
    return rows


class AlarmExporter:
    """
    Exports dossier alarm entries to CSV format with UTF-8 encoding.
    """

    def __init__(self, config: GeneratorConfig = None):
        """
        Initialize the alarm exporter.

        Args:
            config: Configuration instance
        """
        self.config = config or GeneratorConfig()

    def export_step_csv(self, alarm_entries: List[Dict[str, Any]],
                        episode_idx: int, step_idx: int) -> str:
        """
        Export one step's alarm entries to a 5-column CSV file.

        Args:
            alarm_entries: Dossier alarm entry dicts (all event kinds;
                clear events are filtered out)
            episode_idx: Episode index (starting from 1)
            step_idx: Step index within the episode (starting from 1)

        Returns:
            Path to the exported CSV file
        """
        # Create filename
        filename = f"alarm_ep{episode_idx}_step{step_idx}.csv"
        filepath = os.path.join(self.config.alarm_dataset_dir, filename)

        rows = build_csv_rows(alarm_entries, self.config)

        # Write to CSV
        with open(filepath, "w", newline="", encoding="utf-8-sig") as csvfile:
            writer = csv.DictWriter(csvfile, fieldnames=CSV_FIELDNAMES)
            writer.writeheader()
            writer.writerows(rows)

        print(f"Exported alarm data to: {filepath} ({len(rows)} records)")
        return filepath

    def export_summary_statistics(self,
                                  step_data: List[Tuple[int, int, List[Dict[str, Any]]]]
                                  ) -> str:
        """
        Export summary statistics to CSV.

        Args:
            step_data: Explicit (episode_idx, step_idx, alarm_entries) triples
                (1-based indices). Pairing is explicit — no positional
                arithmetic — so skipped episodes/steps cannot misalign rows.

        Returns:
            Path to the summary CSV file
        """
        filename = "summary_statistics.csv"
        filepath = os.path.join(self.config.alarm_dataset_dir, filename)

        # Collect per-step statistics
        step_stats = [
            self._calculate_step_statistics(entries, episode_idx, step_idx)
            for episode_idx, step_idx, entries in step_data
        ]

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

    def _calculate_step_statistics(self, alarm_entries: List[Dict[str, Any]],
                                   episode_idx: int, step_idx: int) -> Dict[str, Any]:
        """
        Calculate statistics for a single step.

        Args:
            alarm_entries: Dossier alarm entries from a single step
                (severity is the English enum value, e.g. "CRITICAL")
            episode_idx: Episode index (1-based)
            step_idx: Step index (1-based)

        Returns:
            Statistics dictionary
        """
        # Count by severity (non-clear events only, matching the CSV export)
        counts = {
            "Critical": 0,
            "Major": 0,
            "Minor": 0,
            "Warning": 0
        }

        total = 0
        for entry in alarm_entries:
            if entry.get("event_kind", "raise") == "clear":
                continue
            total += 1
            eng_severity = entry["severity"].capitalize()
            if eng_severity in counts:
                counts[eng_severity] += 1

        return {
            "Episode": episode_idx,
            "Step": step_idx,
            "Total_Alarms": total,
            "Critical": counts["Critical"],
            "Major": counts["Major"],
            "Minor": counts["Minor"],
            "Warning": counts["Warning"]
        }
