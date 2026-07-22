#!/usr/bin/env python3
"""
OTN Alarm Sample Generator - Main Entry Point
Generates alarm samples using Episode + Step architecture.
Each Episode has a unique topology, and each Step has:
- Service configuration (long path)
- Fault injection (random scenario)
- Alarm collection and export
"""

import argparse
import random
import sys
import os
from typing import List, Dict, Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config.config import GeneratorConfig, DEFAULT_CONFIG, ensure_dirs
from generator.topology_generator import TopologyGenerator
from generator.time_generator import TimeGenerator
from generator.scenario_sampler import ScenarioSampler
from generator.intervention_sampler import InterventionSampler
from generator.intervention_executor import execute_intervention_plan
from generator.calibration import load_calibration_profile
from generator.data_collector import DataCollector
from generator.alarm_exporter import AlarmExporter
from generator.truth_builder import build_step_dossier
from generator.dossier_exporter import DossierExporter
from generator.benchmark_exporter import BenchmarkExporter
from generator.dataset_card import DatasetCardGenerator

try:
    from merge_alarm_datasets import merge_alarm_datasets
except ImportError:
    merge_alarm_datasets = None

from core.simulation_engine import OTNSimulationEngine
from core.physical_twin import PhysicalTwin


class AlarmSampleGenerator:
    """
    Main generator orchestrating the entire Episode + Step process.
    """

    def __init__(self, config: GeneratorConfig = None):
        """
        Initialize the alarm sample generator.

        Args:
            config: Configuration instance
        """
        self.config = config or DEFAULT_CONFIG
        ensure_dirs(self.config)

        # Initialize generators
        self.topology_generator = TopologyGenerator(self.config)
        self.time_generator = TimeGenerator(
            self.config.start_time_str,
            self.config.step_intervals
        )
        self.scenario_sampler = ScenarioSampler(seed=self.config.seed)
        self.intervention_sampler = InterventionSampler(self.config, self.scenario_sampler)
        self.data_collector = DataCollector(self.config)
        self.alarm_exporter = AlarmExporter(self.config)
        self.dossier_exporter = DossierExporter(self.config)
        self.benchmark_exporter = BenchmarkExporter(self.config)
        self.dataset_card_generator = DatasetCardGenerator(self.config)

        # Initialize simulation engine
        self.simulation_engine = OTNSimulationEngine()

        # Phase 3: load calibration profile and wire scenario weights
        alarm_to_scenario = self._build_alarm_scenario_map()
        self.calibration_profile = load_calibration_profile(self.config,
                                                            alarm_to_scenario)
        if self.calibration_profile.scenario_weights:
            self.intervention_sampler.scenario_weights = \
                self.calibration_profile.scenario_weights

        # Random seed for reproducibility
        random.seed(self.config.seed)

    def _build_alarm_scenario_map(self) -> Dict[str, str]:
        """Map alarm names to their owning scenario id (for calibration fitting)."""
        mapping = {}
        for sid, scenario in self.simulation_engine.propagator.active_scenarios.items():
            for alarm_type in list(scenario.primary_alarms) + list(scenario.derivative_alarms):
                mapping[alarm_type.value] = sid
        return mapping

    def generate(self, demo_mode: bool = False) -> Dict[str, Any]:
        """
        Main generation process.

        Args:
            demo_mode: Generate demo-sized data (smaller dataset)

        Returns:
            Dictionary with generation results and statistics
        """
        # Determine configuration based on mode
        if demo_mode:
            episode_count = self.config.demo_episodes
            steps_per_episode = self.config.demo_steps
            print("Generating demo dataset...")
        else:
            episode_count = self.config.episode_count
            steps_per_episode = self.config.steps_per_episode
            print("Generating full dataset...")

        print(f"Configuration: {episode_count} Episodes × {steps_per_episode} Steps")
        print("=" * 50)

        all_records = []
        all_step_dossiers = []
        topology_files = []
        episodes_generated = 0

        # Main generation loop
        for episode_idx in range(episode_count):
            print(f"\nEpisode {episode_idx + 1}/{episode_count}:")
            print("-" * 30)

            # Derived seed per episode for reproducibility
            episode_seed = self.config.seed + episode_idx
            random.seed(episode_seed)

            # Step 1: Create and save topology
            graph, topology_id, topology_info = self.topology_generator.create_topology()
            topology_file = self.topology_generator.save_topology_json(topology_info)
            topology_files.append(topology_file)

            print(f"  Topology: {topology_id} ({topology_info['node_num']} nodes)")

            # Step 2: Initialize network and create services
            success = self.simulation_engine.initialize_network(
                topology_info["type"],
                topology_info["node_num"],
                self.config.mesh_connectivity
            )

            if not success:
                print(f"  Error initializing network, skipping Episode {episode_idx + 1}")
                continue

            # Create services with long path
            service_count = self.config.service_count
            services_created = self.simulation_engine.create_services(
                service_count,
                path_type="long"
            )
            print(f"  Created {services_created} long-path services")

            # Phase 3: build the physical twin for this episode's topology
            physical_twin = None
            if self.config.physical_twin_enabled:
                physical_twin = PhysicalTwin(
                    self.simulation_engine.current_network,
                    tx_power_dbm=self.config.twin_tx_power_dbm,
                    link_length_range_km=self.config.twin_link_length_range_km,
                    span_length_km=self.config.twin_span_length_km,
                    seed=episode_seed
                )

            # Step 3: Execute Steps for this Episode
            episode_records = []
            episode_dossiers = []

            for step_idx in range(steps_per_episode):
                print(f"  Step {step_idx + 1}/{steps_per_episode}")

                # Derived seed per step: every step is replayable from its dossier
                step_seed = episode_seed * 1000 + (step_idx + 1)
                random.seed(step_seed)

                # Generate step time
                step_time = self.time_generator.next_step_time()
                formatted_time = self.time_generator.format_time(step_time)

                # Sample a declarative intervention plan (Phase 2) and execute it
                plan = self.intervention_sampler.sample_plan(
                    topology_info["nodes"],
                    topology_info["edges"]
                )

                print(f"    Mode: {plan.mode}, Interventions: "
                      f"{[(i.scenario_id, i.target_node or i.target_edge) for i in plan.interventions]}")

                events, roots, pattern_meta, physical_state = execute_intervention_plan(
                    self.simulation_engine, plan,
                    twin=physical_twin,
                    calibration=self.calibration_profile
                )

                if events and roots:
                    # CSV keeps only non-clear events for legacy compatibility
                    csv_events = [e for e in events if e.event_kind != "clear"]

                    # Collect and transform alarm events
                    records = self.data_collector.collect_from_events(
                        csv_events,
                        topology_id,
                        formatted_time,
                        roots[0]["root_cause_id"]
                    )

                    episode_records.append(records)

                    # Build the ground-truth dossier for this step
                    step_dossier = build_step_dossier(
                        events,
                        roots,
                        pattern=pattern_meta,
                        episode_idx=episode_idx + 1,
                        step_idx=step_idx + 1,
                        step_seed=step_seed,
                        topology_id=topology_id,
                        step_time=formatted_time,
                        total_services=services_created,
                        physical_state=physical_state,
                        config=self.config
                    )
                    episode_dossiers.append(step_dossier)
                    all_step_dossiers.append(step_dossier)

                    # Export to CSV
                    csv_file = self.alarm_exporter.export_to_csv(
                        records,
                        episode_idx + 1,
                        step_idx + 1
                    )
                else:
                    print("    Intervention plan produced no events, skipping step")
                    episode_records.append([])

            all_records.append(episode_records)

            # Step 4: Export episode dossier (ground truth)
            services_snapshot = [
                {
                    "service_id": s.service_id,
                    "path_sequence": list(s.path_sequence),
                    "status": s.status
                }
                for s in self.simulation_engine.service_manager.get_all_services()
            ]
            self.dossier_exporter.export_episode_dossier(
                episode_idx + 1,
                topology_id,
                topology_file,
                episode_seed,
                services_snapshot,
                episode_dossiers
            )
            episodes_generated += 1

        # Step 5: Generate statistics summary
        print("\n" + "=" * 50)
        print("Generating statistics...")

        summary_file = self.alarm_exporter.export_summary_statistics(
            [step_records for episode_records in all_records for step_records in episode_records],
            episode_count,
            steps_per_episode
        )

        # Step 6: Export benchmark parquet and dataset card
        benchmark_file = self.benchmark_exporter.export_benchmark(all_step_dossiers)
        dataset_card_file = self.dataset_card_generator.render_card(
            all_step_dossiers, episodes_generated, steps_per_episode,
            calibration_profile=self.calibration_profile
        )

        # Calculate total records
        total_records = sum(
            len(step_records)
            for episode_records in all_records
            for step_records in episode_records
        )

        print(f"\nGeneration Complete!")
        print(f"Total records: {total_records}")
        print(f"Topology files: {len(topology_files)}")
        print(f"CSV files generated: {episode_count * steps_per_episode}")

        return {
            "episode_count": episode_count,
            "steps_per_episode": steps_per_episode,
            "total_records": total_records,
            "topology_files": topology_files,
            "alarm_dataset_dir": self.config.alarm_dataset_dir,
            "summary_file": summary_file,
            "benchmark_file": benchmark_file,
            "dataset_card_file": dataset_card_file
        }


