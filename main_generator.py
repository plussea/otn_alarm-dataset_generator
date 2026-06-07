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
from generator.data_collector import DataCollector
from generator.alarm_exporter import AlarmExporter

try:
    from merge_alarm_datasets import merge_alarm_datasets
except ImportError:
    merge_alarm_datasets = None

from core.simulation_engine import OTNSimulationEngine, SimulationRequest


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
        self.data_collector = DataCollector(self.config)
        self.alarm_exporter = AlarmExporter(self.config)

        # Initialize simulation engine
        self.simulation_engine = OTNSimulationEngine()

        # Random seed for reproducibility
        random.seed(self.config.seed)

    def generate(self, demo_mode: bool = False,
                 export_mode: str = "legacy") -> Dict[str, Any]:
        """
        Main generation process.

        Args:
            demo_mode: Generate demo-sized data (smaller dataset)
            export_mode: Export mode ("legacy" = 5 fields, "extended" = 17 fields)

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
        print(f"Export mode: {export_mode} ({'17 fields' if export_mode == 'extended' else '5 fields'})")
        print(f"Total scenarios: 35 (S01-S20 original + S21-S38 real-data aligned)")
        print("=" * 50)

        all_records = []
        topology_files = []

        # Main generation loop
        for episode_idx in range(episode_count):
            print(f"\nEpisode {episode_idx + 1}/{episode_count}:")
            print("-" * 30)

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

            # Step 3: Execute Steps for this Episode
            episode_records = []

            for step_idx in range(steps_per_episode):
                print(f"  Step {step_idx + 1}/{steps_per_episode}")

                # Generate step time
                step_time = self.time_generator.next_step_time()
                formatted_time = self.time_generator.format_time(step_time)

                # Sample scenario and failure location
                scenario_id = self.scenario_sampler.sample_scenario()
                target_node, target_edge = self.scenario_sampler.sample_failure_location(
                    topology_info["nodes"],
                    topology_info["edges"]
                )

                print(f"    Scenario: {scenario_id}, Target: {target_node}",
                      f"→ {target_edge}" if target_edge else "")

                # Create simulation request
                request = SimulationRequest(
                    scenario_id=scenario_id,
                    target_node=target_node,
                    target_edge=target_edge,
                    service_count=0  # Reuse existing services
                )

                # Execute simulation
                result = self.simulation_engine.execute_simulation(request)

                if result.success:
                    # Collect and transform alarm events
                    records = self.data_collector.collect_from_events(
                        result.generated_alarms,
                        topology_id,
                        formatted_time,
                        scenario_id,
                        export_mode=export_mode
                    )

                    episode_records.append(records)

                    # Export to CSV with specified mode
                    csv_file = self.alarm_exporter.export_to_csv(
                        records,
                        episode_idx + 1,
                        step_idx + 1,
                        mode=export_mode
                    )
                else:
                    print(f"    Simulation failed: {result.error_message}")
                    episode_records.append([])

            all_records.append(episode_records)

        # Step 4: Generate statistics summary
        print("\n" + "=" * 50)
        print("Generating statistics...")

        summary_file = self.alarm_exporter.export_summary_statistics(
            [step_records for episode_records in all_records for step_records in episode_records],
            episode_count,
            steps_per_episode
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
            "summary_file": summary_file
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

    parser.add_argument(
        "--mode",
        choices=["legacy", "extended"],
        default="legacy",
        help="Export mode: legacy (5 fields) or extended (17 fields)"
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

    # Run generation with specified export mode
    generator = AlarmSampleGenerator(config)
    result = generator.generate(demo_mode=args.demo, export_mode=args.mode)

    # Print final result
    print("\n" + "=" * 50)
    print("Generation Result Summary:")
    print(f"  Episodes: {result['episode_count']}")
    print(f"  Steps/Episode: {result['steps_per_episode']}")
    print(f"  Export Mode: {args.mode}")
    print(f"  Total Records: {result['total_records']}")
    print(f"  Topology Files: {len(result['topology_files'])}")
    print(f"  Output Directory: {os.path.abspath(config.alarm_dataset_dir)}")

    # Merge all datasets into sim_alarm_datasets.csv
    if merge_alarm_datasets:
        print("\n" + "-" * 50)
        print("Merging all datasets...")

        # For extended mode, also export merged extended dataset
        if args.mode == "extended":
            merged_extended = os.path.join(config.alarm_dataset_dir, "sim_alarm_datasets_extended.csv")
            print(f"Merged extended dataset will be saved to: {merged_extended}")

        success = merge_alarm_datasets(mode=args.mode)
        if success:
            if args.mode == "legacy":
                print("Merged dataset created: data/sim_alarm_datasets.csv")
            else:
                print("Merged dataset created: data/alarm_datasets/sim_alarm_datasets_extended.csv")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nGeneration interrupted by user")
    except Exception as e:
        print(f"\nError during generation: {e}")
        import traceback
        print(traceback.format_exc())
