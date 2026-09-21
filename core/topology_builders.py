"""
Topology builders for creating NetworkGraph + ServiceManager
from various input sources (manual state, auto-generated params).
"""

import random

import networkx as nx
from typing import Dict, Any, Optional, Tuple

from .network_graph import (
    NetworkGraph,
    Node,
    NetworkElement,
    OpticalSpan,
    OpticalFiber,
    BOARD_TYPES,
)
from .service_manager import ServicePath, ServiceManager


def get_default_rack(slot_count: int = 16) -> Dict[int, Dict[str, Any]]:
    """Return a default rack configuration with all slots initialized."""
    return {
        i: {
            "board_type": "TNK3SLO1",
            "ports": []
        }
        for i in range(1, slot_count + 1)
    }


class ManualTopologyBuilder:
    """Build NetworkGraph and ServiceManager from manual configuration state."""

    @staticmethod
    def build(state: Dict[str, Any],
              rng: Optional[random.Random] = None) -> Tuple[NetworkGraph, ServiceManager]:
        """
        Build real NetworkGraph and ServiceManager from manual configuration.

        Args:
            state: Manual configuration state dict with keys:
                   'nodes', 'spans', 'services', 'wavelength_usage', 'odu4_usage'
            rng: Injectable randomness source (used for default shelf board
                 types); None falls back to the global ``random`` module

        Returns:
            (network_graph, service_manager)
        """
        ng = NetworkGraph()
        ng.graph = nx.Graph()
        ng.nodes = {}
        ng.links = {}

        # Build nodes with NetworkElements
        for node_id, info in state["nodes"].items():
            lat = info.get("lat", 0.0)
            lon = info.get("lon", 0.0)
            node_type = info.get("node_type", "OADM")
            capacity = info.get("capacity", 40)

            real_node = Node(
                node_id=node_id,
                node_type=node_type,
                location=(lat, lon),
                capacity=capacity,
            )
            real_node.network_element = NetworkElement(ne_id=node_id)

            rack_config = info.get("rack_config", get_default_rack())
            slots = list(rack_config.keys())
            real_node.network_element.add_shelf(0, slots, BOARD_TYPES, rng=rng)

            # Overwrite slot contents to match manual config exactly
            for slot_num, slot_data in rack_config.items():
                real_node.network_element.shelves[0]["slots"][slot_num] = {
                    "board_type": slot_data.get("board_type", "TNK3SLO1"),
                    "ports": []
                }
                for port_cfg in slot_data.get("ports", []):
                    real_node.network_element.shelves[0]["slots"][slot_num]["ports"].append(
                        {
                            "port_id": port_cfg.get("port_id", "1"),
                            "port_type": port_cfg.get("port_type", "OUT"),
                            "sub_port": port_cfg.get("sub_port"),
                            "layer": port_cfg.get("layer"),
                        }
                    )

            ng.nodes[node_id] = real_node
            ng.graph.add_node(
                node_id,
                node_type=node_type,
                latitude=lat,
                longitude=lon,
                capacity=capacity,
            )

        # Build spans (OpticalSpan)
        for s in state["spans"]:
            span = OpticalSpan(
                span_id=s["span_id"],
                node1=s["node1"],
                node2=s["node2"],
                distance=s["distance"],
                capacity=s.get("capacity", 2),
                fiber_type=s.get("fiber_type", "G.652.D"),
                tx_fiber=OpticalFiber(
                    direction="TX",
                    cable_type="GYTA53-24B1.3",
                    fiber_type="G.652.D",
                    core_id=s["tx_core"],
                    length=s["distance"],
                    attenuation=s.get("attenuation", 0.22),
                    dispersion=s.get("dispersion", 17.0),
                ),
                rx_fiber=OpticalFiber(
                    direction="RX",
                    cable_type="GYTA53-24B1.3",
                    fiber_type="G.652.D",
                    core_id=s["rx_core"],
                    length=s["distance"],
                    attenuation=s.get("attenuation", 0.22),
                    dispersion=s.get("dispersion", 17.0),
                ),
            )
            ng.links[s["span_id"]] = span
            ng.graph.add_edge(
                s["node1"],
                s["node2"],
                link_id=s["span_id"],
                distance=s["distance"],
                fiber_type=s.get("fiber_type", "G.652.D"),
                capacity=s.get("capacity", 2),
            )

        # Build ServiceManager
        sm = ServiceManager()
        sm.clear_all_services()
        for svc in state["services"]:
            path_seq = svc["path_sequence"]
            service = ServicePath(
                service_id=svc["service_id"],
                path_sequence=path_seq,
                source=svc["source"],
                target=svc["target"],
                assigned_wavelength=svc.get("assigned_wavelength"),
                odu4_container_index=svc.get("odu4_container_index"),
            )
            sm.services[svc["service_id"]] = service
            # Update usage maps
            edges = [
                (path_seq[i], path_seq[i + 1])
                for i in range(len(path_seq) - 1)
            ]
            for u, v in edges:
                if svc.get("assigned_wavelength"):
                    sm.wavelength_usage[
                        (u, v, svc["assigned_wavelength"])
                    ] = svc["assigned_wavelength"]
                if svc.get("odu4_container_index") is not None:
                    sm.odu4_usage[
                        (u, v, svc["odu4_container_index"])
                    ] = svc["odu4_container_index"]

        return ng, sm


class AutoTopologyBuilder:
    """Build NetworkGraph and ServiceManager from auto-generated parameters."""

    @staticmethod
    def build(
        topology_type: str,
        node_count: int,
        connectivity_factor: float = 0.3,
        service_count: int = 5,
        path_type: str = "long",
        rng: Optional[random.Random] = None,
    ) -> Tuple[NetworkGraph, ServiceManager, nx.Graph]:
        """
        Build a random network topology with services.

        Args:
            topology_type: "MESH", "RING", or "STAR"
            node_count: Number of nodes
            connectivity_factor: For MESH only (0.1-0.8)
            service_count: Number of services to create
            path_type: "long" or "short" path preference
            rng: Injectable randomness source; None falls back to the global
                ``random`` module (legacy behavior)

        Returns:
            (network_graph, service_manager, nx_graph)
        """
        ng = NetworkGraph()
        if topology_type == "MESH":
            graph = ng.create_random_mesh_topology(node_count, connectivity_factor, rng=rng)
        elif topology_type == "RING":
            graph = ng.create_ring_topology(node_count, rng=rng)
        elif topology_type == "STAR":
            graph = ng.create_star_topology(node_count, rng=rng)
        elif topology_type == "LINEAR":
            graph = ng.create_linear_topology(node_count, rng=rng)
        else:
            raise ValueError(f"Unknown topology type: {topology_type}")

        sm = ServiceManager(rng=rng)
        sm.clear_all_services()
        for _ in range(service_count):
            sm.create_random_service(graph, long_path=(path_type == "long"))

        return ng, sm, graph
