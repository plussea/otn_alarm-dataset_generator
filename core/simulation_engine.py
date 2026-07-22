"""
OTN Fault Simulation Engine - Main Interface
Provides the primary interface for running the 20 fault scenarios
"""

import json
import networkx as nx
import time
from typing import Dict, List, Tuple, Optional, Any
from dataclasses import dataclass

from .enhanced_propagator import EnhancedAlarmPropagator, EnhancedAlarmEvent, FaultScenario
from .service_manager import ServiceManager
from .network_graph import NetworkGraph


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


class OTNSimulationEngine:
    """Main OTN Fault Simulation Engine"""

    def __init__(self):
        """Initialize the simulation engine"""
        self.service_manager = ServiceManager()
        self.network_graph = NetworkGraph()
        self.propagator = EnhancedAlarmPropagator(network_graph_wrapper=self.network_graph)
        self.current_network: Optional[nx.Graph] = None

    def initialize_network(self, topology_type: str, node_count: int,
                          connectivity_factor: float = 0.3) -> bool:
        """
        Initialize the network topology

        Args:
            topology_type: "MESH", "RING", or "STAR"
            node_count: Number of nodes in the network
            connectivity_factor: For MESH topology (0.1-0.8)

        Returns:
            True if successful, False otherwise
        """
        try:
            if topology_type == "MESH":
                self.current_network = self.network_graph.create_random_mesh_topology(
                    node_count, connectivity_factor
                )
            elif topology_type == "RING":
                self.current_network = self.network_graph.create_ring_topology(node_count)
            elif topology_type == "STAR":
                self.current_network = self.network_graph.create_star_topology(node_count)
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
                self.current_network, long_path=long_path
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

            # Execute the scenario
            generated_alarms = self.propagator.simulate_scenario(
                request.scenario_id, network, self.service_manager,
                request.target_node, request.target_edge
            )

            # Calculate statistics
            execution_time = time.time() - start_time
            affected_services = len(set(alarm.service_id for alarm in generated_alarms if alarm.service_id))
            affected_nodes = len(set(alarm.node_id for alarm in generated_alarms))
            statistics = self.propagator.get_alarm_statistics()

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
                target_edge=self.propagator.last_injection.get("target_edge")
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

    def execute_all_scenarios(self, network_graph: nx.Graph = None,
                             service_count: int = 5) -> List[SimulationResult]:
        """
        Execute all 20 scenarios

        Args:
            network_graph: Optional network graph to use
            service_count: Number of services to create

        Returns:
            List of SimulationResult objects
        """
        print(f"\n{'='*80}")
        print("EXECUTING ALL 20 FAULT SCENARIOS")
        print(f"{'='*80}")

        results = []

        # Use provided network or current network
        network = network_graph or self.current_network
        if not network:
            print("Error: No network available")
            return results

        # Create services if needed
        if service_count > 0:
            self.create_services(service_count, "long")

        # Execute each scenario
        for scenario_id in sorted(self.propagator.active_scenarios.keys()):
            request = SimulationRequest(
                scenario_id=scenario_id,
                network_graph=network,
                service_count=0  # Services already created
            )

            result = self.execute_simulation(request)
            results.append(result)

            # Small delay between scenarios
            time.sleep(0.5)

        print(f"\n{'='*80}")
        print(f"ALL SCENARIOS COMPLETED")
        print(f"Total Scenarios: {len(results)}")
        print(f"Successful: {sum(1 for r in results if r.success)}")
        print(f"Failed: {sum(1 for r in results if not r.success)}")
        print(f"Total Alarms: {sum(len(r.generated_alarms) for r in results)}")
        print(f"{'='*80}\n")

        return results

    def get_scenario_info(self, scenario_id: str) -> Optional[Dict[str, Any]]:
        """
        Get information about a specific scenario

        Args:
            scenario_id: ID of the scenario (S01-S20)

        Returns:
            Dictionary with scenario information or None if not found
        """
        if scenario_id not in self.propagator.active_scenarios:
            return None

        scenario = self.propagator.active_scenarios[scenario_id]
        return {
            "id": scenario.scenario_id,
            "name": scenario.name,
            "root_cause": scenario.root_cause,
            "primary_alarms": [alarm.value for alarm in scenario.primary_alarms],
            "derivative_alarms": [alarm.value for alarm in scenario.derivative_alarms],
            "logic_rule": scenario.logic_rule
        }

    def list_all_scenarios(self) -> List[Dict[str, Any]]:
        """Get information about all available scenarios"""
        return self.propagator.get_scenario_list()

    def export_simulation_results(self, results: List[SimulationResult],
                                 format: str = "json") -> str:
        """
        Export simulation results

        Args:
            results: List of SimulationResult objects
            format: "json" or "csv"

        Returns:
            Exported data as string
        """
        if format == "json":
            export_data = {
                "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
                "summary": {
                    "total_scenarios": len(results),
                    "successful_scenarios": sum(1 for r in results if r.success),
                    "total_alarms": sum(len(r.generated_alarms) for r in results),
                    "total_execution_time": sum(r.execution_time for r in results)
                },
                "scenarios": []
            }

            for result in results:
                scenario_data = {
                    "scenario_id": result.scenario_id,
                    "scenario_name": result.scenario_name,
                    "success": result.success,
                    "execution_time": result.execution_time,
                    "generated_alarms": len(result.generated_alarms),
                    "affected_services": result.affected_services,
                    "affected_nodes": result.affected_nodes,
                    "statistics": result.statistics,
                    "error_message": result.error_message
                }

                # Add alarm details
                if result.generated_alarms:
                    scenario_data["alarms"] = [alarm.to_dict() for alarm in result.generated_alarms]

                export_data["scenarios"].append(scenario_data)

            return json.dumps(export_data, indent=2, ensure_ascii=False)

        elif format == "csv":
            # Generate CSV data
            csv_lines = []
            csv_lines.append("scenario_id,scenario_name,success,execution_time,generated_alarms,affected_services,affected_nodes")

            for result in results:
                csv_lines.append(f"{result.scenario_id},{result.scenario_name},{result.success},"
                               f"{result.execution_time:.3f},{len(result.generated_alarms)},"
                               f"{result.affected_services},{result.affected_nodes}")

            # Add alarm details
            csv_lines.append("")
            csv_lines.append("timestamp,scenario_id,alarm_code,alarm_type,node_id,severity,cause,service_id,edge,is_primary,propagation_level")

            for result in results:
                for alarm in result.generated_alarms:
                    csv_lines.append(f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(alarm.timestamp))},"
                                   f"{result.scenario_id},{alarm.alarm_code},{alarm.alarm_type.value},"
                                   f"{alarm.node_id},{alarm.severity.value},\"{alarm.cause}\","
                                   f"{alarm.service_id or ''},{alarm.edge if alarm.edge else ''},"
                                   f"{alarm.is_primary},{alarm.propagation_level}")

            return "\n".join(csv_lines)

        else:
            raise ValueError(f"Unsupported export format: {format}")

    def reset_simulation(self):
        """Reset the simulation state"""
        self.propagator.reset_simulation()
        self.service_manager.clear_all_services()
        print("Simulation state reset")

    def get_network_status(self) -> Dict[str, Any]:
        """Get current network status"""
        if not self.current_network:
            return {"status": "No network initialized"}

        return {
            "status": "Network ready",
            "node_count": self.current_network.number_of_nodes(),
            "edge_count": self.current_network.number_of_edges(),
            "service_count": len(self.service_manager.get_all_services()),
            "active_alarms": len(self.propagator.alarm_log),
            "topology": "Unknown"  # Could be enhanced to track topology type
        }

    def get_service_paths(self) -> List[Dict[str, Any]]:
        """Get information about all service paths"""
        services = []
        for service in self.service_manager.get_all_services():
            services.append({
                "service_id": service.service_id,
                "source": service.source,
                "target": service.target,
                "path": service.path_sequence,
                "path_length": len(service.path_sequence),
                "status": service.status,
                "edges": service.get_edges()
            })
        return services


