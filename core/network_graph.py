"""
Network Topology Management for OTN Alarm Simulation System
Handles network graph creation, topology generation, and pathfinding
"""

import networkx as nx
import random
import math
from typing import Dict, List, Tuple, Optional, Any
from dataclasses import dataclass, field

import sys
import os

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

BOARD_TYPES = [
    "K1UNQ2", "K1QN2", "K1SL16", "K1SL64",
    "K1EL4", "K1EL16", "TNG1SL16", "TNG1SL64",
    "TNG2SLO1", "TNG3SLO1", "TNK2SLO1", "TNK3SLO1",
    "K1OB1", "K1OB2", "K1OP1", "K1OP2"
]


@dataclass
class OpticalChannel:
    """Single DWDM channel within a fiber"""
    channel_id: str           # e.g., "Ch1"
    wavelength_nm: float      # e.g., 1528.77
    power_dbm: float = 0.0
    status: str = "ACTIVE"    # ACTIVE, FAILED

    @classmethod
    def create_standard_40ch(cls) -> List["OpticalChannel"]:
        channels = []
        for i in range(1, 41):
            wavelength = round(1528.77 + (i - 1) * 0.8, 2)
            channels.append(cls(channel_id=f"Ch{i}", wavelength_nm=wavelength))
        return channels


@dataclass
class OpticalFiber:
    """Single unidirectional fiber strand"""
    direction: str            # "TX" or "RX"
    cable_type: str = "GYTA53-24B1.3"
    fiber_type: str = "G.652.D"
    core_id: int = 1
    length: float = 100.0     # km
    attenuation: float = 0.22 # dB/km
    dispersion: float = 17.0  # ps/nm/km
    channels: List[OpticalChannel] = field(default_factory=list)
    status: str = "ACTIVE"

    def __post_init__(self):
        if not self.channels:
            self.channels = OpticalChannel.create_standard_40ch()


@dataclass
class OpticalSpan:
    """
    Bidirectional WDM span between two nodes.
    Replaces the old Link dataclass.
    """
    span_id: str
    node1: str
    node2: str
    distance: float
    capacity: int              # fiber pairs (kept for compatibility)
    fiber_type: str            # kept for compatibility ("G.652" etc.)
    tx_fiber: OpticalFiber     # node1 -> node2
    rx_fiber: OpticalFiber     # node2 -> node1

    def get_fiber_for_direction(self, source: str, target: str) -> Optional[OpticalFiber]:
        """Return the fiber strand matching source->target direction."""
        if source == self.node1 and target == self.node2:
            return self.tx_fiber
        if source == self.node2 and target == self.node1:
            return self.rx_fiber
        return None


@dataclass
class DevicePort:
    """Represents a port on a board"""
    port_id: str
    port_type: str = "LINE"   # IN, OUT, LINE, CLIENT
    sub_port: Optional[str] = None
    layer: Optional[str] = None   # e.g., "OTU", "ODU4", "OCh"

    def format_location(self, shelf: int, slot: int, board: str) -> str:
        """
        Format: shelf-subrack-slot-board-port(sub_port)-layer
        Example: 2-subrack-4-K1OB1-3(OUT13/OUT14)-ODU4:1
        """
        port_part = self.port_id
        if self.sub_port:
            port_part = f"{self.port_id}({self.sub_port})"
        if self.layer:
            return f"{shelf}-subrack-{slot}-{board}-{port_part}-{self.layer}"
        return f"{shelf}-subrack-{slot}-{board}-{port_part}"


class NetworkElement:
    """Represents the full device hierarchy inside a node."""

    def __init__(self, ne_id: str):
        self.ne_id = ne_id
        self.shelves: Dict[int, Dict[str, Any]] = {}

    def add_shelf(self, shelf_num: int, slots: List[int], board_types: List[str]):
        """Pre-populate a shelf with slot->board mapping."""
        self.shelves[shelf_num] = {
            "slots": {
                slot: {
                    "board_type": random.choice(board_types),
                    "ports": []
                }
                for slot in slots
            }
        }

    def allocate_port(self, shelf: int, slot: int, port_type: str,
                      sub_port: Optional[str] = None,
                      layer: Optional[str] = None) -> str:
        """
        Allocate a port instance on a board and return its formatted location.
        If the board doesn't exist, create a default one.
        """
        if shelf not in self.shelves:
            self.add_shelf(shelf, list(range(1, 17)), BOARD_TYPES)
        board_type = self.shelves[shelf]["slots"].get(slot, {}).get("board_type", "K1UNQ2")
        port_num = len(self.shelves[shelf]["slots"].get(slot, {}).get("ports", [])) + 1
        port_id = f"{port_num}"
        port = DevicePort(port_id=port_id, port_type=port_type,
                          sub_port=sub_port, layer=layer)
        self.shelves[shelf]["slots"].setdefault(slot, {"board_type": board_type, "ports": []})["ports"].append(port)
        return port.format_location(shelf, slot, board_type)

    @staticmethod
    def format_location(shelf: int, slot: int, board: str,
                        port: str, sub_port: Optional[str] = None,
                        layer: Optional[str] = None) -> str:
        """Static helper for manual location formatting."""
        port_part = f"{port}({sub_port})" if sub_port else port
        if layer:
            return f"{shelf}-subrack-{slot}-{board}-{port_part}-{layer}"
        return f"{shelf}-subrack-{slot}-{board}-{port_part}"


