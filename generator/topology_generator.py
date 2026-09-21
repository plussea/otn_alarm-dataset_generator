"""
Topology Generator - Generates and stores OTN network topologies.
Reuses the existing NetworkGraph class from core.network_graph.
"""

import random
import json
import os
from typing import Dict, List, Tuple, Any
import networkx as nx

from core.network_graph import NetworkGraph
from config.config import GeneratorConfig


class TopologyGenerator:
    """
    Generates OTN network topologies and stores them in structured JSON format.
    """

    def __init__(self, config: GeneratorConfig = None):
        """
        Initialize the topology generator.

        Args:
            config: Configuration instance (uses DEFAULT_CONFIG if None)
        """
        self.config = config or GeneratorConfig()
        self.network_graph = NetworkGraph()
        self.topology_counter = {}  # Tracks sequence numbers for topology IDs

    def generate_topology_id(self, topology_type: str, node_num: int) -> str:
        """
        Generate a unique topology ID.

        Args:
            topology_type: "MESH" or "RING"
            node_num: Number of nodes in the topology

        Returns:
            Topology ID in format: Topology_<type><num>_<seq>
            Example: Topology_mesh15_1
        """
        key = f"{topology_type.lower()}{node_num}"
        if key not in self.topology_counter:
            self.topology_counter[key] = 0
        self.topology_counter[key] += 1
        return f"Topology_{key}_{self.topology_counter[key]}"

    def create_topology(self, rng: random.Random = None) -> Tuple[nx.Graph, str, Dict[str, Any]]:
        """
        Create a random topology based on configuration probabilities.

        Args:
            rng: Injectable randomness source; None falls back to the global
                ``random`` module (legacy behavior)

        Returns:
            Tuple of (networkx_graph, topology_id, topology_info)
        """
        r = rng if rng is not None else random
        # Randomly choose topology type (90% MESH, 10% RING)
        if r.random() < self.config.mesh_probability:
            topology_type = "MESH"
        else:
            topology_type = "RING"

        # Randomly choose node count within range
        node_count = r.randint(
            self.config.node_count_range[0],
            self.config.node_count_range[1]
        )

        # Generate topology ID
        topology_id = self.generate_topology_id(topology_type, node_count)

        # Create the topology using NetworkGraph
        if topology_type == "MESH":
            graph = self.network_graph.create_random_mesh_topology(
                node_count,
                self.config.mesh_connectivity,
                rng=r
            )
        else:
            graph = self.network_graph.create_ring_topology(node_count, rng=r)

        # Build topology info dict for JSON storage
        topology_info = self._build_topology_info(graph, topology_id, topology_type, node_count)

        return graph, topology_id, topology_info

    def _build_topology_info(self, graph: nx.Graph, topology_id: str,
                            topology_type: str, node_num: int) -> Dict[str, Any]:
        """
        Build the minimal topology info dictionary for JSON storage.

        Args:
            graph: NetworkX graph object
            topology_id: Unique topology identifier
            topology_type: "MESH" or "RING"
            node_num: Number of nodes

        Returns:
            Dictionary with topology information
        """
        # Get sorted node list
        nodes = sorted(graph.nodes())

        # Get edge list (sorted for consistency)
        edges = []
        spans = []
        for u, v in graph.edges():
            # Store edges as sorted tuples for consistency
            if u < v:
                edges.append([u, v])
            else:
                edges.append([v, u])
            link_id = graph[u][v].get("link_id")
            span = self.network_graph.links.get(link_id)
            if span:
                spans.append({
                    "span_id": span.span_id,
                    "node1": span.node1,
                    "node2": span.node2,
                    "distance": span.distance,
                    "tx_core": span.tx_fiber.core_id,
                    "rx_core": span.rx_fiber.core_id,
                    "fiber_type": span.fiber_type
                })
        edges.sort()

        return {
            "topology_id": topology_id,
            "type": topology_type,
            "node_num": node_num,
            "nodes": nodes,
            "edges": edges,
            "spans": spans
        }

    def save_topology_json(self, topology_info: Dict[str, Any]) -> str:
        """
        Save topology information to JSON file.

        Args:
            topology_info: Topology information dictionary

        Returns:
            Path to the saved JSON file
        """
        topology_id = topology_info["topology_id"]
        filename = f"{topology_id}.json"
        filepath = os.path.join(self.config.topology_dir, filename)

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(topology_info, f, ensure_ascii=False, indent=2)

        print(f"Topology saved: {filepath}")
        return filepath

    def load_topology_json(self, topology_id: str) -> Dict[str, Any]:
        """
        Load topology information from JSON file.

        Args:
            topology_id: Topology identifier

        Returns:
            Topology information dictionary
        """
        filename = f"{topology_id}.json"
        filepath = os.path.join(self.config.topology_dir, filename)

        with open(filepath, "r", encoding="utf-8") as f:
            return json.load(f)


if __name__ == "__main__":
    # Test topology generation
    from config.config import DEFAULT_CONFIG, ensure_dirs

    ensure_dirs(DEFAULT_CONFIG)

    print("Testing TopologyGenerator")
    print("=" * 50)

    generator = TopologyGenerator(DEFAULT_CONFIG)

    # Generate a few test topologies
    for i in range(3):
        graph, topology_id, topology_info = generator.create_topology()
        print(f"\nGenerated topology: {topology_id}")
        print(f"  Type: {topology_info['type']}")
        print(f"  Nodes: {len(topology_info['nodes'])}")
        print(f"  Edges: {len(topology_info['edges'])}")

        # Save and reload to test
        filepath = generator.save_topology_json(topology_info)
        loaded_info = generator.load_topology_json(topology_id)
        print(f"  Load verification: {loaded_info['topology_id'] == topology_id}")
