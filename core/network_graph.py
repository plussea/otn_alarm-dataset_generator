"""
Network Topology Management for OTN Alarm Simulation System
Handles network graph creation, topology generation, and pathfinding
"""

import networkx as nx
import random
import math
from typing import Dict, List, Tuple, Optional, Any
from dataclasses import dataclass

import sys
import os

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

@dataclass
class Node:
    """Represents a network node (OTN site)"""
    node_id: str
    node_type: str  # OADM, OXC, ROADM, etc.
    location: Tuple[float, float]  # (latitude, longitude)
    capacity: int  # Number of wavelength channels


@dataclass
class Link:
    """Represents a network link (fiber optic connection)"""
    link_id: str
    node1: str
    node2: str
    distance: float  # Distance in kilometers
    fiber_type: str  # G.652, G.655, etc.
    capacity: int  # Number of fiber pairs


class NetworkGraph:
    """Manages the OTN network topology and graph operations"""

    def __init__(self):
        """Initialize NetworkGraph"""
        self.graph = nx.Graph()
        self.nodes: Dict[str, Node] = {}
        self.links: Dict[str, Link] = {}
        self.topology_type = "MESH"

    def create_random_mesh_topology(self, num_nodes: int = 10, connectivity: float = 0.4) -> nx.Graph:
        """
        Create a random mesh topology

        Args:
            num_nodes: Number of nodes in the network
            connectivity: Connectivity factor (0.1 to 1.0)

        Returns:
            NetworkX Graph object
        """
        print(f"Creating random mesh topology with {num_nodes} nodes...")

        # Clear existing graph
        self.graph.clear()
        self.nodes.clear()
        self.links.clear()

        # Create random geographic positions
        positions = self._generate_random_positions(num_nodes)

        # Create nodes
        for i in range(num_nodes):
            node_id = f"N{i+1}"
            node_type = random.choice(["OADM", "OXC", "ROADM"])
            location = positions[i]
            capacity = random.choice([40, 80, 96])  # DWDM channels

            node = Node(node_id, node_type, location, capacity)
            self.nodes[node_id] = node

            # Add to NetworkX graph
            self.graph.add_node(node_id, **{
                'node_type': node_type,
                'latitude': location[0],
                'longitude': location[1],
                'capacity': capacity
            })

        # Calculate number of edges based on connectivity
        max_edges = num_nodes * (num_nodes - 1) // 2
        target_edges = int(max_edges * connectivity)

        # Create edges using Erdős–Rényi model approach
        edge_count = 0
        attempts = 0
        max_attempts = target_edges * 3

        while edge_count < target_edges and attempts < max_attempts:
            node1, node2 = random.sample(list(self.nodes.keys()), 2)

            # Check if edge already exists
            if not self.graph.has_edge(node1, node2):
                # Calculate distance between nodes
                lat1, lon1 = self.nodes[node1].location
                lat2, lon2 = self.nodes[node2].location
                distance = self._calculate_distance(lat1, lon1, lat2, lon2)

                # Skip if distance is too short (same location) or too long (>2000km)
                if 10 < distance < 2000:
                    fiber_type = random.choice(["G.652", "G.655", "G.657"])
                    link_capacity = random.choice([2, 4, 8])  # Number of fiber pairs
                    link_id = f"L{edge_count+1:03d}"

                    link = Link(link_id, node1, node2, distance, fiber_type, link_capacity)
                    self.links[link_id] = link

                    # Add edge to NetworkX graph
                    self.graph.add_edge(node1, node2, **{
                        'link_id': link_id,
                        'distance': distance,
                        'fiber_type': fiber_type,
                        'capacity': link_capacity
                    })

                    edge_count += 1

            attempts += 1

        print(f"Created {edge_count} edges with connectivity factor {connectivity}")

        # Ensure the graph is connected
        if not nx.is_connected(self.graph):
            print("Warning: Graph is not connected. Adding minimal connections...")
            self._ensure_connectivity()

        self.topology_type = "MESH"
        return self.graph

    def create_ring_topology(self, num_nodes: int = 8) -> nx.Graph:
        """
        Create a ring topology

        Args:
            num_nodes: Number of nodes in the ring

        Returns:
            NetworkX Graph object
        """
        print(f"Creating ring topology with {num_nodes} nodes...")

        # Clear existing graph
        self.graph.clear()
        self.nodes.clear()
        self.links.clear()

        # Create nodes in a circular pattern
        for i in range(num_nodes):
            node_id = f"N{i+1}"
            node_type = "ROADM"  # Ring topology typically uses ROADM
            angle = 2 * math.pi * i / num_nodes

            # Create circular geographic positions
            lat = 40.0 + 5.0 * math.cos(angle)  # Center around 40°N
            lon = -100.0 + 10.0 * math.sin(angle)  # Center around 100°W
            location = (lat, lon)
            capacity = 80

            node = Node(node_id, node_type, location, capacity)
            self.nodes[node_id] = node

            # Add to NetworkX graph
            self.graph.add_node(node_id, **{
                'node_type': node_type,
                'latitude': lat,
                'longitude': lon,
                'capacity': capacity
            })

        # Create ring connections
        for i in range(num_nodes):
            node1 = f"N{i+1}"
            node2 = f"N{(i+1)%num_nodes + 1}"

            lat1, lon1 = self.nodes[node1].location
            lat2, lon2 = self.nodes[node2].location
            distance = self._calculate_distance(lat1, lon1, lat2, lon2)

            link_id = f"L{i+1:03d}"
            fiber_type = "G.652"
            link_capacity = 4

            link = Link(link_id, node1, node2, distance, fiber_type, link_capacity)
            self.links[link_id] = link

            # Add edge to NetworkX graph
            self.graph.add_edge(node1, node2, **{
                'link_id': link_id,
                'distance': distance,
                'fiber_type': fiber_type,
                'capacity': link_capacity
            })

        self.topology_type = "RING"
        return self.graph

    def create_star_topology(self, num_nodes: int = 9) -> nx.Graph:
        """
        Create a star topology with central hub

        Args:
            num_nodes: Total number of nodes (including hub)

        Returns:
            NetworkX Graph object
        """
        print(f"Creating star topology with {num_nodes} nodes...")

        # Clear existing graph
        self.graph.clear()
        self.nodes.clear()
        self.links.clear()

        # Create central hub
        hub_id = "HUB"
        hub_node = Node(hub_id, "OXC", (40.0, -100.0), 96)
        self.nodes[hub_id] = hub_node

        self.graph.add_node(hub_id, **{
            'node_type': "OXC",
            'latitude': 40.0,
            'longitude': -100.0,
            'capacity': 96
        })

        # Create spoke nodes
        for i in range(num_nodes - 1):
            node_id = f"N{i+1}"
            node_type = random.choice(["OADM", "ROADM"])

            # Create positions around the hub
            angle = 2 * math.pi * i / (num_nodes - 1)
            lat = 40.0 + 8.0 * math.cos(angle)
            lon = -100.0 + 12.0 * math.sin(angle)
            location = (lat, lon)
            capacity = random.choice([40, 80])

            node = Node(node_id, node_type, location, capacity)
            self.nodes[node_id] = node

            # Add to NetworkX graph
            self.graph.add_node(node_id, **{
                'node_type': node_type,
                'latitude': lat,
                'longitude': lon,
                'capacity': capacity
            })

            # Connect to hub
            distance = self._calculate_distance(40.0, -100.0, lat, lon)
            link_id = f"L{i+1:03d}"
            fiber_type = "G.655"
            link_capacity = random.choice([2, 4])

            link = Link(link_id, hub_id, node_id, distance, fiber_type, link_capacity)
            self.links[link_id] = link

            # Add edge to NetworkX graph
            self.graph.add_edge(hub_id, node_id, **{
                'link_id': link_id,
                'distance': distance,
                'fiber_type': fiber_type,
                'capacity': link_capacity
            })

        self.topology_type = "STAR"
        return self.graph

    def _generate_random_positions(self, num_nodes: int) -> List[Tuple[float, float]]:
        """Generate random geographic positions within a reasonable range"""
        positions = []

        # Define a bounding box (roughly continental US)
        min_lat, max_lat = 25.0, 49.0
        min_lon, max_lon = -125.0, -66.0

        for _ in range(num_nodes):
            lat = random.uniform(min_lat, max_lat)
            lon = random.uniform(min_lon, max_lon)
            positions.append((lat, lon))

        return positions

    def _calculate_distance(self, lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        """
        Calculate distance between two geographic coordinates using Haversine formula

        Args:
            lat1, lon1: Latitude and longitude of point 1
            lat2, lon2: Latitude and longitude of point 2

        Returns:
            Distance in kilometers
        """
        # Convert to radians
        lat1, lon1, lat2, lon2 = map(math.radians, [lat1, lon1, lat2, lon2])

        # Haversine formula
        dlat = lat2 - lat1
        dlon = lon2 - lon1
        a = math.sin(dlat/2)**2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon/2)**2
        c = 2 * math.asin(math.sqrt(a))

        # Earth's radius in kilometers
        r = 6371
        distance = c * r

        return round(distance, 2)

    def _ensure_connectivity(self):
        """Ensure the graph is connected by adding minimal connections"""
        components = list(nx.connected_components(self.graph))

        while len(components) > 1:
            # Connect the two largest components
            comp1 = max(components, key=len)
            components.remove(comp1)
            comp2 = max(components, key=len)
            components.remove(comp2)

            # Find closest nodes between components
            min_distance = float('inf')
            best_pair = None

            for node1 in comp1:
                for node2 in comp2:
                    lat1, lon1 = self.nodes[node1].location
                    lat2, lon2 = self.nodes[node2].location
                    distance = self._calculate_distance(lat1, lon1, lat2, lon2)

                    if distance < min_distance:
                        min_distance = distance
                        best_pair = (node1, node2)

            # Add connection between closest nodes
            if best_pair:
                node1, node2 = best_pair
                lat1, lon1 = self.nodes[node1].location
                lat2, lon2 = self.nodes[node2].location
                distance = self._calculate_distance(lat1, lon1, lat2, lon2)

                link_id = f"L{len(self.links)+1:03d}"
                fiber_type = "G.652"
                link_capacity = 2

                link = Link(link_id, node1, node2, distance, fiber_type, link_capacity)
                self.links[link_id] = link

                self.graph.add_edge(node1, node2, **{
                    'link_id': link_id,
                    'distance': distance,
                    'fiber_type': fiber_type,
                    'capacity': link_capacity
                })

            # Recalculate components
            components = list(nx.connected_components(self.graph))

    def get_all_edges(self) -> List[Tuple[str, str]]:
        """Get all edges in the graph"""
        return list(self.graph.edges())

    def get_edge_weight(self, edge: Tuple[str, str]) -> float:
        """Get the weight (distance) of an edge"""
        if self.graph.has_edge(edge[0], edge[1]):
            return self.graph[edge[0]][edge[1]].get('distance', 1.0)
        return float('inf')

    def get_edge_info(self, edge: Tuple[str, str]) -> Dict[str, Any]:
        """Get detailed information about an edge"""
        if self.graph.has_edge(edge[0], edge[1]):
            return self.graph[edge[0]][edge[1]]
        return {}

    def get_node_info(self, node_id: str) -> Dict[str, Any]:
        """Get detailed information about a node"""
        if node_id in self.graph.nodes:
            return self.graph.nodes[node_id]
        return {}

    def get_network_statistics(self) -> Dict[str, Any]:
        """Get network topology statistics"""
        return {
            "topology_type": self.topology_type,
            "num_nodes": self.graph.number_of_nodes(),
            "num_edges": self.graph.number_of_edges(),
            "is_connected": nx.is_connected(self.graph),
            "average_degree": sum(dict(self.graph.degree()).values()) / self.graph.number_of_nodes() if self.graph.number_of_nodes() > 0 else 0,
            "diameter": nx.diameter(self.graph) if nx.is_connected(self.graph) else "N/A",
            "average_path_length": nx.average_shortest_path_length(self.graph) if nx.is_connected(self.graph) else "N/A",
            "total_fiber_length": sum(self.graph[edge[0]][edge[1]].get('distance', 0) for edge in self.graph.edges())
        }

    def find_shortest_path(self, source: str, target: str) -> List[str]:
        """Find shortest path between two nodes"""
        try:
            return nx.shortest_path(self.graph, source=source, target=target)
        except nx.NetworkXNoPath:
            return []

    def validate_edge(self, edge: Tuple[str, str]) -> bool:
        """Validate if an edge exists in the network"""
        return self.graph.has_edge(edge[0], edge[1])

    def __str__(self) -> str:
        return f"NetworkGraph: {self.graph.number_of_nodes()} nodes, {self.graph.number_of_edges()} edges, {self.topology_type} topology"