@dataclass
class Node:
    """Represents a network node (OTN site)"""
    node_id: str
    node_type: str  # OADM, OXC, ROADM, etc.
    location: Tuple[float, float]  # (latitude, longitude)
    capacity: int  # Number of wavelength channels
    network_element: Optional[NetworkElement] = None


# Backward-compatibility alias (not used internally)
Link = OpticalSpan


class NetworkGraph:
    """Manages the OTN network topology and graph operations"""

    def __init__(self):
        """Initialize NetworkGraph"""
        self.graph = nx.Graph()
        self.nodes: Dict[str, Node] = {}
        self.links: Dict[str, OpticalSpan] = {}
        self.topology_type = "MESH"

    def _init_node_ne(self, node: Node):
        """Initialize NetworkElement for a node with standard shelves."""
        node.network_element = NetworkElement(ne_id=node.node_id)
        node.network_element.add_shelf(0, list(range(1, 17)), BOARD_TYPES)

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
            self._init_node_ne(node)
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
                    span_id = f"L{edge_count+1:03d}"
                    tx_core = random.randint(1, 12)
                    rx_core = random.randint(13, 24)

                    span = OpticalSpan(
                        span_id=span_id,
                        node1=node1,
                        node2=node2,
                        distance=distance,
                        capacity=link_capacity,
                        fiber_type=fiber_type,
                        tx_fiber=OpticalFiber(
                            direction="TX",
                            cable_type="GYTA53-24B1.3",
                            fiber_type="G.652.D",
                            core_id=tx_core,
                            length=distance,
                            attenuation=0.22,
                            dispersion=17.0
                        ),
                        rx_fiber=OpticalFiber(
                            direction="RX",
                            cable_type="GYTA53-24B1.3",
                            fiber_type="G.652.D",
                            core_id=rx_core,
                            length=distance,
                            attenuation=0.22,
                            dispersion=17.0
                        )
                    )
                    self.links[span_id] = span

                    # Add edge to NetworkX graph
                    self.graph.add_edge(node1, node2, **{
                        'link_id': span_id,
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
            self._init_node_ne(node)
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

            span_id = f"L{i+1:03d}"
            fiber_type = "G.652"
            link_capacity = 4
            tx_core = 1
            rx_core = 13

            span = OpticalSpan(
                span_id=span_id,
                node1=node1,
                node2=node2,
                distance=distance,
                capacity=link_capacity,
                fiber_type=fiber_type,
                tx_fiber=OpticalFiber(
                    direction="TX",
                    cable_type="GYTA53-24B1.3",
                    fiber_type="G.652.D",
                    core_id=tx_core,
                    length=distance,
                    attenuation=0.22,
                    dispersion=17.0
                ),
                rx_fiber=OpticalFiber(
                    direction="RX",
                    cable_type="GYTA53-24B1.3",
                    fiber_type="G.652.D",
                    core_id=rx_core,
                    length=distance,
                    attenuation=0.22,
                    dispersion=17.0
                )
            )
            self.links[span_id] = span

            # Add edge to NetworkX graph
            self.graph.add_edge(node1, node2, **{
                'link_id': span_id,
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
        self._init_node_ne(hub_node)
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
            self._init_node_ne(node)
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
            span_id = f"L{i+1:03d}"
            fiber_type = "G.655"
            link_capacity = random.choice([2, 4])
            tx_core = random.randint(1, 12)
            rx_core = random.randint(13, 24)

            span = OpticalSpan(
                span_id=span_id,
                node1=hub_id,
                node2=node_id,
                distance=distance,
                capacity=link_capacity,
                fiber_type=fiber_type,
                tx_fiber=OpticalFiber(
                    direction="TX",
                    cable_type="GYTA53-24B1.3",
                    fiber_type="G.652.D",
                    core_id=tx_core,
                    length=distance,
                    attenuation=0.22,
                    dispersion=17.0
                ),
                rx_fiber=OpticalFiber(
                    direction="RX",
                    cable_type="GYTA53-24B1.3",
                    fiber_type="G.652.D",
                    core_id=rx_core,
                    length=distance,
                    attenuation=0.22,
                    dispersion=17.0
                )
            )
            self.links[span_id] = span

            # Add edge to NetworkX graph
            self.graph.add_edge(hub_id, node_id, **{
                'link_id': span_id,
                'distance': distance,
                'fiber_type': fiber_type,
                'capacity': link_capacity
            })

        self.topology_type = "STAR"
        return self.graph

    def create_linear_topology(self, num_nodes: int = 10) -> nx.Graph:
        """
        Create a linear chain topology

        Args:
            num_nodes: Number of nodes in the chain

        Returns:
            NetworkX Graph object
        """
        print(f"Creating linear topology with {num_nodes} nodes...")

        # Clear existing graph
        self.graph.clear()
        self.nodes.clear()
        self.links.clear()

        # Create random geographic positions
        positions = self._generate_random_positions(num_nodes)

        # Create nodes
        for i in range(num_nodes):
            node_id = f"N{i+1}"
            node_type = "OADM" if i in [0, num_nodes - 1] else "OLA"
            location = positions[i]
            capacity = random.choice([40, 80, 96])

            node = Node(node_id, node_type, location, capacity)
            self._init_node_ne(node)
            self.nodes[node_id] = node

            self.graph.add_node(node_id, **{
                'node_type': node_type,
                'latitude': location[0],
                'longitude': location[1],
                'capacity': capacity
            })

        # Create chain connections
        for i in range(num_nodes - 1):
            node1 = f"N{i+1}"
            node2 = f"N{i+2}"

            lat1, lon1 = self.nodes[node1].location
            lat2, lon2 = self.nodes[node2].location
            distance = self._calculate_distance(lat1, lon1, lat2, lon2)

            span_id = f"L{i+1:03d}"
            fiber_type = "G.652"
            link_capacity = 4
            tx_core = 1
            rx_core = 13

            span = OpticalSpan(
                span_id=span_id,
                node1=node1,
                node2=node2,
                distance=distance,
                capacity=link_capacity,
                fiber_type=fiber_type,
                tx_fiber=OpticalFiber(
                    direction="TX",
                    cable_type="GYTA53-24B1.3",
                    fiber_type="G.652.D",
                    core_id=tx_core,
                    length=distance,
                    attenuation=0.22,
                    dispersion=17.0
                ),
                rx_fiber=OpticalFiber(
                    direction="RX",
                    cable_type="GYTA53-24B1.3",
                    fiber_type="G.652.D",
                    core_id=rx_core,
                    length=distance,
                    attenuation=0.22,
                    dispersion=17.0
                )
            )
            self.links[span_id] = span

            self.graph.add_edge(node1, node2, **{
                'link_id': span_id,
                'distance': distance,
                'fiber_type': fiber_type,
                'capacity': link_capacity
            })

        self.topology_type = "LINEAR"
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

                span_id = f"L{len(self.links)+1:03d}"
                fiber_type = "G.652"
                link_capacity = 2
                tx_core = random.randint(1, 12)
                rx_core = random.randint(13, 24)

                span = OpticalSpan(
                    span_id=span_id,
                    node1=node1,
                    node2=node2,
                    distance=distance,
                    capacity=link_capacity,
                    fiber_type=fiber_type,
                    tx_fiber=OpticalFiber(
                        direction="TX",
                        cable_type="GYTA53-24B1.3",
                        fiber_type="G.652.D",
                        core_id=tx_core,
                        length=distance,
                        attenuation=0.22,
                        dispersion=17.0
                    ),
                    rx_fiber=OpticalFiber(
                        direction="RX",
                        cable_type="GYTA53-24B1.3",
                        fiber_type="G.652.D",
                        core_id=rx_core,
                        length=distance,
                        attenuation=0.22,
                        dispersion=17.0
                    )
                )
                self.links[span_id] = span

                self.graph.add_edge(node1, node2, **{
                    'link_id': span_id,
                    'distance': distance,
                    'fiber_type': fiber_type,
                    'capacity': link_capacity
                })

            # Recalculate components
            components = list(nx.connected_components(self.graph))

    def get_span_for_edge(self, edge: Tuple[str, str]) -> Optional[OpticalSpan]:
        """Get the OpticalSpan for a given graph edge."""
        if not self.graph.has_edge(edge[0], edge[1]):
            return None
        link_id = self.graph[edge[0]][edge[1]].get("link_id")
        return self.links.get(link_id)

    def get_node_ne(self, node_id: str) -> Optional[NetworkElement]:
        """Get the NetworkElement for a given node ID."""
        node = self.nodes.get(node_id)
        return node.network_element if node else None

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
