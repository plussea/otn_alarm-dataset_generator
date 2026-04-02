"""
Graph Visualization Module for OTN Alarm Simulation System
Handles PyVis rendering and interactive network topology visualization
"""

import networkx as nx
import pyvis
from pyvis.network import Network
import streamlit.components.v1 as components
import tempfile
import os
from typing import Dict, List, Tuple, Optional, Any
import base64

from core.enhanced_propagator import EnhancedAlarmPropagator, EnhancedAlarmType
from core.service_manager import ServiceManager


class NetworkVisualizer:
    """Handles network topology visualization using PyVis"""

    def __init__(self, width: str = "100%", height: str = "600px"):
        """
        Initialize NetworkVisualizer

        Args:
            width: Width of the visualization
            height: Height of the visualization
        """
        self.width = width
        self.height = height
        self.colors = {
            "normal": "#CCCCCC",      # Grey
            "active_service": "#2196F3",  # Blue
            "los": "#F44336",         # Red
            "ais": "#FF9800",         # Orange
            "rdi": "#FFEB3B",         # Yellow
            "osnr_warning": "#9C27B0"  # Purple
        }

    def create_network_visualization(self, graph: nx.Graph,
                                   service_manager: Optional[ServiceManager] = None,
                                   alarm_propagator: Optional[AlarmPropagator] = None,
                                   highlight_services: bool = True) -> Network:
        """
        Create an interactive network visualization

        Args:
            graph: NetworkX graph object
            service_manager: ServiceManager for service path highlighting
            alarm_propagator: AlarmPropagator for alarm state visualization
            highlight_services: Whether to highlight service paths

        Returns:
            PyVis Network object
        """
        # Create PyVis network with directed edges
        net = Network(width=self.width, height=self.height,
                     bgcolor="#FFFFFF", font_color="black",
                     notebook=False, cdn_resources='in_line',
                     directed=True)  # Set to directed graph

        # Set physics options for better layout
        net.set_options("""
        var options = {
          "physics": {
            "enabled": true,
            "barnesHut": {
              "gravitationalConstant": -8000,
              "centralGravity": 0.3,
              "springLength": 95,
              "springConstant": 0.04,
              "damping": 0.09,
              "avoidOverlap": 0.1
            },
            "maxVelocity": 50,
            "minVelocity": 0.75,
            "timestep": 0.5
          },
          "interaction": {
            "hover": true,
            "tooltipDelay": 200,
            "selectConnectedEdges": true
          },
          "layout": {
            "improvedLayout": true
          },
          "edges": {
            "arrows": {
              "to": {
                "enabled": true,
                "scaleFactor": 0.8
              }
            },
            "smooth": {
              "type": "continuous"
            }
          }
        }
        """)

        # Add nodes with styling based on alarm state
        for node_id in graph.nodes():
            node_info = graph.nodes[node_id]
            node_color = self._get_node_color(node_id, alarm_propagator)
            node_size = self._get_node_size(node_id, alarm_propagator)
            node_shape = self._get_node_shape(node_id, node_info.get('node_type', 'OADM'))

            # Create node title (tooltip)
            node_title = self._create_node_title(node_id, node_info, alarm_propagator)

            # Add node to network
            net.add_node(
                node_id,
                label=node_id,
                title=node_title,
                color=node_color,
                size=node_size,
                shape=node_shape,
                borderWidth=2,
                borderWidthSelected=3,
                font={"size": 14, "color": "black"},
                physics=True
            )

        # Add edges with styling
        edge_colors = {}
        service_edges_info = {}  # Store detailed service edge information
        if highlight_services and service_manager:
            edge_colors, service_edges_info = self._get_service_edge_info(service_manager)

        for edge in graph.edges():
            node1, node2 = edge
            edge_info = graph.get_edge_data(node1, node2)

            # Determine edge color and styling
            edge_color = edge_colors.get(edge, "#CCCCCC")
            edge_width = 1
            has_service = edge in service_edges_info

            # Highlight failed edges
            if alarm_propagator:
                edge_width = self._get_edge_width(edge, alarm_propagator)

            # Enhance width for service edges
            if has_service:
                edge_width = max(edge_width, 3)

            # Create edge title
            edge_title = self._create_edge_title(edge, edge_info)
            if has_service:
                service_info = service_edges_info[edge]
                edge_title += f"\n🛤️ Service Path: {', '.join(service_info['services'])}"

            # Add edge to network with directional properties
            net.add_edge(
                node1, node2,
                title=edge_title,
                color=edge_color,
                width=edge_width,
                font={"size": 10, "align": "middle"},
                smooth={"type": "continuous"},
                arrows={"to": {"enabled": True, "scaleFactor": 0.8}}
            )

            # For service paths, also add reverse direction for bidirectional display if needed
            if has_service:
                reverse_edge = (node2, node1)
                if reverse_edge in service_edges_info:
                    # This edge is also used in reverse direction by another service
                    reverse_service_info = service_edges_info[reverse_edge]
                    reverse_title = self._create_edge_title(reverse_edge, edge_info)
                    reverse_title += f"\n🛤️ Service Path: {', '.join(reverse_service_info['services'])}"

                    net.add_edge(
                        node2, node1,
                        title=reverse_title,
                        color=edge_color,
                        width=edge_width,
                        font={"size": 10, "align": "middle"},
                        smooth={"type": "continuous"},
                        arrows={"to": {"enabled": True, "scaleFactor": 0.8}}
                    )

        return net

    def _get_node_color(self, node_id: str, alarm_propagator: Optional[AlarmPropagator]) -> str:
        """Get node color based on alarm state"""
        if not alarm_propagator:
            return self.colors["normal"]

        node_state = alarm_propagator.node_states.get(node_id)
        if not node_state:
            return self.colors["normal"]

        # Priority: LOS > AIS > RDI > OSNR_WARNING > normal
        active_alarms = node_state.get_active_alarm_types()

        if AlarmType.OTS_LOS in active_alarms:
            return self.colors["los"]
        elif AlarmType.OCH_AIS in active_alarms:
            return self.colors["ais"]
        elif AlarmType.OCH_RDI in active_alarms:
            return self.colors["rdi"]
        elif AlarmType.OSNR_WARNING in active_alarms:
            return self.colors["osnr_warning"]
        else:
            return self.colors["normal"]

    def _get_node_size(self, node_id: str, alarm_propagator: Optional[AlarmPropagator]) -> int:
        """Get node size based on importance and alarm state"""
        base_size = 25

        if not alarm_propagator:
            return base_size

        node_state = alarm_propagator.node_states.get(node_id)
        if not node_state:
            return base_size

        # Increase size based on number of active alarms
        alarm_count = len(node_state.alarms)
        if alarm_count > 0:
            return base_size + min(alarm_count * 3, 15)

        return base_size

    def _get_node_shape(self, node_id: str, node_type: str) -> str:
        """Get node shape based on node type"""
        shape_mapping = {
            "OXC": "diamond",    # Cross-connect
            "ROADM": "dot",      # Reconfigurable Optical Add-Drop Multiplexer
            "OADM": "square",    # Optical Add-Drop Multiplexer
            "HUB": "star"        # Central hub
        }
        return shape_mapping.get(node_type, "dot")

    def _create_node_title(self, node_id: str, node_info: Dict, alarm_propagator: Optional[AlarmPropagator]) -> str:
        """Create tooltip title for node"""
        title = f"Node: {node_id}\n"
        title += f"Type: {node_info.get('node_type', 'Unknown')}\n"
        title += f"Capacity: {node_info.get('capacity', 'N/A')} channels\n"
        title += f"Location: ({node_info.get('latitude', 'N/A'):.2f}, {node_info.get('longitude', 'N/A'):.2f})\n"

        if alarm_propagator:
            node_state = alarm_propagator.node_states.get(node_id)
            if node_state and node_state.alarms:
                title += f"\nActive Alarms ({len(node_state.alarms)}):\n"
                for alarm in node_state.alarms[-5:]:  # Show last 5 alarms
                    title += f"  - {alarm.alarm_type.value}: {alarm.severity.value}\n"

        return title

    def _get_service_edge_info(self, service_manager: ServiceManager) -> Tuple[Dict[Tuple[str, str], str], Dict[Tuple[str, str], Dict]]:
        """
        Get colors and detailed information for edges that are part of active services

        Returns:
            Tuple of (edge_colors, service_edges_info)
            - edge_colors: Maps edge to color
            - service_edges_info: Maps edge to detailed service information
        """
        edge_colors = {}
        service_edges_info = {}

        for service in service_manager.get_all_services():
            if service.status == "ACTIVE":
                edge_color = self.colors["active_service"]

                # Process each edge in the service path
                path_edges = service.get_edges()
                for edge in path_edges:
                    # Add color mapping
                    edge_colors[edge] = edge_color

                    # Add detailed service information
                    if edge not in service_edges_info:
                        service_edges_info[edge] = {'services': [], 'direction': 'unknown'}

                    service_edges_info[edge]['services'].append(service.service_id)

                    # Determine direction based on path sequence
                    for j in range(len(service.path_sequence) - 1):
                        path_edge = (service.path_sequence[j], service.path_sequence[j + 1])
                        reverse_path_edge = (service.path_sequence[j + 1], service.path_sequence[j])

                        if edge == path_edge:
                            service_edges_info[edge]['direction'] = 'forward'
                            break
                        elif edge == reverse_path_edge:
                            service_edges_info[edge]['direction'] = 'backward'
                            break

        return edge_colors, service_edges_info

    def _get_edge_width(self, edge: Tuple[str, str], alarm_propagator: AlarmPropagator) -> int:
        """Get edge width based on alarm state"""
        base_width = 1

        # Check if this edge is involved in any alarms
        for alarm in alarm_propagator.alarm_log:
            if alarm.edge == edge:
                if alarm.alarm_type == AlarmType.OTS_LOS:
                    return 5  # Thick line for LOS
                else:
                    return 3  # Medium line for other alarms

        return base_width

    def _create_edge_title(self, edge: Tuple[str, str], edge_info: Dict) -> str:
        """Create tooltip title for edge"""
        node1, node2 = edge
        title = f"Link: {node1} - {node2}\n"
        title += f"Distance: {edge_info.get('distance', 'N/A')} km\n"
        title += f"Fiber Type: {edge_info.get('fiber_type', 'N/A')}\n"
        title += f"Capacity: {edge_info.get('capacity', 'N/A')} pairs\n"

        return title

    def generate_html_file(self, network: Network) -> str:
        """
        Generate HTML file for the network visualization

        Args:
            network: PyVis Network object

        Returns:
            Path to the generated HTML file
        """
        # Create temporary file with UTF-8 encoding
        temp_dir = tempfile.gettempdir()
        temp_file = os.path.join(temp_dir, "otn_network_visualization.html")

        try:
            # Generate HTML with UTF-8 encoding to avoid GBK encoding issues
            network.save_graph(temp_file, notebook=False)
        except UnicodeEncodeError:
            # If encoding fails, try to generate HTML directly
            html_content = network.generate_html(notebook=False)
            with open(temp_file, 'w', encoding='utf-8') as f:
                f.write(html_content)

        return temp_file

    def display_in_streamlit(self, network: Network) -> str:
        """
        Display the network visualization in Streamlit

        Args:
            network: PyVis Network object

        Returns:
            HTML content as string
        """
        try:
            # Generate HTML directly to avoid file encoding issues
            html_content = network.generate_html(notebook=False)
            return html_content
        except Exception:
            # Fallback to file-based approach
            html_file = self.generate_html_file(network)
            try:
                with open(html_file, 'r', encoding='utf-8') as f:
                    html_content = f.read()
                return html_content
            finally:
                # Clean up temporary file
                try:
                    os.remove(html_file)
                except:
                    pass

    def create_alarm_log_visualization(self, alarm_propagator: AlarmPropagator) -> Dict[str, Any]:
        """
        Create visualization data for alarm log

        Args:
            alarm_propagator: AlarmPropagator with alarm data

        Returns:
            Dictionary containing alarm statistics
        """
        alarm_stats = alarm_propagator.get_alarm_statistics()
        node_counts = alarm_propagator.get_node_alarm_counts()

        return {
            "statistics": alarm_stats,
            "node_counts": node_counts,
            "total_alarms": len(alarm_propagator.alarm_log),
            "affected_nodes": len(alarm_propagator.node_states)
        }

    def export_graph_image(self, network: Network, filename: str = "network_topology.png") -> bool:
        """
        Export network visualization as image (placeholder)

        Args:
            network: PyVis Network object
            filename: Output filename

        Returns:
            True if export successful, False otherwise
        """
        # Note: PyVis doesn't directly support image export
        # This is a placeholder for future implementation
        # Users can manually save the image from the browser
        return False

    def create_service_path_visualization(self, service_manager: ServiceManager,
                                        graph: nx.Graph) -> Network:
        """
        Create visualization focused on service paths

        Args:
            service_manager: ServiceManager with service data
            graph: Network topology graph

        Returns:
            PyVis Network object focused on services
        """
        # Create basic network
        net = self.create_network_visualization(
            graph, service_manager, None, highlight_services=True
        )

        # Add service path information as a legend
        services = service_manager.get_all_services()
        if services:
            legend_html = "<h3>Service Paths:</h3><ul>"
            for service in services[:10]:  # Show first 10 services
                path_str = " → ".join(service.path_sequence)
                legend_html += f"<li><b>{service.service_id}</b>: {path_str}</li>"
            legend_html += "</ul>"

            # Note: PyVis doesn't directly support custom HTML overlays
            # This would need to be implemented in the main application

        return net

    def get_network_legend(self) -> str:
        """
        Get HTML legend for network visualization

        Returns:
            HTML string containing the legend
        """
        legend_html = """
        <div style="position: absolute; top: 10px; right: 10px;
                    background: white; padding: 10px; border: 1px solid #ccc;
                    border-radius: 5px; z-index: 1000;">
            <h4>Node Colors:</h4>
            <div style="display: flex; align-items: center; margin: 5px 0;">
                <div style="width: 20px; height: 20px; background: #CCCCCC; margin-right: 10px;"></div>
                <span>Normal</span>
            </div>
            <div style="display: flex; align-items: center; margin: 5px 0;">
                <div style="width: 20px; height: 20px; background: #2196F3; margin-right: 10px;"></div>
                <span>Active Service</span>
            </div>
            <div style="display: flex; align-items: center; margin: 5px 0;">
                <div style="width: 20px; height: 20px; background: #F44336; margin-right: 10px;"></div>
                <span>LOS (Loss of Signal)</span>
            </div>
            <div style="display: flex; align-items: center; margin: 5px 0;">
                <div style="width: 20px; height: 20px; background: #FF9800; margin-right: 10px;"></div>
                <span>AIS (Alarm Indication Signal)</span>
            </div>
            <div style="display: flex; align-items: center; margin: 5px 0;">
                <div style="width: 20px; height: 20px; background: #FFEB3B; margin-right: 10px;"></div>
                <span>RDI (Remote Defect Indication)</span>
            </div>
            <div style="display: flex; align-items: center; margin: 5px 0;">
                <div style="width: 20px; height: 20px; background: #9C27B0; margin-right: 10px;"></div>
                <span>OSNR Warning</span>
            </div>
        </div>
        """
        return legend_html

    def __str__(self) -> str:
        return f"NetworkVisualizer: {self.width}x{self.height}"