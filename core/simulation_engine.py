"""
OTN Fault Simulation Engine - Main Interface
Provides the primary interface for running the 20 fault scenarios
"""

import random
import networkx as nx
import time
from typing import Dict, List, Tuple, Optional, Any
from dataclasses import dataclass

from .enhanced_propagator import EnhancedAlarmPropagator, EnhancedAlarmEvent, FaultScenario
from .service_manager import ServiceManager
from .network_graph import NetworkGraph
from .physical_twin import SCENARIO_IMPAIRMENTS


@dataclass
class SimulationRequest:
    """Represents a simulation request"""
    scenario_id: str
    target_node: Optional[str] = None
    target_edge: Optional[Tuple[str, str]] = None
    network_graph: Optional[nx.Graph] = None
    service_count: int = 5
    path_type: str = "long"  # "long" or "short"
    custom_parameters: Dict[str, Any] = None
    # Fault strength multiplier (physical scenarios: scales the dB impairment)
    intensity: float = 1.0
    # Impairments from earlier interventions in the same step (cumulative state)
    prior_impairments: Optional[List[Dict[str, Any]]] = None


@dataclass
class SimulationResult:
    """Represents the result of a simulation"""
    scenario_id: str
    scenario_name: str
    execution_time: float
    generated_alarms: List[EnhancedAlarmEvent]
    affected_services: int
    affected_nodes: int
    statistics: Dict[str, Any]
    success: bool
    error_message: Optional[str] = None
    # Actual fault injection point (ground truth for the dataset)
    target_node: Optional[str] = None
    target_edge: Optional[Tuple[str, str]] = None
    # Physical-twin state snapshot under this request's cumulative impairments
    # (None when no twin is attached or the scenario is non-physical)
    physical_state: Optional[Dict[str, Any]] = None


