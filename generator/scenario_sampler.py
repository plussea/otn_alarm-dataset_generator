"""
Scenario Sampler - Samples fault scenarios and failure locations.
Randomly selects from the 20 predefined fault scenarios (S01-S20).
"""

import random
from typing import List, Tuple, Optional

from core.scenario_registry import (
    ALL_SCENARIOS, PHYSICAL_SCENARIOS, ELECTRICAL_SCENARIOS,
)

# Back-compat aliases; the registry (core/scenario_registry.py) is the single
# source of truth for scenario lists.
PHYSICAL_LAYER_SCENARIOS = PHYSICAL_SCENARIOS
ELECTRICAL_PROTOCOL_SCENARIOS = ELECTRICAL_SCENARIOS


class ScenarioSampler:
    """
    Samples fault scenarios and failure locations for injection.
    """

    def __init__(self, seed: int = 42, weighted_sampling: bool = True,
                 rng: Optional[random.Random] = None):
        """
        Initialize the scenario sampler.

        Args:
            seed: Random seed for reproducibility (builds an internal
                ``random.Random(seed)``; pass None to fall back to the global
                ``random`` module — legacy behavior)
            weighted_sampling: Whether to use weighted sampling (equal distribution)
            rng: Pre-built randomness source; takes precedence over ``seed``
        """
        self.seed = seed
        self.weighted_sampling = weighted_sampling
        self.scenario_history = []
        if rng is not None:
            self.rng = rng
        elif seed is not None:
            self.rng = random.Random(seed)
        else:
            self.rng = random  # legacy fallback: global random module

    def sample_scenario(self) -> str:
        """
        Sample a random fault scenario from S01-S20.

        Returns:
            Scenario ID (e.g., "S01", "S15")
        """
        if self.weighted_sampling and self.scenario_history:
            # Try to balance the sampling
            scenario_counts = {s: self.scenario_history.count(s) for s in ALL_SCENARIOS}
            min_count = min(scenario_counts.values())
            underrepresented = [s for s, cnt in scenario_counts.items() if cnt == min_count]
            scenario = self.rng.choice(underrepresented)
        else:
            scenario = self.rng.choice(ALL_SCENARIOS)

        self.scenario_history.append(scenario)
        return scenario

    def sample_failure_location(self, nodes: List[str],
                                edges: Optional[List[List[str]]] = None) -> Tuple[str, Optional[List[str]]]:
        """
        Sample a random failure location from nodes and/or edges.

        Args:
            nodes: List of node IDs
            edges: Optional list of edges (each edge is [node1, node2])

        Returns:
            Tuple of (target_node, target_edge)
            - For node-based scenarios: target_node is set, target_edge is None
            - For edge-based scenarios: target_edge is set, target_node may be None
        """
        # First decide whether to target a node or edge (if edges are provided)
        if edges and self.rng.random() < 0.5:
            # Edge-based failure
            edge = self.rng.choice(edges)
            # Choose one node as the primary (for scenarios that need a node)
            target_node = self.rng.choice(edge)
            target_edge = edge
        else:
            # Node-based failure
            target_node = self.rng.choice(nodes)
            target_edge = None

        return target_node, target_edge

    def get_scenario_category(self, scenario_id: str) -> str:
        """
        Get the category of a scenario.

        Args:
            scenario_id: Scenario ID (S01-S20)

        Returns:
            "PHYSICAL" or "ELECTRICAL_PROTOCOL"
        """
        if scenario_id in PHYSICAL_LAYER_SCENARIOS:
            return "PHYSICAL"
        return "ELECTRICAL_PROTOCOL"

    def reset_history(self):
        """Reset the sampling history."""
        self.scenario_history = []


if __name__ == "__main__":
    # Test scenario sampler
    print("Testing ScenarioSampler")
    print("=" * 50)

    sampler = ScenarioSampler(seed=42)

    # Test scenario sampling
    print("\nScenario sampling (20 samples):")
    samples = [sampler.sample_scenario() for _ in range(20)]
    for i, s in enumerate(samples):
        print(f"  {i+1:2d}: {s} ({sampler.get_scenario_category(s)})")

    # Test distribution
    from collections import Counter
    count = Counter(samples)
    print(f"\nDistribution: {dict(count)}")

    # Test location sampling
    test_nodes = ["NE1", "NE2", "NE3", "NE4", "NE5"]
    test_edges = [["NE1", "NE2"], ["NE2", "NE3"], ["NE3", "NE4"], ["NE4", "NE5"], ["NE1", "NE5"]]

    print("\nLocation sampling (10 samples):")
    for i in range(10):
        node, edge = sampler.sample_failure_location(test_nodes, test_edges)
        edge_str = f"{edge[0]}-{edge[1]}" if edge else "None"
        print(f"  {i+1:2d}: node={node:4}, edge={edge_str}")
