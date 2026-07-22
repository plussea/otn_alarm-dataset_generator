"""
Dossier Exporter - Writes per-episode ground-truth dossier files.
The dossier is the primary dataset object (GROUND TRUTH) of the rebuild:
topology snapshot reference, services, and per-step truth dossiers.
"""

import json
import os
from typing import List, Dict, Any

import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.config import GeneratorConfig


class DossierExporter:
    """
    Exports episode dossiers (ground truth) to JSON files.
    """

    def __init__(self, config: GeneratorConfig = None):
        """
        Initialize the dossier exporter.

        Args:
            config: Configuration instance
        """
        self.config = config or GeneratorConfig()

    def export_episode_dossier(self, episode_idx: int,
                               topology_id: str,
                               topology_file: str,
                               episode_seed: int,
                               services: List[Dict[str, Any]],
                               step_dossiers: List[Dict[str, Any]]) -> str:
        """
        Export one episode's dossier to dossier_ep{N}.json.

        Args:
            episode_idx: Episode index (1-based)
            topology_id: Topology identifier
            topology_file: Path to the topology JSON snapshot
            episode_seed: Derived seed used for this episode
            services: Service snapshots [{service_id, path_sequence, status}]
            step_dossiers: Per-step dossiers from truth_builder

        Returns:
            Path to the exported JSON file
        """
        filename = self.config.dossier_filename_tpl.format(episode_idx)
        filepath = os.path.join(self.config.alarm_dataset_dir, filename)

        dossier = {
            "episode_id": f"ep{episode_idx:03d}",
            "topology_id": topology_id,
            "topology_file": topology_file,
            "random_seed": episode_seed,
            "services": services,
            "steps": step_dossiers
        }

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(dossier, f, ensure_ascii=False, indent=2)

        print(f"Exported episode dossier to: {filepath} ({len(step_dossiers)} steps)")
        return filepath
