"""
Causal Graph - DAG over network elements for intervention-based generation.
Nodes are physical/logical network elements (links, devices, services);
directed edges express "a fault on the source can propagate to the target".
Inspired by PyRCA/CIRCA: faults are interventions on DAG nodes.
"""

import networkx as nx
from typing import Dict, List, Tuple, Optional, Any


class CausalGraphBuilder:
    """
    Builds a causal DAG from the network topology and active services.

    Node kinds:
      - link:{span_id}      fiber span between two sites
      - device:{node_id}    network element (OTN site / board level)
      - service:{service_id} business path

    Edges (fault propagation direction):
      - device -> link       device hosts the span endpoint
      - link -> service      service path traverses the span
      - device -> service    service path traverses the device
    """

    def __init__(self, network_graph_wrapper=None):
        """
        Initialize the builder.

        Args:
            network_graph_wrapper: NetworkGraph instance for span lookup
        """
        self.network_graph_wrapper = network_graph_wrapper

    def build(self, nx_graph: nx.Graph, service_manager) -> nx.DiGraph:
        """
        Build the causal DAG for the current network state.

        Args:
            nx_graph: Topology graph (nodes = site ids, edges = fiber links)
            service_manager: ServiceManager with active services

        Returns:
            Directed acyclic graph of network elements
        """
        dag = nx.DiGraph()

        # Device nodes
        for node_id in nx_graph.nodes():
            dag.add_node(f"device:{node_id}", kind="device", ref=node_id)

        # Link nodes + device -> link edges
        for edge in nx_graph.edges():
            link_id = self._link_id(edge)
            dag.add_node(link_id, kind="link", ref=edge)
            dag.add_edge(f"device:{edge[0]}", link_id, relation="hosts")
            dag.add_edge(f"device:{edge[1]}", link_id, relation="hosts")

        # Service nodes + propagation edges
        for service in service_manager.get_all_services():
            service_nid = f"service:{service.service_id}"
            dag.add_node(service_nid, kind="service", ref=service.service_id)

            path = list(service.path_sequence)
            for node_id in path:
                if f"device:{node_id}" in dag:
                    dag.add_edge(f"device:{node_id}", service_nid,
                                 relation="traverses")
            for i in range(len(path) - 1):
                link_id = self._link_id((path[i], path[i + 1]))
                if link_id in dag:
                    dag.add_edge(link_id, service_nid, relation="traverses")

        return dag

    def _link_id(self, edge: Tuple[str, str]) -> str:
        """Stable link node id: prefer span id, fall back to edge tuple."""
        if self.network_graph_wrapper:
            span = self.network_graph_wrapper.get_span_for_edge(edge)
            if span:
                return f"link:{span.span_id}"
        return f"link:{edge[0]}-{edge[1]}"

    @staticmethod
    def intervention_targets(dag: nx.DiGraph,
                             kind: Optional[str] = None) -> List[str]:
        """
        List intervenable node ids, optionally filtered by kind.

        Args:
            dag: Causal DAG from build()
            kind: "device" | "link" | "service" | None (all)

        Returns:
            List of DAG node ids
        """
        return [n for n, attrs in dag.nodes(data=True)
                if kind is None or attrs.get("kind") == kind]

    @staticmethod
    def blast_radius(dag: nx.DiGraph, node_id: str) -> List[str]:
        """
        All nodes reachable from the intervention node (potential impact set).

        Args:
            dag: Causal DAG
            node_id: Intervention node id

        Returns:
            Reachable node ids (excluding the node itself)
        """
        if node_id not in dag:
            return []
        return list(nx.descendants(dag, node_id))
