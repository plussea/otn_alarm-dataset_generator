#!/usr/bin/env python3
"""
OTN Advanced Fault Simulation System with Propagation Algorithm
Implements sophisticated fault propagation based on Graph Theory and OTN Layer Hierarchy
"""

import streamlit as st
import pandas as pd
import networkx as nx
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from typing import Dict, List, Optional, Tuple, Set
from dataclasses import dataclass, field
from enum import Enum
import json
from datetime import datetime
import random
import math

# Manual config mode imports
from ui.rack_visualizer import render_node_rack_selector, get_default_rack
from ui.cable_config_dialog import render_cable_config, render_span_visualization
from ui.lambda_assignment import render_lambda_assignment
from ui.topology_io import export_manual_topology, save_topology_to_file
from core.network_graph import NetworkGraph, Node as RealNode, NetworkElement, OpticalSpan, OpticalFiber, BOARD_TYPES
from core.simulation_engine import OTNSimulationEngine as RealOTNSimulationEngine, SimulationRequest
from core.service_manager import ServicePath as RealServicePath
from generator.data_collector import DataCollector
from generator.alarm_exporter import AlarmExporter

# Configure Streamlit page
st.set_page_config(
    page_title="OTN Advanced Fault Simulator",
    page_icon="🔬",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Enums and Constants
class NodeType(Enum):
    ROADM = "ROADM"
    OLA = "OLA"
    OTM = "OTM"

class LinkState(Enum):
    UP = "UP"
    DOWN = "DOWN"

class AlarmSeverity(Enum):
    CRITICAL = "Critical"
    MAJOR = "Major"
    MINOR = "Minor"
    WARNING = "Warning"

class AlarmType(Enum):
    ROOT_CAUSE = "Root Cause"
    DERIVED = "Derived"

class Direction(Enum):
    TRANSMIT = "TX"
    RECEIVE = "RX"
    BOTH = "Both"

# OTN Alarm Definitions
ALARM_DEFINITIONS = {
    # Physical Layer Alarms
    "R_LOS": {"name": "R_LOS", "severity": AlarmSeverity.CRITICAL, "layer": "Physical", "desc": "Signal Loss"},
    "R_LOF": {"name": "R_LOF", "severity": AlarmSeverity.CRITICAL, "layer": "Physical", "desc": "Loss of Frame"},
    "B1_EXC": {"name": "B1_EXC", "severity": AlarmSeverity.MAJOR, "layer": "Physical", "desc": "B1 Excessive Errors"},
    "OTS_LOS": {"name": "OTS_LOS", "severity": AlarmSeverity.CRITICAL, "layer": "OTS", "desc": "OTS Signal Loss"},
    "OTS_BDI": {"name": "OTS_BDI", "severity": AlarmSeverity.MAJOR, "layer": "OTS", "desc": "Backward Defect Indication"},
    "IN_PWR_LOW": {"name": "IN_PWR_LOW", "severity": AlarmSeverity.MAJOR, "layer": "Physical", "desc": "Input Power Low"},
    "IN_PWR_HIGH": {"name": "IN_PWR_HIGH", "severity": AlarmSeverity.MAJOR, "layer": "Physical", "desc": "Input Power High"},
    "OUT_PWR_LOW": {"name": "OUT_PWR_LOW", "severity": AlarmSeverity.MAJOR, "layer": "Physical", "desc": "Output Power Low"},
    "BEFFEC_EXC": {"name": "BEFFEC_EXC", "severity": AlarmSeverity.MAJOR, "layer": "Physical", "desc": "Pre-FEC BER Excessive"},
    "OTUk_DEG": {"name": "OTUk_DEG", "severity": AlarmSeverity.MAJOR, "layer": "OTU", "desc": "OTUk Degraded"},
    "OTUk_AIS": {"name": "OTUk_AIS", "severity": AlarmSeverity.MAJOR, "layer": "OTU", "desc": "Alarm Indication Signal"},
    "OTUk_BDI": {"name": "OTUk_BDI", "severity": AlarmSeverity.MAJOR, "layer": "OTU", "desc": "Backward Defect Indication"},
    "OTUk_LOF": {"name": "OTUk_LOF", "severity": AlarmSeverity.CRITICAL, "layer": "OTU", "desc": "Loss of Frame"},
    "ODUk_PM_AIS": {"name": "ODUk_PM_AIS", "severity": AlarmSeverity.MAJOR, "layer": "ODU", "desc": "Path Monitoring AIS"},
    "ODUk_PM_BDI": {"name": "ODUk_PM_BDI", "severity": AlarmSeverity.MAJOR, "layer": "ODU", "desc": "Path Monitoring BDI"},
    "ODUk_PM_SSF": {"name": "ODUk_PM_SSF", "severity": AlarmSeverity.MAJOR, "layer": "ODU", "desc": "Server Signal Failure"},
    "OCH_OCI": {"name": "OCH_OCI", "severity": AlarmSeverity.MAJOR, "layer": "OCH", "desc": "Open Connection Indication"},
    "LASER_SHUT": {"name": "LASER_SHUT", "severity": AlarmSeverity.CRITICAL, "layer": "Physical", "desc": "Laser Shutdown"},
    "OA_LOW_GAIN": {"name": "OA_LOW_GAIN", "severity": AlarmSeverity.MAJOR, "layer": "Physical", "desc": "Amplifier Low Gain"},
    "OA_GAIN_NOT_ACHIEVED": {"name": "OA_GAIN_NOT_ACHIEVED", "severity": AlarmSeverity.MAJOR, "layer": "Physical", "desc": "Gain Not Achieved"},

    # Equipment Alarms
    "LSR_WILL_DIE": {"name": "LSR_WILL_DIE", "severity": AlarmSeverity.WARNING, "layer": "Equipment", "desc": "Laser Will Fail"},
    "LSR_BCM_ALM": {"name": "LSR_BCM_ALM", "severity": AlarmSeverity.MAJOR, "layer": "Equipment", "desc": "Laser Bias Current Alarm"},
    "PUMP_OFFLINE": {"name": "PUMP_OFFLINE", "severity": AlarmSeverity.CRITICAL, "layer": "Equipment", "desc": "Pump Laser Offline"},
    "LASER_MODULE_MISMATCH": {"name": "LASER_MODULE_MISMATCH", "severity": AlarmSeverity.MAJOR, "layer": "Equipment", "desc": "Module Mismatch"},
    "LASER_MOD_ERR": {"name": "LASER_MOD_ERR", "severity": AlarmSeverity.MAJOR, "layer": "Equipment", "desc": "Module Error"},
    "SPECTRA_ANALYSE_FAIL": {"name": "SPECTRA_ANALYSE_FAIL", "severity": AlarmSeverity.MAJOR, "layer": "Equipment", "desc": "Spectrum Analysis Failed"},
    "WAVE_ADD_ABN": {"name": "WAVE_ADD_ABN", "severity": AlarmSeverity.MAJOR, "layer": "Equipment", "desc": "Wavelength Abnormal"},
    "ALS_TRIGGERED": {"name": "ALS_TRIGGERED", "severity": AlarmSeverity.WARNING, "layer": "Equipment", "desc": "Auto Laser Shutdown"},
    "ALC_ADJUST_FAIL": {"name": "ALC_ADJUST_FAIL", "severity": AlarmSeverity.MAJOR, "layer": "Equipment", "desc": "ALC Adjust Failed"},

    # Protocol/Software Alarms
    "BUS_ERR": {"name": "BUS_ERR", "severity": AlarmSeverity.MAJOR, "layer": "Equipment", "desc": "Bus Error"},
    "XCP_DEGRADE": {"name": "XCP_DEGRADE", "severity": AlarmSeverity.MAJOR, "layer": "Equipment", "desc": "Cross-connect Degrade"},
    "SWDL_COMMIT_FAIL": {"name": "SWDL_COMMIT_FAIL", "severity": AlarmSeverity.MAJOR, "layer": "Software", "desc": "Software Download Failed"},
    "BIOS_STATUS": {"name": "BIOS_STATUS", "severity": AlarmSeverity.MINOR, "layer": "Software", "desc": "BIOS Status"},
    "NEID_CONFLICT": {"name": "NEID_CONFLICT", "severity": AlarmSeverity.MAJOR, "layer": "Protocol", "desc": "NE ID Conflict"},
    "DCN_SUBNET_MIXED_UP": {"name": "DCN_SUBNET_MIXED_UP", "severity": AlarmSeverity.MAJOR, "layer": "Protocol", "desc": "DCN Subnet Error"},
    "TPN_MISMATCH": {"name": "TPN_MISMATCH", "severity": AlarmSeverity.MAJOR, "layer": "Protocol", "desc": "TPN Mismatch"},
    "OSUFLEX_LOFLOM": {"name": "OSUFLEX_LOFLOM", "severity": AlarmSeverity.MAJOR, "layer": "Protocol", "desc": "OSUflex Loss of Frame"},
    "FLOW_OVER": {"name": "FLOW_OVER", "severity": AlarmSeverity.WARNING, "layer": "Protocol", "desc": "Flow Overload"},
    "PORT_EXC_TRAFFIC": {"name": "PORT_EXC_TRAFFIC", "severity": AlarmSeverity.MAJOR, "layer": "Protocol", "desc": "Excessive Traffic"},
    "APS_FAIL": {"name": "APS_FAIL", "severity": AlarmSeverity.MAJOR, "layer": "Protocol", "desc": "APS Protocol Fail"},
    "K1_K2_M": {"name": "K1_K2_M", "severity": AlarmSeverity.MAJOR, "layer": "Protocol", "desc": "K1/K2 Mismatch"},
    "APS_INDI": {"name": "APS_INDI", "severity": AlarmSeverity.MAJOR, "layer": "Protocol", "desc": "APS Indication"},
    "SHELF_WRONG_CONNECT": {"name": "SHELF_WRONG_CONNECT", "severity": AlarmSeverity.MAJOR, "layer": "Equipment", "desc": "Shelf Connection Error"},
    "CLUSTER_SHELF_ISOLATE": {"name": "CLUSTER_SHELF_ISOLATE", "severity": AlarmSeverity.CRITICAL, "layer": "Equipment", "desc": "Cluster Isolated"},
    "PTP_SYNC_LOS": {"name": "PTP_SYNC_LOS", "severity": AlarmSeverity.MAJOR, "layer": "Protocol", "desc": "PTP Sync Loss"},
    "TIME_LOCK_FAIL": {"name": "TIME_LOCK_FAIL", "severity": AlarmSeverity.MAJOR, "layer": "Protocol", "desc": "Time Lock Failed"},
    "DBMS_ERROR": {"name": "DBMS_ERROR", "severity": AlarmSeverity.CRITICAL, "layer": "Software", "desc": "Database Error"},
    "DB_MEM_DIFF": {"name": "DB_MEM_DIFF", "severity": AlarmSeverity.MAJOR, "layer": "Software", "desc": "Database Memory Mismatch"},
    "MUT_LOS": {"name": "MUT_LOS", "severity": AlarmSeverity.CRITICAL, "layer": "Equipment", "desc": "Mux Loss of Signal"},
    "OTM_LOF": {"name": "OTM_LOF", "severity": AlarmSeverity.CRITICAL, "layer": "OTM", "desc": "OTM Loss of Frame"},
}

# Data Structures
@dataclass
class Port:
    port_id: str
    port_type: str
    node_id: str
    state: LinkState = LinkState.UP

@dataclass
class Node:
    node_id: str
    node_type: NodeType
    ports: List[Port] = field(default_factory=list)

    def add_port(self, port: Port):
        self.ports.append(port)

@dataclass
class Link:
    link_id: str
    source_node: str
    dest_node: str
    source_port: str
    dest_port: str
    fiber_type: str = "G.652"
    length: float = 80.0
    state: LinkState = LinkState.UP

@dataclass
class ServicePath:
    service_id: str
    source_node: str
    dest_node: str
    path_nodes: List[str]
    path_links: List[str]
    state: str = "UP"

@dataclass
class Alarm:
    # Unified alarm fields
    level: str  # 级别: 紧急, 重要, 次要, 提示
    alarm_id: int  # 告警ID: 数字ID
    name: str  # 名称: 如 REM_SF, OTS_LOS等
    source: str  # 告警源: 如 NE1, NE2等
    location: str  # 定位信息: 如 1-subrack-1-G3D48-1(OTS)-O1:1
    latest_time: str  # 最近发生时间: 格式 2024/01/15 10:30

    # Internal fields for processing
    service_id: str = ""
    port_id: str = ""
    node_id: str = ""  # Keep node_id for internal processing
    alarm_type: AlarmType = AlarmType.DERIVED
    direction: Direction = Direction.BOTH
    logic_explanation: str = ""
    suppressed: bool = False
    timestamp: datetime = field(default_factory=datetime.now)

@dataclass
class FaultScenario:
    scenario_id: str
    name: str
    description: str
    primary_alarms: List[str]
    derived_downstream: List[str]
    derived_upstream: List[str]

# Core Simulation Classes
class OTNSimulationEngine:
    def __init__(self):
        self.nodes: Dict[str, Node] = {}
        self.links: Dict[str, Link] = {}
        self.services: Dict[str, ServicePath] = {}
        self.resource_map: Dict[str, Set[str]] = {}  # Maps physical resource to service IDs
        self.alarms: List[Alarm] = []
        self.alarm_counter = 63600  # Starting alarm ID
        self.fault_scenarios = self._init_fault_scenarios()

    def _init_fault_scenarios(self) -> Dict[str, FaultScenario]:
        """Initialize the 20 fault scenarios"""
        return {
            # Physical Layer
            "S01": FaultScenario(
                "S01", "Fiber Cut", "Physical fiber cable breakage",
                ["OTS_LOS", "R_LOS"],
                ["OTUk_AIS", "ODUk_PM_AIS", "ODUk_PM_SSF"],
                ["OTS_BDI", "OTUk_BDI", "ODUk_PM_BDI"]
            ),
            "S02": FaultScenario(
                "S02", "Line Attenuation High", "Excessive fiber attenuation",
                ["IN_PWR_LOW"],
                ["BEFFEC_EXC", "OTUk_DEG"],
                []
            ),
            "S03": FaultScenario(
                "S03", "Input Power Overload", "Excessive input optical power",
                ["IN_PWR_HIGH"],
                ["B1_EXC", "OTUk_LOF"],
                []
            ),
            "S04": FaultScenario(
                "S04", "Mux/Demux Failure", "WDM multiplexer failure",
                ["MUT_LOS"],
                ["OCH_OCI"],
                []
            ),
            "S05": FaultScenario(
                "S05", "Laser Aging", "Laser diode degradation",
                ["LSR_WILL_DIE", "LSR_BCM_ALM"],
                ["OUT_PWR_LOW"],
                []
            ),
            "S06": FaultScenario(
                "S06", "ALS Triggered", "Auto Laser Shutdown activated",
                ["ALS_TRIGGERED"],
                ["LASER_SHUT", "R_LOS"],
                []
            ),
            "S07": FaultScenario(
                "S07", "Pump Laser Failure", "Optical amplifier pump failure",
                ["PUMP_OFFLINE"],
                ["OA_LOW_GAIN"],
                []
            ),
            "S08": FaultScenario(
                "S08", "Optical Module Mismatch", "Incompatible optical module",
                ["LASER_MODULE_MISMATCH"],
                ["LASER_MOD_ERR"],
                []
            ),
            "S09": FaultScenario(
                "S09", "Spectrum Analysis Fail", "Wavelength analysis failure",
                ["SPECTRA_ANALYSE_FAIL"],
                ["WAVE_ADD_ABN"],
                []
            ),
            "S10": FaultScenario(
                "S10", "ALC Adjustment Fail", "Automatic Level Control failure",
                ["ALC_ADJUST_FAIL"],
                ["OA_GAIN_NOT_ACHIEVED"],
                []
            ),
            # Electrical/Protocol Layer
            "S11": FaultScenario(
                "S11", "Backplane Bus Fail", "Internal communication failure",
                ["BUS_ERR"],
                ["XCP_DEGRADE"],
                []
            ),
            "S12": FaultScenario(
                "S12", "Upgrade Fail", "Software upgrade failure",
                ["SWDL_COMMIT_FAIL"],
                ["BIOS_STATUS"],
                []
            ),
            "S13": FaultScenario(
                "S13", "DCN Conflict", "Network element ID conflict",
                ["NEID_CONFLICT"],
                ["DCN_SUBNET_MIXED_UP"],
                []
            ),
            "S14": FaultScenario(
                "S14", "OSUflex Mismatch", "OSUflex configuration mismatch",
                ["TPN_MISMATCH"],
                ["OSUFLEX_LOFLOM", "OSUFLEX_PM_AIS"],
                []
            ),
            "S15": FaultScenario(
                "S15", "Broadcast Storm", "Excessive broadcast traffic",
                ["FLOW_OVER"],
                ["PORT_EXC_TRAFFIC"],
                []
            ),
            "S16": FaultScenario(
                "S16", "ALC Fail", "Amplifier control failure",
                ["ALC_ADJUST_FAIL"],
                ["OA_LOW_GAIN"],
                []
            ),
            "S17": FaultScenario(
                "S17", "APS Protocol Fail", "Automatic Protection Switching failure",
                ["APS_FAIL"],
                ["K1_K2_M", "APS_INDI"],
                []
            ),
            "S18": FaultScenario(
                "S18", "Cluster Isolation", "Shelf communication failure",
                ["SHELF_WRONG_CONNECT"],
                ["CLUSTER_SHELF_ISOLATE"],
                []
            ),
            "S19": FaultScenario(
                "S19", "PTP Sync Fail", "Precision Time Protocol failure",
                ["PTP_SYNC_LOS"],
                ["TIME_LOCK_FAIL"],
                []
            ),
            "S20": FaultScenario(
                "S20", "DB Corruption", "Database corruption",
                ["DBMS_ERROR"],
                ["DB_MEM_DIFF"],
                []
            ),
        }

    def create_linear_topology(self, node_ids: List[str]) -> None:
        """Create a linear chain topology"""
        self.nodes.clear()
        self.links.clear()
        self.resource_map.clear()

        # Create nodes
        for i, node_id in enumerate(node_ids):
            node_type = NodeType.ROADM if i in [0, len(node_ids)-1] else NodeType.OLA
            node = Node(node_id=node_id, node_type=node_type)

            # Add ports
            if i > 0:
                node.add_port(Port(f"{node_id}_W", "West", node_id))
            if i < len(node_ids) - 1:
                node.add_port(Port(f"{node_id}_E", "East", node_id))

            self.nodes[node_id] = node

        # Create links
        for i in range(len(node_ids) - 1):
            source = node_ids[i]
            dest = node_ids[i+1]
            link_id = f"{source}-{dest}"
            link = Link(
                link_id=link_id,
                source_node=source,
                dest_node=dest,
                source_port=f"{source}_E",
                dest_port=f"{dest}_W",
                length=random.uniform(50, 120)
            )
            self.links[link_id] = link

            # Update resource map
            self.resource_map[link_id] = set()
            self.resource_map[source] = set()
            self.resource_map[dest] = set()

    def create_ring_topology(self, node_ids: List[str]) -> None:
        """Create a ring topology"""
        self.create_linear_topology(node_ids)

        # Add closing link
        source = node_ids[-1]
        dest = node_ids[0]
        link_id = f"{source}-{dest}"
        link = Link(
            link_id=link_id,
            source_node=source,
            dest_node=dest,
            source_port=f"{source}_E",
            dest_port=f"{dest}_W",
            length=random.uniform(50, 120)
        )
        self.links[link_id] = link
        self.resource_map[link_id] = set()

        # Add ports for ring connection
        if not any(p.port_id.endswith("_E") for p in self.nodes[dest].ports):
            self.nodes[dest].add_port(Port(f"{dest}_E", "East", dest))
        if not any(p.port_id.endswith("_W") for p in self.nodes[source].ports):
            self.nodes[source].add_port(Port(f"{source}_W", "West", source))

    def create_mesh_topology(self, node_ids: List[str], connectivity_factor: float = 0.4) -> None:
        """Create a mesh topology with configurable connectivity"""
        self.nodes.clear()
        self.links.clear()
        self.resource_map.clear()

        # Create nodes with more ports for mesh connectivity
        for i, node_id in enumerate(node_ids):
            # All nodes in mesh are ROADM for full connectivity
            node = Node(node_id=node_id, node_type=NodeType.ROADM)

            # Add multiple ports for mesh connectivity
            num_ports = min(8, len(node_ids))  # Limit to 8 ports per node
            for port_idx in range(num_ports):
                node.add_port(Port(f"{node_id}_P{port_idx}", f"Port{port_idx}", node_id))

            self.nodes[node_id] = node

        # Create mesh links based on connectivity factor
        # connectivity_factor: 0.1 = sparse, 0.5 = medium, 0.8 = dense
        total_possible_links = len(node_ids) * (len(node_ids) - 1) // 2
        target_links = int(total_possible_links * connectivity_factor)

        # Use NetworkX to generate a connected random graph
        G = nx.erdos_renyi_graph(len(node_ids), connectivity_factor)

        # Ensure graph is connected
        while not nx.is_connected(G):
            G = nx.erdos_renyi_graph(len(node_ids), min(connectivity_factor + 0.1, 0.9))

        # Create links based on graph edges
        link_count = 0
        for edge in G.edges():
            source_idx, dest_idx = edge
            source_node = node_ids[source_idx]
            dest_node = node_ids[dest_idx]

            # Find available ports
            source_port = None
            dest_port = None

            for port in self.nodes[source_node].ports:
                if not any(l.source_port == port.port_id for l in self.links.values()):
                    source_port = port.port_id
                    break

            for port in self.nodes[dest_node].ports:
                if not any(l.dest_port == port.port_id for l in self.links.values()):
                    dest_port = port.port_id
                    break

            if source_port and dest_port:
                link_id = f"{source_node}-{dest_node}"
                link = Link(
                    link_id=link_id,
                    source_node=source_node,
                    dest_node=dest_node,
                    source_port=source_port,
                    dest_port=dest_port,
                    length=random.uniform(30, 150)
                )
                self.links[link_id] = link
                self.resource_map[link_id] = set()
                link_count += 1

        # Initialize resource map for nodes
        for node_id in node_ids:
            self.resource_map[node_id] = set()

    def create_long_service_path(self, service_id: str, coverage_percentage: float = 0.8) -> bool:
        """Create a service with a long path covering 80%+ of network nodes"""
        total_nodes = len(self.nodes)

        # Calculate minimum nodes needed (80% of network)
        min_nodes = max(3, int(total_nodes * coverage_percentage))

        if total_nodes < 3:
            return False

        # Build NetworkX graph for path finding
        G = nx.Graph()
        for node_id in self.nodes:
            G.add_node(node_id)
        for link in self.links.values():
            G.add_edge(link.source_node, link.dest_node, link_id=link.link_id)

        best_path = []
        best_coverage = 0

        # Try multiple approaches to find the longest possible path
        max_attempts = 200

        for attempt in range(max_attempts):
            # Method 1: Try all pairs of nodes to find longest path
            if attempt < max_attempts // 2:
                nodes = list(G.nodes())
                random.shuffle(nodes)

                # Try different combinations of start/end nodes
                for _ in range(5):
                    if not nodes:
                        break

                    start_node = nodes.pop()
                    for _ in range(min(10, len(nodes))):
                        if not nodes:
                            break

                        end_node = random.choice(nodes)

                        if start_node == end_node:
                            continue

                        try:
                            # Try to find path
                            path = nx.shortest_path(G, start_node, end_node)

                            # Check if this path gives better coverage
                            coverage = len(path) / total_nodes

                            if len(path) > len(best_path) or (len(path) == len(best_path) and coverage > best_coverage):
                                best_path = path
                                best_coverage = coverage

                                # Stop if we achieved 80% coverage
                                if coverage >= coverage_percentage:
                                    break

                        except nx.NetworkXNoPath:
                            continue

                    if best_coverage >= coverage_percentage:
                        break

            # Method 2: Use heuristic approach - find long paths through high-degree nodes
            else:
                # Get node degrees
                node_degrees = dict(G.degree())

                # Sort nodes by degree (descending)
                sorted_nodes = sorted(node_degrees.items(), key=lambda x: x[1], reverse=True)

                # Try to build path through high-degree nodes
                if len(sorted_nodes) >= 3:
                    # Pick top 3 high-degree nodes as waypoints
                    waypoints = [n for n, d in sorted_nodes[:3]]

                    # Try different orders of waypoints
                    for _ in range(10):
                        random.shuffle(waypoints)

                        # Build path through waypoints
                        temp_path = []
                        current_path = [waypoints[0]]

                        for i in range(1, len(waypoints)):
                            try:
                                segment = nx.shortest_path(G, current_path[-1], waypoints[i])
                                # Append segment (excluding first node to avoid duplication)
                                current_path.extend(segment[1:])
                            except nx.NetworkXNoPath:
                                break

                        # Extend by adding more nodes if possible
                        if len(current_path) >= min_nodes:
                            # Try to extend from both ends
                            nodes_to_try = [n for n in G.nodes() if n not in current_path]

                            for _ in range(10):
                                if nodes_to_try:
                                    # Try to extend from start
                                    start_extend = random.choice(nodes_to_try)
                                    try:
                                        segment = nx.shortest_path(G, start_extend, current_path[0])
                                        current_path = segment + current_path
                                    except nx.NetworkXNoPath:
                                        pass

                                if nodes_to_try:
                                    # Try to extend from end
                                    end_extend = random.choice(nodes_to_try)
                                    try:
                                        segment = nx.shortest_path(G, current_path[-1], end_extend)
                                        current_path.extend(segment[1:])
                                    except nx.NetworkXNoPath:
                                        pass

                        coverage = len(current_path) / total_nodes

                        if len(current_path) > len(best_path) or (len(current_path) == len(best_path) and coverage > best_coverage):
                            best_path = current_path
                            best_coverage = coverage

                            if coverage >= coverage_percentage:
                                break

            # Early exit if we achieved good coverage
            if best_coverage >= coverage_percentage:
                break

        # If still not enough coverage, try one more approach - use longest simple path algorithm
        if best_coverage < coverage_percentage:
            # Use a simple heuristic: start from random node, always move to unvisited neighbor
            for start_node in G.nodes():
                path = [start_node]
                visited = {start_node}
                current = start_node

                # Greedy path extension
                while True:
                    neighbors = [n for n in G.neighbors(current) if n not in visited]

                    if not neighbors:
                        break

                    # Choose neighbor with highest degree that hasn't been visited
                    next_node = max(neighbors, key=lambda n: node_degrees[n])

                    path.append(next_node)
                    visited.add(next_node)
                    current = next_node

                coverage = len(path) / total_nodes

                if len(path) > len(best_path) or (len(path) == len(best_path) and coverage > best_coverage):
                    best_path = path
                    best_coverage = coverage

                    if coverage >= coverage_percentage:
                        break

        if len(best_path) < 3:  # Minimum 3 nodes for a meaningful path
            return False

        # Get links for the path
        path_links = []
        for i in range(len(best_path) - 1):
            for link in self.links.values():
                if (link.source_node == best_path[i] and link.dest_node == best_path[i+1]) or \
                   (link.dest_node == best_path[i] and link.source_node == best_path[i+1]):
                    path_links.append(link.link_id)
                    break

        service = ServicePath(
            service_id=service_id,
            source_node=best_path[0],
            dest_node=best_path[-1],
            path_nodes=best_path,
            path_links=path_links
        )
        self.services[service_id] = service

        # Update resource map
        for node in best_path:
            self.resource_map[node].add(service_id)

        for link in path_links:
            self.resource_map[link].add(service_id)

        return True

    def create_service(self, service_id: str, source_node: str, dest_node: str) -> None:
        """Create a service path between two nodes"""
        # Find shortest path using NetworkX
        G = nx.Graph()
        for node_id in self.nodes:
            G.add_node(node_id)
        for link in self.links.values():
            G.add_edge(link.source_node, link.dest_node, link_id=link.link_id)

        try:
            path_nodes = nx.shortest_path(G, source_node, dest_node)
            path_links = []

            # Get links for the path
            for i in range(len(path_nodes) - 1):
                for link in self.links.values():
                    if (link.source_node == path_nodes[i] and link.dest_node == path_nodes[i+1]) or \
                       (link.dest_node == path_nodes[i] and link.source_node == path_nodes[i+1]):
                        path_links.append(link.link_id)
                        break

            service = ServicePath(
                service_id=service_id,
                source_node=source_node,
                dest_node=dest_node,
                path_nodes=path_nodes,
                path_links=path_links
            )
            self.services[service_id] = service

            # Update resource map
            for node in path_nodes:
                if node not in self.resource_map:
                    self.resource_map[node] = set()
                self.resource_map[node].add(service_id)

            for link in path_links:
                self.resource_map[link].add(service_id)

        except nx.NetworkXNoPath:
            st.error(f"No path found between {source_node} and {dest_node}")

    def inject_fault(self, element_id: str, scenario_id: str) -> None:
        """Inject fault and propagate alarms"""
        if scenario_id not in self.fault_scenarios:
            st.error(f"Invalid scenario: {scenario_id}")
            return

        scenario = self.fault_scenarios[scenario_id]
        fault_time = datetime.now()

        # Clear previous alarms
        self.alarms.clear()

        # Determine affected services
        affected_services = set()
        if element_id in self.resource_map:
            affected_services = self.resource_map[element_id]

        # Propagate fault for each affected service
        for service_id in affected_services:
            if service_id not in self.services:
                continue

            service = self.services[service_id]

            # Find break point in service path
            break_index = -1
            is_link_fault = element_id in service.path_links

            if is_link_fault:
                break_index = service.path_links.index(element_id)
            else:
                if element_id in service.path_nodes:
                    break_index = service.path_nodes.index(element_id)

            if break_index == -1:
                continue

            # Generate primary alarms at fault location
            self._generate_primary_alarms(
                element_id, scenario, service_id, fault_time, break_index, service
            )

            # Downstream propagation (AIS)
            self._propagate_downstream(
                service, break_index, scenario, service_id, fault_time
            )

            # Upstream propagation (BDI)
            self._propagate_upstream(
                service, break_index, scenario, service_id, fault_time
            )

            # Update service state
            service.state = "DOWN"

    def _generate_primary_alarms(self, element_id: str, scenario: FaultScenario,
                                service_id: str, fault_time: datetime,
                                break_index: int, service: ServicePath):
        """Generate primary alarms at the fault location"""
        for alarm_code in scenario.primary_alarms:
            # Determine node and port for the alarm
            if element_id in self.links:
                link = self.links[element_id]
                node_id = link.source_node
                port_id = link.source_port
            else:
                node_id = element_id
                port_id = "N/A"

            # Convert node ID to NE format (NE1, NE2, etc.)
            ne_id = self._get_ne_id(node_id)

            # Generate location info
            location = self._generate_location_info(node_id, alarm_code)

            # Get level in Chinese
            level = self._severity_to_chinese(ALARM_DEFINITIONS[alarm_code]["severity"])

            alarm = Alarm(
                level=level,
                alarm_id=self.alarm_counter,
                name=alarm_code,
                source=ne_id,
                location=location,
                latest_time=fault_time.strftime("%Y/%m/%d %H:%M"),
                service_id=service_id,
                port_id=port_id,
                alarm_type=AlarmType.ROOT_CAUSE,
                direction=Direction.RECEIVE,
                timestamp=fault_time,
                logic_explanation=f"Primary alarm: {scenario.description} detected locally"
            )
            self.alarms.append(alarm)
            self.alarm_counter += 1

    def _propagate_downstream(self, service: ServicePath, break_index: int,
                             scenario: FaultScenario, service_id: str, fault_time: datetime):
        """Propagate AIS alarms downstream"""
        if break_index >= len(service.path_nodes) - 1:
            return

        # Start from node after break
        for i in range(break_index + 1, len(service.path_nodes)):
            node_id = service.path_nodes[i]

            for alarm_code in scenario.derived_downstream:
                # Convert node ID to NE format
                ne_id = self._get_ne_id(node_id)

                # Generate location info
                location = self._generate_location_info(node_id, alarm_code)

                # Get level in Chinese
                level = self._severity_to_chinese(ALARM_DEFINITIONS[alarm_code]["severity"])

                alarm = Alarm(
                    level=level,
                    alarm_id=self.alarm_counter,
                    name=alarm_code,
                    source=ne_id,
                    location=location,
                    latest_time=fault_time.strftime("%Y/%m/%d %H:%M"),
                    service_id=service_id,
                    node_id=node_id,
                    port_id="N/A",
                    alarm_type=AlarmType.DERIVED,
                    direction=Direction.RECEIVE,
                    timestamp=fault_time,
                    logic_explanation=f"Received AIS from upstream node {self._get_ne_id(service.path_nodes[i-1])}"
                )
                self.alarms.append(alarm)
                self.alarm_counter += 1

    def _propagate_upstream(self, service: ServicePath, break_index: int,
                           scenario: FaultScenario, service_id: str, fault_time: datetime):
        """Propagate BDI alarms upstream"""
        if break_index <= 0:
            return

        # Iterate backwards from break point
        for i in range(break_index - 1, -1, -1):
            node_id = service.path_nodes[i]

            for alarm_code in scenario.derived_upstream:
                # Convert node ID to NE format
                ne_id = self._get_ne_id(node_id)

                # Generate location info
                location = self._generate_location_info(node_id, alarm_code)

                # Get level in Chinese
                level = self._severity_to_chinese(ALARM_DEFINITIONS[alarm_code]["severity"])

                alarm = Alarm(
                    level=level,
                    alarm_id=self.alarm_counter,
                    name=alarm_code,
                    source=ne_id,
                    location=location,
                    latest_time=fault_time.strftime("%Y/%m/%d %H:%M"),
                    service_id=service_id,
                    node_id=node_id,
                    port_id="N/A",
                    alarm_type=AlarmType.DERIVED,
                    direction=Direction.TRANSMIT,
                    timestamp=fault_time,
                    logic_explanation=f"Sending BDI to report downstream failure to {self._get_ne_id(service.path_nodes[break_index])}"
                )
                self.alarms.append(alarm)
                self.alarm_counter += 1

    def _get_ne_id(self, node_id: str) -> str:
        """Convert node ID to NE format (NE1, NE2, etc.)"""
        # Create a mapping from node IDs to NE numbers
        node_mapping = {}
        nodes = sorted(self.nodes.keys())

        for i, node in enumerate(nodes, 1):
            node_mapping[node] = f"NE{i}"

        return node_mapping.get(node_id, "NE1")

    def _generate_location_info(self, node_id: str, alarm_code: str) -> str:
        """Generate location information in format like '1-subrack-1-G3D48-1(OTS)-O1:1'"""
        # Get node index
        nodes = sorted(self.nodes.keys())
        node_index = nodes.index(node_id) + 1

        # Determine layer based on alarm code
        layer = "OTS"  # Default layer
        if "ODU" in alarm_code:
            layer = "ODU"
        elif "OTU" in alarm_code:
            layer = "OTU"
        elif "OCH" in alarm_code:
            layer = "OCH"
        elif "OMS" in alarm_code:
            layer = "OMS"
        elif "Client" in alarm_code:
            layer = "Client"

        # Generate port/board info
        board_types = ["G3D48", "G3D24", "G3D12", "NQ2", "N16"]
        board_type = board_types[node_index % len(board_types)]

        # Generate slot and port numbers
        slot = (node_index - 1) % 16 + 1
        port = (node_index - 1) % 8 + 1

        # Generate subrack info
        subrack = (node_index - 1) // 16 + 1

        # Construct location string
        location = f"{subrack}-subrack-1-{board_type}-{slot}({layer})-O1:{port}"

        return location

    def _severity_to_chinese(self, severity: AlarmSeverity) -> str:
        """Convert severity enum to Chinese text"""
        mapping = {
            AlarmSeverity.CRITICAL: "紧急",
            AlarmSeverity.MAJOR: "重要",
            AlarmSeverity.MINOR: "次要",
            AlarmSeverity.WARNING: "提示"
        }
        return mapping.get(severity, "次要")

    def clear_alarms(self):
        """Clear all alarms and reset services"""
        self.alarms.clear()
        self.alarm_counter = 63600  # Reset alarm counter
        for service in self.services.values():
            service.state = "UP"

# Streamlit UI - Auto Mode (Legacy, fully preserved)
def run_auto_mode():
    st.title("🔬 OTN Advanced Fault Simulation System")
    st.markdown("*Advanced Propagation Algorithm based on Graph Theory and OTN Layer Hierarchy*")

    # Initialize simulation engine
    if 'engine' not in st.session_state:
        st.session_state.engine = OTNSimulationEngine()
        st.session_state.fault_injected = False

    engine = st.session_state.engine

    # Sidebar
    st.sidebar.header("Simulation Controls")

    # Topology Selection
    st.sidebar.subheader("1. Network Topology")
    topology_type = st.sidebar.selectbox("Select Topology", ["Linear Chain", "Ring", "Mesh"])
    num_nodes = st.sidebar.slider("Number of Nodes", 6, 20, 10)

    # Mesh-specific controls
    connectivity_factor = 0.4
    if topology_type == "Mesh":
        connectivity_factor = st.sidebar.slider(
            "Connectivity Factor",
            min_value=0.2,
            max_value=0.8,
            value=0.4,
            step=0.1,
            help="0.2 = Sparse mesh, 0.4 = Medium mesh, 0.8 = Dense mesh"
        )

    if st.sidebar.button("Generate Topology"):
        # Generate node IDs (A, B, C, ..., Z, AA, AB, ...)
        node_ids = []
        for i in range(num_nodes):
            if i < 26:
                node_ids.append(chr(65 + i))  # A-Z
            else:
                # Continue with AA, AB, AC...
                first_char = chr(65 + (i - 26) // 26)
                second_char = chr(65 + (i - 26) % 26)
                node_ids.append(first_char + second_char)

        if topology_type == "Linear Chain":
            engine.create_linear_topology(node_ids)
        elif topology_type == "Ring":
            engine.create_ring_topology(node_ids)
        else:  # Mesh
            engine.create_mesh_topology(node_ids, connectivity_factor)

        # Clear services and create new ones
        engine.services.clear()
        engine.clear_alarms()
        st.session_state.fault_injected = False

        st.sidebar.success(f"Created {topology_type} with {num_nodes} nodes")
        st.rerun()

    # Service Configuration
    st.sidebar.subheader("2. Service Configuration")

    if engine.nodes:
        # Service type selection
        service_type = st.sidebar.radio(
            "Service Type",
            ["Random Services", "Long Path Service", "Custom End-to-End"],
            help="Choose how to create services"
        )

        if service_type == "Random Services":
            num_services = st.sidebar.slider(
                "Number of Services",
                min_value=1,
                max_value=10,
                value=min(5, len(engine.nodes) // 2)
            )

            if st.sidebar.button("Create Random Services"):
                engine.services.clear()
                for i in range(num_services):
                    service_id = f"Service_{i+1}"
                    # Select random source and destination
                    nodes = list(engine.nodes.keys())
                    source = random.choice(nodes)
                    dest = random.choice([n for n in nodes if n != source])
                    engine.create_service(service_id, source, dest)

                st.sidebar.success(f"Created {num_services} random services")
                st.rerun()

        elif service_type == "Long Path Service":
            coverage_percentage = st.sidebar.slider(
                "Network Coverage",
                min_value=0.5,
                max_value=0.95,
                value=0.8,
                step=0.05,
                help="Percentage of network nodes the service will traverse"
            )

            # Show calculated node count
            expected_nodes = int(len(engine.nodes) * coverage_percentage)
            st.sidebar.info(f"Will traverse ~{expected_nodes} nodes")

            if st.sidebar.button("Create Long Path Service"):
                service_id = "LongPath_Service"
                success = engine.create_long_service_path(service_id, coverage_percentage)

                if success:
                    service = engine.services[service_id]
                    actual_coverage = len(service.path_nodes) / len(engine.nodes)
                    st.sidebar.success(
                        f"Created service with {len(service.path_nodes)} nodes ({actual_coverage:.1%} coverage)"
                    )
                else:
                    st.sidebar.error(
                        f"Failed to create service. Need at least 3 nodes in the network."
                    )
                st.rerun()

        else:  # Custom End-to-End
            nodes = list(engine.nodes.keys())
            source_node = st.sidebar.selectbox("Source Node", nodes)
            dest_node = st.sidebar.selectbox(
                "Destination Node",
                [n for n in nodes if n != source_node]
            )

            if st.sidebar.button("Create Custom Service"):
                service_id = f"Custom_{source_node}_to_{dest_node}"
                engine.create_service(service_id, source_node, dest_node)
                st.sidebar.success(f"Created service from {source_node} to {dest_node}")
                st.rerun()

    # Fault Injection
    st.sidebar.subheader("3. Fault Injection")

    if engine.nodes:
        # Select target
        target_elements = []
        target_elements.extend(list(engine.nodes.keys()))
        target_elements.extend(list(engine.links.keys()))

        target_element = st.sidebar.selectbox("Select Target Element", target_elements)

        # Select scenario
        scenario_options = [(f"{sid}: {scenario.name}", sid) for sid, scenario in engine.fault_scenarios.items()]
        selected_scenario = st.sidebar.selectbox(
            "Select Fault Scenario",
            options=[sid for _, sid in scenario_options],
            format_func=lambda x: next(name for name, sid in scenario_options if sid == x)
        )

        col1, col2 = st.sidebar.columns(2)
        with col1:
            if st.button("Run Simulation", type="primary"):
                engine.inject_fault(target_element, selected_scenario)
                st.session_state.fault_injected = True
                st.rerun()

        with col2:
            if st.button("Clear Alarms"):
                engine.clear_alarms()
                st.session_state.fault_injected = False
                st.rerun()

    # Main Dashboard
    if not engine.nodes:
        st.info("Please generate a network topology to begin simulation")
        return

    # Network Topology Visualization
    st.header("Network Topology")

    # Create graph for visualization
    G = nx.Graph()
    for node_id in engine.nodes:
        G.add_node(node_id, type=engine.nodes[node_id].node_type.value)

    for link in engine.links.values():
        G.add_edge(link.source_node, link.dest_node, link_id=link.link_id)

    # Determine node colors based on alarm status
    node_colors = []
    node_info = {}

    for node_id in G.nodes():
        if st.session_state.fault_injected:
            # Check if node has alarms
            node_alarms = [a for a in engine.alarms if a.node_id == node_id]

            if node_alarms:
                # Check if it's the fault source
                if any(a.alarm_type == AlarmType.ROOT_CAUSE for a in node_alarms):
                    node_colors.append('red')
                    node_info[node_id] = "🔴 Fault Source"
                # Check if downstream (AIS)
                elif any(a.name in ['ODUk_PM_AIS', 'OTUk_AIS', 'ODUk_PM_SSF'] for a in node_alarms):
                    node_colors.append('orange')
                    node_info[node_id] = "🟠 Downstream (AIS)"
                # Check if upstream (BDI)
                elif any(a.name in ['ODUk_PM_BDI', 'OTUk_BDI', 'OTS_BDI'] for a in node_alarms):
                    node_colors.append('yellow')
                    node_info[node_id] = "🟡 Upstream (BDI)"
                else:
                    node_colors.append('lightcoral')
                    node_info[node_id] = "⚠️ Other Alarm"
            else:
                node_colors.append('lightgreen')
                node_info[node_id] = "✅ Normal"
        else:
            node_colors.append('lightgreen')
            node_info[node_id] = "✅ Normal"

    # Create visualization
    # Use different layout for mesh topology
    if len(engine.links) > len(engine.nodes) * 1.5:  # Likely a mesh
        pos = nx.spring_layout(G, k=1/len(G.nodes())**0.5, iterations=50, seed=42)
    else:
        pos = nx.spring_layout(G, seed=42)

    fig = go.Figure()

    # Add edges
    for edge in G.edges():
        x0, y0 = pos[edge[0]]
        x1, y1 = pos[edge[1]]

        # Check if edge has alarms
        edge_id = None
        for link in engine.links.values():
            if (link.source_node == edge[0] and link.dest_node == edge[1]) or \
               (link.dest_node == edge[0] and link.source_node == edge[1]):
                edge_id = link.link_id
                break

        edge_color = 'gray'
        edge_width = 2
        if st.session_state.fault_injected and edge_id:
            if any(a.service_id in engine.resource_map.get(edge_id, set()) for a in engine.alarms):
                edge_color = 'red'
                edge_width = 4

        fig.add_trace(go.Scatter(
            x=[x0, x1, None],
            y=[y0, y1, None],
            mode='lines',
            line=dict(color=edge_color, width=edge_width),
            hoverinfo='none',
            showlegend=False
        ))

    # Add nodes
    for node_id in G.nodes():
        x, y = pos[node_id]
        fig.add_trace(go.Scatter(
            x=[x],
            y=[y],
            mode='markers+text',
            marker=dict(
                size=40 if len(G.nodes()) > 15 else 50,  # Smaller nodes for large networks
                color=node_colors[list(G.nodes()).index(node_id)],
                line=dict(width=2, color='black')
            ),
            text=f"{node_id}" if len(G.nodes()) > 15 else f"{node_id}<br>{engine.nodes[node_id].node_type.value}",
            textposition='middle center',
            hovertext=f"{node_id}: {node_info[node_id]}",
            hoverinfo='text',
            showlegend=False
        ))

    fig.update_layout(
        title=f"Network Topology ({topology_type} with {len(G.nodes())} nodes, {len(G.edges())} links)",
        showlegend=False,
        hovermode='closest',
        margin=dict(b=0,l=0,r=0,t=40),
        xaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
        yaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
        height=500 if len(G.nodes()) > 15 else 400
    )

    st.plotly_chart(fig, use_container_width=True)

    # Legend
    if st.session_state.fault_injected:
        col1, col2, col3, col4 = st.columns(4)
        with col1:
            st.markdown("🔴 **Fault Source** - Primary alarms")
        with col2:
            st.markdown("🟠 **Downstream (AIS)** - Receiving AIS")
        with col3:
            st.markdown("🟡 **Upstream (BDI)** - Sending BDI")
        with col4:
            st.markdown("✅ **Normal** - No alarms")

    # Network Statistics
    st.header("Network Statistics")
    col1, col2, col3, col4 = st.columns(4)

    with col1:
        st.metric("Total Nodes", len(engine.nodes))
    with col2:
        st.metric("Total Links", len(engine.links))
    with col3:
        st.metric("Total Services", len(engine.services))
    with col4:
        # Calculate network density
        max_links = len(engine.nodes) * (len(engine.nodes) - 1) // 2
        density = len(engine.links) / max_links if max_links > 0 else 0
        st.metric("Network Density", f"{density:.2%}")

    # Service Impact View
    st.header("Service Impact Analysis")

    if engine.services:
        service_data = []
        for service_id, service in engine.services.items():
            # For long paths, show abbreviated path
            path_display = " → ".join(service.path_nodes)
            if len(service.path_nodes) > 10:
                path_display = " → ".join(service.path_nodes[:3]) + " → ... → " + " → ".join(service.path_nodes[-3:])

            # Calculate coverage percentage
            coverage = len(service.path_nodes) / len(engine.nodes) * 100

            service_data.append({
                "Service ID": service_id,
                "Type": "Long Path" if coverage >= 50 else "Normal",
                "Coverage": f"{coverage:.1f}%",
                "Path Length": f"{len(service.path_nodes)} nodes",
                "Source": service.source_node,
                "Destination": service.dest_node,
                "Status": "🔴 DOWN" if service.state == "DOWN" else "✅ UP"
            })

        service_df = pd.DataFrame(service_data)
        st.dataframe(service_df, use_container_width=True)

        # Show detailed path for services with high coverage
        if any(len(s.path_nodes) / len(engine.nodes) >= 0.5 for s in engine.services.values()):
            st.subheader("Long Path Service Details")
            for service_id, service in engine.services.items():
                coverage = len(service.path_nodes) / len(engine.nodes) * 100
                if coverage >= 50:
                    with st.expander(f"{service_id} - Path ({len(service.path_nodes)} nodes, {coverage:.1f}% coverage)"):
                        st.markdown(f"**Path:** {' → '.join(service.path_nodes)}")
                        st.markdown(f"**Links Used:** {', '.join(service.path_links)}")

    # Alarm Monitor
    st.header("Alarm Monitor")

    if engine.alarms:
        alarm_data = []
        for alarm in engine.alarms:
            alarm_data.append({
                "级别": alarm.level,
                "告警ID": alarm.alarm_id,
                "名称": alarm.name,
                "告警源": alarm.source,
                "定位信息": alarm.location,
                "最近发生时间": alarm.latest_time
            })

        alarm_df = pd.DataFrame(alarm_data)

        # Sort by alarm ID
        alarm_df = alarm_df.sort_values(by=['告警ID'])

        # Color coding by level
        def color_level(val):
            if val == "紧急":
                return 'background-color: #ff4444; color: white'
            elif val == "重要":
                return 'background-color: #ff8800; color: white'
            elif val == "次要":
                return 'background-color: #ffbb33; color: black'
            elif val == "提示":
                return 'background-color: #00C851; color: white'
            else:
                return ''

        styled_df = alarm_df.style.applymap(color_level, subset=['级别'])
        st.dataframe(styled_df, use_container_width=True)

        # Show detailed alarm information
        with st.expander("查看详细告警信息"):
            for alarm in engine.alarms:
                with st.container():
                    st.markdown(f"""
                    **告警ID**: {alarm.alarm_id} | **级别**: {alarm.level} | **名称**: {alarm.name}

                    **告警源**: {alarm.source} | **定位信息**: {alarm.location}

                    **发生时间**: {alarm.latest_time}

                    **逻辑说明**: {alarm.logic_explanation}
                    """)
                    st.divider()

        # Export functionality
        col1, col2 = st.columns([1, 4])
        with col1:
            if st.button("导出告警到CSV"):
                csv = alarm_df.to_csv(index=False, encoding='utf-8-sig')
                st.download_button(
                    label="下载CSV文件",
                    data=csv,
                    file_name=f"otn_alarms_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
                    mime="text/csv"
                )
    else:
        st.info("没有告警生成。请运行仿真查看告警传播。")

    # Scenario Details
    with st.expander("📖 故障场景详情"):
        scenario_info = []
        for sid, scenario in engine.fault_scenarios.items():
            scenario_info.append({
                "场景ID": sid,
                "场景名称": scenario.name,
                "描述": scenario.description,
                "主要告警": ", ".join(scenario.primary_alarms),
                "下游告警(AIS)": ", ".join(scenario.derived_downstream),
                "上游告警(BDI)": ", ".join(scenario.derived_upstream)
            })

        scenario_df = pd.DataFrame(scenario_info)
        st.dataframe(scenario_df, use_container_width=True)

# ---------------------------------------------------------------------------
# Manual Configuration Mode (New)
# ---------------------------------------------------------------------------

def _init_manual_state():
    """Initialize session state for manual configuration mode."""
    if "manual_state" not in st.session_state:
        st.session_state.manual_state = {
            "nodes": {},
            "spans": [],
            "services": [],
            "wavelength_usage": {},
            "odu4_usage": {},
            "real_engine": None,
            "network_graph": None,
            "topology_ready": False,
            "alarms": [],
            "alarm_records": [],
        }


def build_manual_topology(manual_state: dict) -> tuple:
    """
    Build real NetworkGraph and OTNSimulationEngine from manual configuration.
    Returns (network_graph, engine).
    """
    ng = NetworkGraph()
    ng.graph = nx.Graph()
    ng.nodes = {}
    ng.links = {}

    # Build nodes with NetworkElements
    for node_id, info in manual_state["nodes"].items():
        lat = info.get("lat", 0.0)
        lon = info.get("lon", 0.0)
        node_type = info.get("node_type", "OADM")
        capacity = info.get("capacity", 40)

        real_node = RealNode(node_id=node_id, node_type=node_type,
                             location=(lat, lon), capacity=capacity)
        real_node.network_element = NetworkElement(ne_id=node_id)

        rack_config = info.get("rack_config", get_default_rack())
        slots = list(rack_config.keys())
        real_node.network_element.add_shelf(0, slots, BOARD_TYPES)

        # Overwrite slot contents to match manual config exactly
        for slot_num, slot_data in rack_config.items():
            real_node.network_element.shelves[0]["slots"][slot_num] = {
                "board_type": slot_data.get("board_type", "TNK3SLO1"),
                "ports": []
            }
            for port_cfg in slot_data.get("ports", []):
                real_node.network_element.shelves[0]["slots"][slot_num]["ports"].append(
                    {"port_id": port_cfg.get("port_id", "1"),
                     "port_type": port_cfg.get("port_type", "OUT"),
                     "sub_port": port_cfg.get("sub_port"),
                     "layer": port_cfg.get("layer")}
                )

        ng.nodes[node_id] = real_node
        ng.graph.add_node(node_id, node_type=node_type,
                          latitude=lat, longitude=lon, capacity=capacity)

    # Build spans (OpticalSpan)
    for s in manual_state["spans"]:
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
                dispersion=s.get("dispersion", 17.0)
            ),
            rx_fiber=OpticalFiber(
                direction="RX",
                cable_type="GYTA53-24B1.3",
                fiber_type="G.652.D",
                core_id=s["rx_core"],
                length=s["distance"],
                attenuation=s.get("attenuation", 0.22),
                dispersion=s.get("dispersion", 17.0)
            )
        )
        ng.links[s["span_id"]] = span
        ng.graph.add_edge(s["node1"], s["node2"],
                         link_id=s["span_id"],
                         distance=s["distance"],
                         fiber_type=s.get("fiber_type", "G.652.D"),
                         capacity=s.get("capacity", 2))

    # Create engine and inject manual network
    engine = RealOTNSimulationEngine()
    engine.network_graph = ng
    engine.propagator.network_graph_wrapper = ng
    engine.current_network = ng.graph

    # Register services manually into ServiceManager
    sm = engine.service_manager
    sm.clear_all_services()
    for svc in manual_state["services"]:
        path_seq = svc["path_sequence"]
        service = RealServicePath(
            service_id=svc["service_id"],
            path_sequence=path_seq,
            source=svc["source"],
            target=svc["target"],
            assigned_wavelength=svc.get("assigned_wavelength"),
            odu4_container_index=svc.get("odu4_container_index")
        )
        sm.services[svc["service_id"]] = service
        # Update usage maps
        edges = [(path_seq[i], path_seq[i + 1]) for i in range(len(path_seq) - 1)]
        for u, v in edges:
            if svc.get("assigned_wavelength"):
                sm.wavelength_usage[(u, v, svc["assigned_wavelength"])] = svc["assigned_wavelength"]
            if svc.get("odu4_container_index") is not None:
                sm.odu4_usage[(u, v, svc["odu4_container_index"])] = svc["odu4_container_index"]

    return ng, engine


def run_manual_config_wizard():
    """Render the 4-phase manual configuration wizard."""
    _init_manual_state()
    state = st.session_state.manual_state

    st.title("🔧 人工网管配置模式")
    st.caption("分阶段完成站点、机框、光缆、波道的配置，并运行故障仿真")

    tabs = st.tabs(["阶段1: 站点创建", "阶段2: 机框配置", "阶段3: 光缆连接", "阶段4: 波长配置与仿真"])

    # ================= Phase 1: NE Creation =================
    with tabs[0]:
        st.subheader("阶段1：网元创建与类型指定")
        c1, c2 = st.columns([1, 2])
        with c1:
            with st.container(border=True):
                node_type = st.selectbox("网元类型", ["OADM", "OXC", "ROADM", "HUB"], key="mc_node_type")
                node_id = st.text_input("网元 ID", value=f"NE{len(state['nodes']) + 1}", key="mc_node_id")
                col_lat, col_lon = st.columns(2)
                with col_lat:
                    lat = st.number_input("纬度", value=37.77, format="%.4f", key="mc_lat")
                with col_lon:
                    lon = st.number_input("经度", value=-122.41, format="%.4f", key="mc_lon")
                shelf_count = st.slider("子架数量", 1, 16, 1, key="mc_shelf_count")

                if st.button("添加网元", key="mc_add_node"):
                    if node_id in state["nodes"]:
                        st.warning(f"网元 {node_id} 已存在")
                    else:
                        # Initialize default rack config for all 16 slots
                        default_rack = get_default_rack()
                        state["nodes"][node_id] = {
                            "node_type": node_type,
                            "lat": lat,
                            "lon": lon,
                            "capacity": 40,
                            "shelf_count": shelf_count,
                            "rack_config": default_rack,
                        }
                        st.success(f"已添加网元 {node_id}")
                        st.rerun()

        with c2:
            if state["nodes"]:
                node_df = []
                for nid, info in state["nodes"].items():
                    node_df.append({
                        "网元ID": nid,
                        "类型": info["node_type"],
                        "纬度": info["lat"],
                        "经度": info["lon"],
                        "子架数": info.get("shelf_count", 1)
                    })
                st.dataframe(node_df, use_container_width=True)

                remove_nid = st.selectbox("删除网元", [""] + list(state["nodes"].keys()), key="mc_remove_node")
                if remove_nid and st.button("确认删除", key="mc_confirm_del_node"):
                    state["nodes"].pop(remove_nid, None)
                    # Also remove related spans
                    state["spans"] = [s for s in state["spans"]
                                      if s["node1"] != remove_nid and s["node2"] != remove_nid]
                    # And related services
                    state["services"] = [svc for svc in state["services"]
                                         if remove_nid not in svc.get("path_sequence", [])]
                    st.rerun()
            else:
                st.info("尚未创建网元，请在左侧表单添加")

    # ================= Phase 2: Rack Config =================
    with tabs[1]:
        st.subheader("阶段2：机框展开图与板卡配置")
        if not state["nodes"]:
            st.info("请先完成阶段1的网元创建")
        else:
            from ui.rack_visualizer import render_rack_config
            node_ids = sorted(state["nodes"].keys())
            selected_node = st.selectbox("选择要配置的网元", node_ids, key="mc_rack_node")

            current_rack = state["nodes"][selected_node].get("rack_config", get_default_rack())
            updated_rack = render_rack_config(
                selected_node,
                current_rack,
                key_prefix="mc_rack"
            )
            state["nodes"][selected_node]["rack_config"] = updated_rack

    # ================= Phase 3: Cable Config =================
    with tabs[2]:
        st.subheader("阶段3：双纤光缆连接")
        if len(state["nodes"]) < 2:
            st.info("请至少创建两个网元")
        else:
            updated_spans = render_cable_config(
                state["nodes"],
                state["spans"],
                key_prefix="mc_span"
            )
            state["spans"] = updated_spans
            render_span_visualization(state["nodes"], state["spans"])

    # ================= Phase 4: Lambda + Simulation =================
    with tabs[3]:
        st.subheader("阶段4：业务波道分配与故障仿真")
        if len(state["nodes"]) < 2 or not state["spans"]:
            st.info("请完成阶段1和阶段3后再进行波长配置")
        else:
            services, w_usage, o_usage = render_lambda_assignment(
                state["nodes"],
                state["spans"],
                state["services"],
                state["wavelength_usage"],
                state["odu4_usage"],
                key_prefix="mc_lambda"
            )
            state["services"] = services
            state["wavelength_usage"] = w_usage
            state["odu4_usage"] = o_usage

            st.divider()

            # Build topology button
            col_build, col_export = st.columns(2)
            with col_build:
                if st.button("完成配置并生成拓扑", type="primary", key="mc_build"):
                    ng, engine = build_manual_topology(state)
                    state["network_graph"] = ng
                    state["real_engine"] = engine
                    state["topology_ready"] = True
                    state["alarms"] = []
                    state["alarm_records"] = []
                    st.success("拓扑生成完成！可以选择故障场景进行仿真")
                    st.rerun()

            with col_export:
                if st.button("导出拓扑 JSON", key="mc_export"):
                    topo_json = export_manual_topology(state)
                    filepath = save_topology_to_file(topo_json)
                    st.success(f"拓扑已导出: {filepath}")

            # Simulation controls
            if state.get("topology_ready") and state["real_engine"]:
                st.markdown("#### 故障注入与仿真")
                engine = state["real_engine"]

                # Target selection
                target_options = []
                target_options.extend([(f"节点: {nid}", "node", nid) for nid in state["nodes"]])
                target_options.extend([
                    (f"光缆: {s['span_id']} ({s['node1']}—{s['node2']})", "span", s["span_id"])
                    for s in state["spans"]
                ])

                target_labels = [t[0] for t in target_options]
                selected_target_idx = st.selectbox("选择故障对象", range(len(target_labels)),
                                                   format_func=lambda i: target_labels[i],
                                                   key="mc_target")
                _, target_kind, target_value = target_options[selected_target_idx]

                # Scenario selection
                scenario_list = engine.list_all_scenarios()
                scenario_options = [(f"{s['id']}: {s['name']}", s["id"]) for s in scenario_list]
                scenario_labels = [s[0] for s in scenario_options]
                scenario_ids = [s[1] for s in scenario_options]
                sel_scenario_idx = st.selectbox("选择故障场景", range(len(scenario_labels)),
                                                format_func=lambda i: scenario_labels[i],
                                                key="mc_scenario")
                scenario_id = scenario_ids[sel_scenario_idx]

                c_run, c_clear = st.columns(2)
                with c_run:
                    if st.button("运行仿真", type="primary", key="mc_run_sim"):
                        target_node = target_value if target_kind == "node" else None
                        target_edge = None
                        if target_kind == "span":
                            span = state["network_graph"].links.get(target_value)
                            if span:
                                target_edge = (span.node1, span.node2)

                        request = SimulationRequest(
                            scenario_id=scenario_id,
                            target_node=target_node,
                            target_edge=target_edge,
                            service_count=0
                        )
                        result = engine.execute_simulation(request)
                        if result.success:
                            state["alarms"] = result.generated_alarms
                            # Convert to records
                            from config.config import GeneratorConfig
                            cfg = GeneratorConfig()
                            collector = DataCollector(cfg)
                            step_time = datetime.now().strftime("%Y/%m/%d %H:%M")
                            records = collector.collect_from_events(
                                result.generated_alarms,
                                topology_id=f"Manual_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
                                step_time=step_time,
                                scenario_id=scenario_id
                            )
                            state["alarm_records"] = records
                            st.success(f"仿真完成！生成 {len(result.generated_alarms)} 条告警")
                        else:
                            st.error(f"仿真失败: {result.error_message}")
                        st.rerun()

                with c_clear:
                    if st.button("清除告警", key="mc_clear_alarms"):
                        state["alarms"] = []
                        state["alarm_records"] = []
                        if engine:
                            engine.propagator.reset_simulation()
                        st.rerun()

                # Alarm display
                if state["alarm_records"]:
                    st.markdown("#### 告警结果")
                    alarm_data = []
                    for rec in state["alarm_records"]:
                        alarm_data.append({
                            "告警级别": rec.alarm_level,
                            "告警名称": rec.alarm_name,
                            "设备": rec.device,
                            "定位信息": rec.location_info,
                            "最近发生时间": rec.occur_time,
                        })
                    alarm_df = pd.DataFrame(alarm_data)
                    st.dataframe(alarm_df, use_container_width=True)

                    # Export CSV
                    csv = alarm_df.to_csv(index=False, encoding="utf-8-sig")
                    st.download_button(
                        label="导出告警 CSV",
                        data=csv,
                        file_name=f"manual_alarms_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
                        mime="text/csv"
                    )

                    with st.expander("查看详细告警信息"):
                        for rec in state["alarm_records"]:
                            st.markdown(f"""
                            **{rec.alarm_name}** | **{rec.alarm_level}** | 设备: `{rec.device}`

                            定位信息: `{rec.location_info}`

                            时间: {rec.occur_time}
                            """)
                            st.divider()


# ---------------------------------------------------------------------------
# Main entry point with mode switch
# ---------------------------------------------------------------------------
def main():
    config_mode = st.radio(
        "配置模式",
        ["自动生成（原有）", "人工网管配置（新增）"],
        horizontal=True,
        key="global_config_mode"
    )
    if config_mode == "自动生成（原有）":
        run_auto_mode()
    else:
        run_manual_config_wizard()


if __name__ == "__main__":
    main()