def main():
    """Main entry point with command-line arguments."""
    parser = argparse.ArgumentParser(
        description="OTN Alarm Sample Generator"
    )

    parser.add_argument(
        "--demo",
        action="store_true",
        help="Generate demo-sized dataset (smaller, faster)"
    )

    parser.add_argument(
        "--episodes",
        type=int,
        help="Number of episodes to generate"
    )

    parser.add_argument(
        "--steps",
        type=int,
        help="Number of steps per episode"
    )

    parser.add_argument(
        "--seed",
        type=int,
        help="Random seed for reproducibility"
    )

    args = parser.parse_args()

    # Create custom config if needed
    config = GeneratorConfig()

    if args.episodes:
        config.episode_count = args.episodes
        config.demo_episodes = args.episodes  # Also use for demo mode
    if args.steps:
        config.steps_per_episode = args.steps
        config.demo_steps = args.steps
    if args.seed:
        config.seed = args.seed

    # Run generation
    generator = AlarmSampleGenerator(config)
    result = generator.generate(demo_mode=args.demo)

    # Print final result
    print("\n" + "=" * 50)
    print("Generation Result Summary:")
    print(f"  Episodes: {result['episode_count']}")
    print(f"  Steps/Episode: {result['steps_per_episode']}")
    print(f"  Total Records: {result['total_records']}")
    print(f"  Topology Files: {len(result['topology_files'])}")
    print(f"  Output Directory: {os.path.abspath(config.alarm_dataset_dir)}")

    # Merge all datasets into sim_alarm_datasets.csv
    if merge_alarm_datasets:
        print("\n" + "-" * 50)
        print("Merging all datasets...")
        success = merge_alarm_datasets()
        if success:
            print("Merged dataset created: data/sim_alarm_datasets.csv")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nGeneration interrupted by user")
    except Exception as e:
        print(f"\nError during generation: {e}")
        import traceback
        print(traceback.format_exc())
