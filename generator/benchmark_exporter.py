"""
Benchmark Exporter - Exports the offline-experiment view (benchmark.parquet).
One row per simulation step: flattened truth fields, feature columns,
train/val/test split and difficulty tier.
"""

import json
import os
from typing import List, Dict, Any

import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.config import GeneratorConfig


class BenchmarkExporter:
    """
    Exports featurized step samples to a parquet file for offline experiments.
    """

    def __init__(self, config: GeneratorConfig = None):
        """
        Initialize the benchmark exporter.

        Args:
            config: Configuration instance
        """
        self.config = config or GeneratorConfig()

    def export_benchmark(self, step_dossiers: List[Dict[str, Any]]) -> str:
        """
        Export all step dossiers as a parquet benchmark table.

        Args:
            step_dossiers: Flat list of per-step dossiers from all episodes

        Returns:
            Path to the exported parquet file
        """
        import pandas as pd

        rows = [self._dossier_to_row(d) for d in step_dossiers]
        df = pd.DataFrame(rows)

        filepath = os.path.join(self.config.alarm_dataset_dir,
                                self.config.benchmark_filename)
        df.to_parquet(filepath, index=False)

        print(f"Exported benchmark to: {filepath} ({len(df)} rows)")
        return filepath

    def _dossier_to_row(self, dossier: Dict[str, Any]) -> Dict[str, Any]:
        """Flatten one step dossier into a benchmark table row."""
        alarms = dossier["alarms"]
        active_alarms = [a for a in alarms if a.get("event_kind", "raise") != "clear"]
        severity_counts = {"CRITICAL": 0, "MAJOR": 0, "MINOR": 0, "WARNING": 0}
        for alarm in active_alarms:
            if alarm["severity"] in severity_counts:
                severity_counts[alarm["severity"]] += 1

        impact = dossier["business_impact"]
        evaluation = dossier["evaluation"]
        pattern = dossier.get("pattern", {"mode": "normal", "cycles": 1})
        physical = (dossier.get("physical_state") or {}).get("summary", {})

        return {
            # Sample identity
            "episode_id": dossier["episode_id"],
            "trace_id": dossier["trace_id"],
            "random_seed": dossier["random_seed"],
            "topology_id": dossier["topology_id"],
            "step_time": dossier["step_time"],
            # Root cause labels
            "root_cause_id": dossier["root_cause_id"],
            "fault_object": dossier["fault_object"],
            "fault_intensity": dossier["fault_intensity"],
            "root_count": len(dossier.get("root_causes", [dossier])),
            "pattern_mode": pattern.get("mode", "normal"),
            "cycles": pattern.get("cycles", 1),
            # Features
            "alarm_count": len(active_alarms),
            "clear_count": len(alarms) - len(active_alarms),
            "critical_count": severity_counts["CRITICAL"],
            "major_count": severity_counts["MAJOR"],
            "minor_count": severity_counts["MINOR"],
            "warning_count": severity_counts["WARNING"],
            "unique_nodes": len({a["node_id"] for a in active_alarms}),
            "max_propagation_level": max((a["propagation_level"] for a in active_alarms), default=0),
            "suppressed_count": sum(1 for a in active_alarms if a["is_suppressed"]),
            "chain_count": len({a["chain_id"] for a in active_alarms if a["chain_id"]}),
            # Business impact
            "affected_services": impact["affected_services"],
            "protection_switch": impact["protection_switch"],
            "impact_level": impact["impact_level"],
            # Physical twin state (Phase 3)
            "min_osnr_db": physical.get("min_osnr_db"),
            "min_rx_power_dbm": physical.get("min_rx_power_dbm"),
            "impaired_link_count": physical.get("impaired_link_count"),
            "los_link_count": physical.get("los_link_count"),
            # Evaluation labels
            "top1_truth": evaluation["top1_truth"],
            "secondary_truths": json.dumps(evaluation.get("secondary_truths", []),
                                           ensure_ascii=False),
            "false_root_candidates": json.dumps(evaluation["false_root_candidates"],
                                                ensure_ascii=False),
            "difficulty_level": evaluation["difficulty_level"],
            # Split by episode id hash (~8:1:1)
            "split": self._assign_split(dossier["episode_id"])
        }

    @staticmethod
    def _assign_split(episode_id: str) -> str:
        """Deterministically assign an episode to train/val/test (~8:1:1)."""
        import zlib
        bucket = zlib.crc32(episode_id.encode("utf-8")) % 10
        if bucket < 8:
            return "train"
        if bucket == 8:
            return "val"
        return "test"
