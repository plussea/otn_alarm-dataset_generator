"""
Service Management Module for OTN Alarm Simulation System
Manages Business Path (Service) creation and lifecycle
"""

import networkx as nx
import random
import zlib
from typing import List, Tuple, Optional, Dict, Any


def _stable_hash(value: str) -> int:
    """Deterministic hash (built-in hash() is randomized per process)."""
    return zlib.crc32(str(value).encode("utf-8"))


class ServicePath:
    """Represents a Business Path in the OTN network"""

    def __init__(self, service_id: str, path_sequence: List[str], source: str, target: str,
                 assigned_wavelength: Optional[str] = None,
                 odu4_container_index: Optional[int] = None):
        """
        Initialize a ServicePath

        Args:
            service_id: Unique identifier for the service
            path_sequence: Ordered list of nodes representing the path
            source: Source node ID
            target: Target node ID
            assigned_wavelength: Assigned DWDM channel (e.g., "Ch5")
            odu4_container_index: Assigned ODU4 container index (e.g., 1)
        """
        self.service_id = service_id
        self.path_sequence = path_sequence
        self.source = source
        self.target = target
        self.status = "ACTIVE"  # ACTIVE, FAILED, DEGRADED
        self.creation_time = None
        self.assigned_wavelength = assigned_wavelength
        self.odu4_container_index = odu4_container_index

    def get_edges(self) -> List[Tuple[str, str]]:
        """
        Get all edges in this service path

        Returns:
            List of (node1, node2) tuples representing edges
        """
        edges = []
        for i in range(len(self.path_sequence) - 1):
            edges.append((self.path_sequence[i], self.path_sequence[i + 1]))
        return edges

    def contains_edge(self, edge: Tuple[str, str]) -> bool:
        """
        Check if this service path contains a specific edge

        Args:
            edge: Tuple of (node1, node2) representing the edge

        Returns:
            True if edge exists in path, False otherwise
        """
        # Check both directions since NetworkX edges are undirected
        edge_reversed = (edge[1], edge[0])
        return edge in self.get_edges() or edge_reversed in self.get_edges()

    def get_upstream_slice(self, failure_node: str) -> List[str]:
        """
        Get upstream nodes before the failure point

        Args:
            failure_node: Node where failure occurs

        Returns:
            List of nodes upstream of the failure
        """
        if failure_node not in self.path_sequence:
            return []

        failure_index = self.path_sequence.index(failure_node)
        return self.path_sequence[:failure_index]

    def get_downstream_slice(self, failure_node: str) -> List[str]:
        """
        Get downstream nodes after the failure point

        Args:
            failure_node: Node where failure occurs

        Returns:
            List of nodes downstream of the failure
        """
        if failure_node not in self.path_sequence:
            return []

        failure_index = self.path_sequence.index(failure_node)
        return self.path_sequence[failure_index + 1:]

    def get_failure_point(self, failed_edge: Tuple[str, str]) -> Optional[str]:
        """
        Determine the failure point for a given failed edge

        Args:
            failed_edge: Tuple of (node1, node2) representing failed edge

        Returns:
            Node where LOS should be detected (typically the downstream node)
        """
        # Find the edge in our path sequence
        for i in range(len(self.path_sequence) - 1):
            current_edge = (self.path_sequence[i], self.path_sequence[i + 1])
            reverse_edge = (self.path_sequence[i + 1], self.path_sequence[i])

            if failed_edge == current_edge or failed_edge == reverse_edge:
                # Return the downstream node (path direction)
                return self.path_sequence[i + 1]

        return None

    def get_wavelength_location_for_node(self, node_id: str, ne) -> Optional[str]:
        """
        Return location string for this service's wavelength at a given node.
        Format: 0-subrack-slot-board-1(OUT11/OUT12)-Ch5
        """
        if not self.assigned_wavelength:
            return None
        # Deterministic slot based on service hash for consistency
        slot = ((_stable_hash(self.service_id) % 16) + 1)
        board = ne.shelves[0]["slots"].get(slot, {}).get("board_type", "TNK3SLO1")
        port = "1"
        sub_ports = ["OUT1/OUT2", "OUT11/OUT12", "IN1/IN2", "LINE1/LINE2"]
        sub_port = sub_ports[(_stable_hash(self.service_id) // 2) % len(sub_ports)]
        layer = self.assigned_wavelength  # e.g. "Ch5"
        return ne.format_location(
            shelf=0, slot=slot, board=board, port=port,
            sub_port=sub_port, layer=layer
        )

    def get_oduk_location_for_node(self, node_id: str, ne) -> Optional[str]:
        """
        Return ODUk container location.
        Format: 0-subrack-slot-board-1(OUT11/OUT12)-ODU4:1
        """
        if self.odu4_container_index is None:
            return None
        slot = ((_stable_hash(self.service_id) % 16) + 1)
        board = ne.shelves[0]["slots"].get(slot, {}).get("board_type", "TNK3SLO1")
        port = "1"
        sub_ports = ["OUT1/OUT2", "OUT11/OUT12", "IN1/IN2", "LINE1/LINE2"]
        sub_port = sub_ports[(_stable_hash(self.service_id) // 3) % len(sub_ports)]
        layer = f"ODU4:{self.odu4_container_index}"
        return ne.format_location(
            shelf=0, slot=slot, board=board, port=port,
            sub_port=sub_port, layer=layer
        )

    def __str__(self) -> str:
        return f"Service {self.service_id}: {' -> '.join(self.path_sequence)}"


class ServiceManager:
    """Manages multiple ServicePath objects in the OTN network"""

    def __init__(self, rng: Optional[random.Random] = None):
        """Initialize ServiceManager

        rng: injectable randomness source; None falls back to the global
        ``random`` module (legacy behavior).
        """
        self.services: Dict[str, ServicePath] = {}
        self.next_service_id = 1
        self.wavelength_usage: Dict[Tuple[str, str, str], str] = {}
        self.odu4_usage: Dict[Tuple[str, str, int], int] = {}
        self.rng = rng if rng is not None else random

    def create_random_service(self, graph: nx.Graph, long_path: bool = True,
                              rng: Optional[random.Random] = None) -> Optional[ServicePath]:
        """
        Create a random service path in the network

        Args:
            graph: Network topology graph
            long_path: Whether to create a long path (70-80% of network nodes)
            rng: Per-call randomness override; None uses self.rng

        Returns:
            ServicePath object if successful, None otherwise
        """
        if graph.number_of_nodes() < 2:
            return None

        r = rng if rng is not None else self.rng

        # Get list of all nodes
        nodes = list(graph.nodes())

        if long_path and graph.number_of_nodes() >= 5:
            return self._create_long_service_path(graph, nodes, r)
        else:
            return self._create_short_service_path(graph, nodes, r)

    def _assign_wavelength(self, path_sequence: List[str]) -> Optional[str]:
        """First-Fit wavelength assignment."""
        edges = [(path_sequence[i], path_sequence[i + 1])
                 for i in range(len(path_sequence) - 1)]
        for ch in range(1, 41):
            wavelength = f"Ch{ch}"
            available = all(
                self.wavelength_usage.get((u, v, wavelength)) is None
                and self.wavelength_usage.get((v, u, wavelength)) is None
                for u, v in edges
            )
            if available:
                for u, v in edges:
                    self.wavelength_usage[(u, v, wavelength)] = wavelength
                return wavelength
        return None

    def _assign_odu4_container(self, path_sequence: List[str]) -> Optional[int]:
        """First-Fit ODU4 container assignment."""
        edges = [(path_sequence[i], path_sequence[i + 1])
                 for i in range(len(path_sequence) - 1)]
        for idx in range(1, 5):
            available = all(
                self.odu4_usage.get((u, v, idx)) is None
                and self.odu4_usage.get((v, u, idx)) is None
                for u, v in edges
            )
            if available:
                for u, v in edges:
                    self.odu4_usage[(u, v, idx)] = idx
                return idx
        return None

    def _create_short_service_path(self, graph: nx.Graph, nodes: List[str],
                                   rng) -> Optional[ServicePath]:
        """Create a short service path (original behavior)"""
        # Randomly select source and target nodes
        source, target = rng.sample(nodes, 2)

        try:
            # Use NetworkX shortest_path to generate path sequence
            path_sequence = nx.shortest_path(graph, source=source, target=target)

            # Create service ID
            service_id = f"SVC_{self.next_service_id:04d}"
            self.next_service_id += 1

            assigned_wavelength = self._assign_wavelength(path_sequence)
            odu4_container = self._assign_odu4_container(path_sequence)

            # Create ServicePath object
            service = ServicePath(
                service_id, path_sequence, source, target,
                assigned_wavelength=assigned_wavelength,
                odu4_container_index=odu4_container
            )

            # Store the service
            self.services[service_id] = service

            return service

        except nx.NetworkXNoPath:
            # No path exists between selected nodes
            return None
        except Exception as e:
            print(f"Error creating service: {e}")
            return None

    def _create_long_service_path(self, graph: nx.Graph, nodes: List[str],
                                  rng) -> Optional[ServicePath]:
        """
        Create a long service path that covers 70-80% of network nodes

        Args:
            graph: Network topology graph
            nodes: List of all nodes in the network
            rng: Randomness source (random.Random instance)

        Returns:
            ServicePath object if successful, None otherwise
        """
        total_nodes = len(nodes)
        min_path_length = max(5, int(total_nodes * 0.7))  # At least 5 nodes or 70% of network
        max_path_length = max(5, int(total_nodes * 0.8))  # At most 80% of network

        # Randomly select path length within the desired range
        target_length = rng.randint(min_path_length, max_path_length)
        target_length = min(target_length, total_nodes)  # Ensure we don't exceed total nodes

        try:
            # Create a long path by visiting multiple nodes
            path_sequence = self._generate_long_path(graph, nodes, target_length, rng)

            if len(path_sequence) < 2:
                return None

            source = path_sequence[0]
            target = path_sequence[-1]

            # Create service ID
            service_id = f"SVC_{self.next_service_id:04d}"
            self.next_service_id += 1

            assigned_wavelength = self._assign_wavelength(path_sequence)
            odu4_container = self._assign_odu4_container(path_sequence)

            # Create ServicePath object
            service = ServicePath(
                service_id, path_sequence, source, target,
                assigned_wavelength=assigned_wavelength,
                odu4_container_index=odu4_container
            )

            # Store the service
            self.services[service_id] = service

            return service

        except Exception as e:
            print(f"Error creating long service path: {e}")
            return None

    def _generate_long_path(self, graph: nx.Graph, nodes: List[str], target_length: int,
                            rng) -> List[str]:
        """
        Generate a long path that visits approximately target_length nodes

        Args:
            graph: Network topology graph
            nodes: List of all nodes
            target_length: Desired path length
            rng: Randomness source (random.Random instance)

        Returns:
            List of nodes forming the path
        """
        # Start with a random node
        current_node = rng.choice(nodes)
        path = [current_node]
        visited = {current_node}

        # Try to extend the path to reach target length
        attempts = 0
        max_attempts = target_length * 3  # Allow more attempts to find longer paths

        while len(path) < target_length and attempts < max_attempts:
            attempts += 1

            # Get neighbors of current node
            neighbors = list(graph.neighbors(current_node))

            # Filter out already visited nodes
            unvisited_neighbors = [n for n in neighbors if n not in visited]

            if unvisited_neighbors:
                # Prefer unvisited nodes to extend the path
                next_node = rng.choice(unvisited_neighbors)
            elif neighbors:
                # If all neighbors are visited, pick one randomly (might create loops)
                next_node = rng.choice(neighbors)
            else:
                # No neighbors, try to jump to a random unvisited node
                remaining_nodes = [n for n in nodes if n not in visited]
                if remaining_nodes:
                    # Try to find a path to a remaining node
                    next_node = rng.choice(remaining_nodes)
                    try:
                        # Try to find a path
                        sub_path = nx.shortest_path(graph, current_node, next_node)
                        # Add intermediate nodes (excluding current_node)
                        for node in sub_path[1:]:
                            if node not in visited and len(path) < target_length:
                                path.append(node)
                                visited.add(node)
                        current_node = next_node
                        continue
                    except nx.NetworkXNoPath:
                        continue
                else:
                    break  # All nodes visited

            # Add the next node to path
            path.append(next_node)
            visited.add(next_node)
            current_node = next_node

        # If path is still too short, try to find a longer existing path
        if len(path) < target_length // 2:
            # Try to find the longest path between any two nodes
            longest_path = []
            for _ in range(min(10, len(nodes))):  # Try up to 10 random pairs
                try:
                    node1, node2 = rng.sample(nodes, 2)
                    potential_path = nx.shortest_path(graph, node1, node2)
                    if len(potential_path) > len(longest_path):
                        longest_path = potential_path
                except nx.NetworkXNoPath:
                    continue

            if len(longest_path) > len(path):
                path = longest_path

        return path

    def get_services_using_edge(self, edge: Tuple[str, str]) -> List[ServicePath]:
        """
        Get all services that use a specific edge

        Args:
            edge: Tuple of (node1, node2) representing the edge

        Returns:
            List of ServicePath objects that contain this edge
        """
        affected_services = []
        for service in self.services.values():
            if service.contains_edge(edge):
                affected_services.append(service)
        return affected_services

    def get_service(self, service_id: str) -> Optional[ServicePath]:
        """
        Get a service by ID

        Args:
            service_id: ID of the service to retrieve

        Returns:
            ServicePath object if found, None otherwise
        """
        return self.services.get(service_id)

    def get_all_services(self) -> List[ServicePath]:
        """
        Get all services

        Returns:
            List of all ServicePath objects
        """
        return list(self.services.values())

    def delete_service(self, service_id: str) -> bool:
        """
        Delete a service

        Args:
            service_id: ID of the service to delete

        Returns:
            True if service was deleted, False if not found
        """
        if service_id in self.services:
            del self.services[service_id]
            return True
        return False

    def clear_all_services(self):
        """Clear all services"""
        self.services.clear()
        self.next_service_id = 1
        self.wavelength_usage.clear()
        self.odu4_usage.clear()

    def get_service_statistics(self) -> Dict[str, Any]:
        """
        Get statistics about services

        Returns:
            Dictionary containing service statistics
        """
        total_services = len(self.services)
        active_services = sum(1 for s in self.services.values() if s.status == "ACTIVE")

        # Calculate average path length
        if total_services > 0:
            avg_path_length = sum(len(s.path_sequence) for s in self.services.values()) / total_services
        else:
            avg_path_length = 0

        return {
            "total_services": total_services,
            "active_services": active_services,
            "average_path_length": round(avg_path_length, 2)
        }

    def __str__(self) -> str:
        return f"ServiceManager: {len(self.services)} services managed"
