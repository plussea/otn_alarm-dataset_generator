"""
Scenario Sampler - Samples fault scenarios and failure locations.
Randomly selects from the 20 predefined fault scenarios (S01-S20).
"""

import random
from typing import List, Tuple, Optional


# All 20 predefined fault scenarios
ALL_SCENARIOS = [
    "S01", "S02", "S03", "S04", "S05",
    "S06", "S07", "S08", "S09", "S10",
    "S11", "S12", "S13", "S14", "S15",
    "S16", "S17", "S18", "S19", "S20"
]

# Scenario categories (for potential weighted sampling)
PHYSICAL_LAYER_SCENARIOS = ["S01", "S02", "S03", "S04", "S05", "S06", "S07", "S08", "S09", "S10"]
ELECTRICAL_PROTOCOL_SCENARIOS = ["S11", "S12", "S13", "S14", "S15", "S16", "S17", "S18", "S19", "S20"]


class ScenarioSampler:
    """
    Samples fault scenarios and failure locations for injection.
    """

    def __init__(self, seed: int = 42, weighted_sampling: bool = True):
        """
        Initialize the scenario sampler.

        Args:
            seed: Random seed for reproducibility
            weighted_sampling: Whether to use weighted sampling (equal distribution)
        """
        self.seed = seed
        self.weighted_sampling = weighted_sampling
        self.scenario_history = []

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
            scenario = random.choice(underrepresented)
        else:
            scenario = random.choice(ALL_SCENARIOS)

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
        if edges and random.random() < 0.5:
            # Edge-based failure
            edge = random.choice(edges)
            # Choose one node as the primary (for scenarios that need a node)
            target_node = random.choice(edge)
            target_edge = edge
        else:
            # Node-based failure
            target_node = random.choice(nodes)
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
