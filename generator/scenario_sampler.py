"""
Scenario Sampler - Samples fault scenarios and failure locations.
Randomly selects from the 35 predefined fault scenarios (S01-S38).
Updated to include real-data aligned scenarios (S21-S38).
"""

import random
from typing import List, Tuple, Optional


# All 35 predefined fault scenarios (S01-S20 + S21-S38)
ALL_SCENARIOS = [
    # Original S01-S20
    "S01", "S02", "S03", "S04", "S05",
    "S06", "S07", "S08", "S09", "S10",
    "S11", "S12", "S13", "S14", "S15",
    "S16", "S17", "S18", "S19", "S20",
    # New S21-S38 (real-data aligned)
    "S21", "S22", "S23", "S25",
    "S26", "S28", "S29", "S31",
    "S32", "S33", "S34", "S35",
    "S36", "S37", "S38"
]

# Scenario categories (for potential weighted sampling)
# Physical layer: S01-S10 (original) + S21-S23 (new)
PHYSICAL_LAYER_SCENARIOS = [
    "S01", "S02", "S03", "S04", "S05",
    "S06", "S07", "S08", "S09", "S10",
    "S21", "S22", "S23"  # New physical layer scenarios
]

# Electrical/Protocol/System layer: S11-S20 (original) + S25-S38 (new)
ELECTRICAL_PROTOCOL_SCENARIOS = [
    "S11", "S12", "S13", "S14", "S15",
    "S16", "S17", "S18", "S19", "S20",
    "S25", "S26", "S28", "S29", "S31",  # New protocol/system scenarios
    "S32", "S33", "S34", "S35", "S36", "S37", "S38"
]

# High priority scenarios (based on real data frequency)
HIGH_PRIORITY_SCENARIOS = [
    "S01", "S02",  # Original high frequency
    "S21",  # RLOS - 10.1% of real data
    "S22",  # IOP_LOW - 9.8% of real data
    "S26",  # FEC - 3.5% of real data
    "S29",  # Equipment failure - 2% of real data
]

# Scenario description mapping
SCENARIO_NAMES = {
    # Original
    "S01": "光纤断裂",
    "S02": "线路衰减",
    "S03": "输入功率过载",
    "S04": "分插复用故障",
    "S05": "激光器老化",
    "S06": "ALS触发",
    "S07": "泵浦激光器故障",
    "S08": "光模块不匹配",
    "S09": "频谱分析失败",
    "S10": "ALC调整失败",
    "S11": "背板总线故障",
    "S12": "软件升级失败",
    "S13": "DCN冲突",
    "S14": "OSUflex配置错误",
    "S15": "以太网广播风暴",
    "S16": "时钟同步丢失",
    "S17": "APS协议失败",
    "S18": "集群链路故障",
    "S19": "PTP时间同步失败",
    "S20": "数据库损坏",
    # New real-data aligned
    "S21": "光纤断裂(真实数据)",
    "S22": "光功率衰减",
    "S23": "激光器故障(真实数据)",
    "S25": "配置失配",
    "S26": "FEC信号劣化",
    "S28": "GFP客户信号丢失",
    "S29": "设备故障与电源异常",
    "S31": "保护倒换与恢复",
    "S32": "OTU帧丢失震荡",
    "S33": "PM连接锁定",
    "S34": "SM踪迹标识失配",
    "S35": "OPU客户信号失效",
    "S36": "故障自动恢复",
    "S37": "信号劣化升级",
    "S38": "多点链路故障",
}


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
        Sample a random fault scenario from S01-S38.

        Returns:
            Scenario ID (e.g., "S01", "S21", "S38")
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