class OTNSimulationEngine:
    """Main OTN Fault Simulation Engine"""

    def __init__(self, rng: Optional[random.Random] = None):
        """Initialize the simulation engine

        rng: injectable randomness source; None falls back to the global
        ``random`` module (legacy behavior). The same source is shared with
        the propagator; use set_rng() to swap both after construction.
        """
        self.rng = rng if rng is not None else random
        self.service_manager = ServiceManager(rng=self.rng)
        self.network_graph = NetworkGraph()
        self.propagator = EnhancedAlarmPropagator(network_graph_wrapper=self.network_graph,
                                                  rng=self.rng)
        self.current_network: Optional[nx.Graph] = None
        # Optional physical twin; when set, physical scenarios derive alarms
        # from measured link state (fault -> state -> alarm) instead of templates
        self.physical_twin = None

    def set_rng(self, rng: random.Random) -> None:
        """Swap the randomness source for the engine and its propagator.

        Callers that derive per-episode/per-step seeds use this to make the
        reproduction chain explicit instead of reseeding the global RNG.
        """
        self.rng = rng
        self.propagator.rng = rng

    def set_physical_twin(self, twin) -> None:
        """Attach (or detach, with None) the PhysicalTwin for the current topology."""
        self.physical_twin = twin

    def load_topology(self, network_graph: NetworkGraph,
                      service_manager: ServiceManager,
                      graph: Optional[nx.Graph] = None) -> None:
        """
        Assemble the engine from externally-built topology objects (UI manual
        mode / custom builders). Sets every internal reference consistently —
        callers must use this instead of rewiring engine internals field by
        field (a missed field silently degrades location enrichment).
        """
        self.network_graph = network_graph
        self.propagator.network_graph_wrapper = network_graph
        self.current_network = graph if graph is not None else network_graph.graph
        self.service_manager = service_manager

    def _resolve_physical_target(self, spec: Dict[str, Any],
                                 target_node: Optional[str],
                                 target_edge: Optional[Tuple[str, str]],
                                 network: nx.Graph
                                 ) -> Tuple[Optional[str], Optional[Tuple[str, str]]]:
        """
        Resolve the injection point for a physical scenario so the twin and
        the propagator see the same target. Fills whichever side is missing
        (node -> an incident edge, edge -> an endpoint node); falls back to a
        random choice based on the impairment kind. Logical scenarios
        (kind "none") pass through unchanged.
        """
        if spec["kind"] == "none":
            return target_node, tuple(target_edge) if target_edge else None

        edges = [tuple(e) for e in network.edges()]
        nodes = list(network.nodes())

        node = target_node
        edge = tuple(target_edge) if target_edge else None
        if edge and edge not in edges and (edge[1], edge[0]) in edges:
            edge = (edge[1], edge[0])
        if edge is not None and edge not in edges:
            edge = None
        if node is None and edge is not None:
            node = edge[0]
        if edge is None and node is not None:
            incident = [e for e in edges if node in e]
            edge = incident[0] if incident else None
        if node is None and edge is None:
            if spec["kind"] in ("link_loss", "link_cut"):
                edge = self.rng.choice(edges) if edges else None
                node = edge[0] if edge else None
            else:
                node = self.rng.choice(nodes) if nodes else None
                incident = [e for e in edges if node in e] if node else []
                edge = incident[0] if incident else None
        return node, edge

    def initialize_network(self, topology_type: str, node_count: int,
                          connectivity_factor: float = 0.3,
                          rng: Optional[random.Random] = None) -> bool:
        """
        Initialize the network topology

        Args:
            topology_type: "MESH", "RING", or "STAR"
            node_count: Number of nodes in the network
            connectivity_factor: For MESH topology (0.1-0.8)
            rng: Per-call randomness override; None uses the engine's rng

        Returns:
            True if successful, False otherwise
        """
        r = rng if rng is not None else self.rng
        try:
            if topology_type == "MESH":
                self.current_network = self.network_graph.create_random_mesh_topology(
                    node_count, connectivity_factor, rng=r
                )
            elif topology_type == "RING":
                self.current_network = self.network_graph.create_ring_topology(node_count, rng=r)
            elif topology_type == "STAR":
                self.current_network = self.network_graph.create_star_topology(node_count, rng=r)
            elif topology_type == "LINEAR":
                self.current_network = self.network_graph.create_linear_topology(node_count, rng=r)
            else:
                print(f"Error: Unknown topology type {topology_type}")
                return False

            print(f"Network initialized: {topology_type} with {node_count} nodes")
            print(f"Edges: {self.current_network.number_of_edges()}")
            return True

        except Exception as e:
            print(f"Error initializing network: {e}")
            return False

    def create_services(self, service_count: int, path_type: str = "long") -> int:
        """
        Create services in the network

        Args:
            service_count: Number of services to create
            path_type: "long" or "short" path preference

        Returns:
            Number of services created
        """
        if not self.current_network:
            print("Error: Network not initialized")
            return 0

        self.service_manager.clear_all_services()
        created_count = 0

        for i in range(service_count):
            long_path = (path_type == "long")
            service = self.service_manager.create_random_service(
                self.current_network, long_path=long_path, rng=self.rng
            )
            if service:
                created_count += 1
                print(f"Created service {service.service_id}: {service.path_sequence}")

        print(f"Successfully created {created_count} services")
        return created_count

    def execute_simulation(self, request: SimulationRequest) -> SimulationResult:
        """
        Execute a fault simulation scenario

        Args:
            request: SimulationRequest containing scenario details

        Returns:
            SimulationResult with alarms and statistics
        """
        start_time = time.time()

        try:
            print(f"\n{'='*60}")
            print(f"EXECUTING SIMULATION: {request.scenario_id}")
            print(f"{'='*60}")

            # Validate scenario
            if request.scenario_id not in self.propagator.active_scenarios:
                return SimulationResult(
                    scenario_id=request.scenario_id,
                    scenario_name="Unknown",
                    execution_time=time.time() - start_time,
                    generated_alarms=[],
                    affected_services=0,
                    affected_nodes=0,
                    statistics={},
                    success=False,
                    error_message=f"Unknown scenario ID: {request.scenario_id}"
                )

            # Use provided network or current network
            network = request.network_graph or self.current_network
            if not network:
                return SimulationResult(
                    scenario_id=request.scenario_id,
                    scenario_name="Unknown",
                    execution_time=time.time() - start_time,
                    generated_alarms=[],
                    affected_services=0,
                    affected_nodes=0,
                    statistics={},
                    success=False,
                    error_message="No network available for simulation"
                )

            # Create services if needed
            if request.service_count > 0 and not self.service_manager.get_all_services():
                self.create_services(request.service_count, request.path_type)

            # Get scenario info
            scenario = self.propagator.active_scenarios[request.scenario_id]

            # Phase 3: physical scenarios derive alarms from measured link
            # state (fault -> state -> alarm). The engine computes the twin
            # state under cumulative impairments and hands the propagator a
            # physical context; without a twin, templates replay as before.
            physical_context = None
            physical_state = None
            target_node, target_edge = request.target_node, request.target_edge
            if (self.physical_twin is not None
                    and request.scenario_id in SCENARIO_IMPAIRMENTS):
                spec = SCENARIO_IMPAIRMENTS[request.scenario_id]
                target_node, target_edge = self._resolve_physical_target(
                    spec, target_node, target_edge, network
                )
                impairments = list(request.prior_impairments or [])
                impairments.append({
                    "scenario_id": request.scenario_id,
                    "target_node": target_node,
                    "target_edge": target_edge,
                    "intensity": request.intensity,
                })
                physical_state = self.physical_twin.compute_state(impairments)
                physical_context = self.physical_twin.extract_context(
                    physical_state, request.scenario_id, target_node, target_edge
                )
                if not physical_context:
                    physical_context = None
                elif physical_context.get("representative_edge"):
                    # node_tx faults (e.g. S03/S06) surface on the worst
                    # affected incident link for propagation purposes
                    target_edge = physical_context["representative_edge"]

            # Execute the scenario
            generated_alarms = self.propagator.simulate_scenario(
                request.scenario_id, network, self.service_manager,
                target_node, target_edge, physical_context=physical_context
            )

            # Calculate statistics
            execution_time = time.time() - start_time
            affected_services = len(set(alarm.service_id for alarm in generated_alarms if alarm.service_id))
            affected_nodes = len(set(alarm.node_id for alarm in generated_alarms))
            statistics = self.propagator.get_alarm_statistics(generated_alarms)

            print(f"\n{'='*60}")
            print(f"SIMULATION COMPLETED: {request.scenario_id}")
            print(f"Execution Time: {execution_time:.2f} seconds")
            print(f"Generated Alarms: {len(generated_alarms)}")
            print(f"Affected Services: {affected_services}")
            print(f"Affected Nodes: {affected_nodes}")
            print(f"{'='*60}\n")

            return SimulationResult(
                scenario_id=request.scenario_id,
                scenario_name=scenario.name,
                execution_time=execution_time,
                generated_alarms=generated_alarms,
                affected_services=affected_services,
                affected_nodes=affected_nodes,
                statistics=statistics,
                success=True,
                target_node=self.propagator.last_injection.get("target_node"),
                target_edge=self.propagator.last_injection.get("target_edge"),
                physical_state=physical_state
            )

        except Exception as e:
            print(f"Error executing simulation: {e}")
            return SimulationResult(
                scenario_id=request.scenario_id,
                scenario_name="Error",
                execution_time=time.time() - start_time,
                generated_alarms=[],
                affected_services=0,
                affected_nodes=0,
                statistics={},
                success=False,
                error_message=str(e)
            )

    def list_all_scenarios(self) -> List[Dict[str, Any]]:
        """Get information about all available scenarios"""
        return self.propagator.get_scenario_list()