# CLI Interface for direct scenario execution
class OTNSimulationCLI:
    """Command-line interface for the OTN simulation engine"""

    def __init__(self):
        self.engine = OTNSimulationEngine()

    def run_scenario(self, scenario_id: str, topology: str = "MESH",
                     nodes: int = 8, services: int = 5):
        """Run a specific scenario"""
        print(f"Running scenario {scenario_id}...")

        # Initialize network
        if not self.engine.initialize_network(topology, nodes):
            return

        # Execute scenario
        request = SimulationRequest(
            scenario_id=scenario_id,
            service_count=services
        )

        result = self.engine.execute_simulation(request)

        # Print results
        if result.success:
            print(f"SUCCESS: Scenario {result.scenario_id} completed successfully")
            print(f"   Generated {len(result.generated_alarms)} alarms")
            print(f"   Affected {result.affected_services} services")
            print(f"   Execution time: {result.execution_time:.2f}s")
        else:
            print(f"FAILED: Scenario {result.scenario_id} failed: {result.error_message}")

        return result

    def run_all_scenarios(self, topology: str = "MESH", nodes: int = 8, services: int = 5):
        """Run all 20 scenarios"""
        print(f"Running all 20 scenarios with {nodes} nodes and {services} services...")

        # Initialize network
        if not self.engine.initialize_network(topology, nodes):
            return []

        # Execute all scenarios
        results = self.engine.execute_all_scenarios(service_count=services)

        # Print summary
        successful = sum(1 for r in results if r.success)
        total_alarms = sum(len(r.generated_alarms) for r in results)
        total_time = sum(r.execution_time for r in results)

        print(f"\nEXECUTION SUMMARY:")
        print(f"   Successful scenarios: {successful}/{len(results)}")
        print(f"   Total alarms generated: {total_alarms}")
        print(f"   Total execution time: {total_time:.2f}s")
        print(f"   Average alarms per scenario: {total_alarms/len(results):.1f}")

        return results

    def list_scenarios(self):
        """List all available scenarios"""
        scenarios = self.engine.list_all_scenarios()
        print("\nAVAILABLE SCENARIOS:")
        print(f"{'ID':<6} {'Name':<25} {'Primary Alarms':<20}")
        print("-" * 60)

        for scenario in scenarios:
            primary_str = ", ".join(scenario["primary_alarms"][:2])  # Show first 2
            if len(scenario["primary_alarms"]) > 2:
                primary_str += "..."
            print(f"{scenario['id']:<6} {scenario['name']:<25} {primary_str:<20}")


if __name__ == "__main__":
    # Example usage
    cli = OTNSimulationCLI()
    cli.list_scenarios()

    # Run a single scenario
    cli.run_scenario("S01", topology="MESH", nodes=8, services=3)

    # Run all scenarios (uncomment to test)
    # results = cli.run_all_scenarios(topology="MESH", nodes=6, services=3)