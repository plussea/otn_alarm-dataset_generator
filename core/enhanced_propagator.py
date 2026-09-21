"""
Enhanced OTN Fault Simulation Engine
Implements comprehensive fault injection and alarm propagation based on the 20 scenarios
"""

import networkx as nx
import time
import random
import zlib
from typing import Dict, List, Tuple, Optional, Any, Set
import json

from .service_manager import ServiceManager
from .scenario_registry import (
    EnhancedAlarmType, AlarmSeverity, FaultScenario, SCENARIOS, ALARM_CODES,
)

__all__ = [
    # Re-exported from core.scenario_registry (single source of truth)
    "EnhancedAlarmType", "AlarmSeverity", "FaultScenario", "SCENARIOS",
    "ALARM_CODES",
    # Defined here
    "EnhancedAlarmEvent", "EnhancedAlarmPropagator",
]


def _stable_hash(value: str) -> int:
    """Deterministic hash (built-in hash() is randomized per process)."""
    return zlib.crc32(str(value).encode("utf-8"))


class EnhancedAlarmEvent:
    """Enhanced alarm event with comprehensive information"""

    def __init__(self, timestamp: float, node_id: str, alarm_type: EnhancedAlarmType,
                 severity: AlarmSeverity, cause: str, scenario_id: str = None,
                 service_id: Optional[str] = None, edge: Optional[Tuple[str, str]] = None,
                 is_primary: bool = False, propagation_level: int = 0,
                 suppressed_by: Optional[EnhancedAlarmType] = None,
                 location_info: Optional[str] = None,
                 fiber_direction: Optional[str] = None,
                 span_id: Optional[str] = None,
                 event_id: Optional[str] = None,
                 chain_id: Optional[str] = None,
                 parent_alarm_id: Optional[str] = None,
                 event_kind: str = "raise",
                 evidence: Optional[Dict[str, Any]] = None):
        self.timestamp = timestamp
        self.node_id = node_id
        self.alarm_type = alarm_type
        self.severity = severity
        self.cause = cause
        self.scenario_id = scenario_id
        self.service_id = service_id
        self.edge = edge
        self.is_primary = is_primary  # True for root cause alarms
        self.propagation_level = propagation_level
        self.suppressed_by = suppressed_by
        self.location_info = location_info
        self.fiber_direction = fiber_direction
        self.span_id = span_id
        # Ground-truth linkage fields (Phase 1: truth-first rebuild)
        self.event_id = event_id          # Deterministic id within one scenario run
        self.chain_id = chain_id          # Propagation chain this alarm belongs to
        self.parent_alarm_id = parent_alarm_id  # Event that directly caused this alarm
        # Event kind: raise (new), clear (recovered), duplicate (intermittent re-raise)
        self.event_kind = event_kind
        # Derivation evidence for state-driven alarms: which measured quantity
        # crossed which threshold (e.g. {"quantity": "rx_power_dbm",
        # "measured": -31.2, "los_threshold": -28.0, ...}). None for template alarms.
        self.evidence = evidence
        # Minutes offset relative to the step time (set by long-tail executor)
        self.occur_offset_min = 0

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON export"""
        return {
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.timestamp)),
            "node_id": self.node_id,
            "alarm_type": self.alarm_type.value,
            "severity": self.severity.value,
            "cause": self.cause,
            "scenario_id": self.scenario_id or "",
            "service_id": self.service_id or "",
            "edge": f"{self.edge[0]}-{self.edge[1]}" if self.edge else "",
            "is_primary": self.is_primary,
            "propagation_level": self.propagation_level,
            "suppressed_by": self.suppressed_by.value if self.suppressed_by else "",
            "alarm_code": self.get_alarm_code(),
            "event_id": self.event_id or "",
            "chain_id": self.chain_id or "",
            "parent_alarm_id": self.parent_alarm_id or "",
            "event_kind": self.event_kind,
            "evidence": self.evidence or {}
        }

    def get_alarm_code(self) -> str:
        """Get the numeric alarm code (table lives in core.scenario_registry.ALARM_CODES)"""
        return ALARM_CODES.get(self.alarm_type.value, "000000")

class EnhancedAlarmPropagator:
    """Enhanced alarm propagation engine implementing 20 fault scenarios"""

    def __init__(self, network_graph_wrapper=None, rng: Optional[random.Random] = None):
        """Initialize the enhanced alarm propagator

        rng: injectable randomness source; None falls back to the global
        ``random`` module (legacy behavior).
        """
        self.alarm_log: List[EnhancedAlarmEvent] = []
        # Scenario definitions live in core.scenario_registry (single source of truth)
        self.active_scenarios: Dict[str, FaultScenario] = SCENARIOS
        self.simulation_start_time = time.time()
        self.suppression_rules = self._init_suppression_rules()
        self.network_graph_wrapper = network_graph_wrapper
        # Per-run event sequence for deterministic event ids
        self._event_seq = 0
        # Actual injection point of the last simulated scenario (read by the engine)
        self.last_injection: Dict[str, Any] = {"target_node": None, "target_edge": None}
        self.rng = rng if rng is not None else random

    def _next_event_id(self, scenario_id: str) -> str:
        """Return the next deterministic event id for the current scenario run"""
        self._event_seq += 1
        return f"{scenario_id}-{self._event_seq:03d}"

    def _init_suppression_rules(self) -> Dict[EnhancedAlarmType, List[EnhancedAlarmType]]:
        """Initialize alarm suppression rules"""
        return {
            EnhancedAlarmType.OTS_LOS: [
                EnhancedAlarmType.OMS_LOS_P, EnhancedAlarmType.OCH_LOS_P,
                EnhancedAlarmType.R_SLIP, EnhancedAlarmType.R_OOF
            ],
            EnhancedAlarmType.OMS_LOS_P: [
                EnhancedAlarmType.OCH_LOS_P
            ],
            EnhancedAlarmType.IN_PWR_HIGH: [
                EnhancedAlarmType.B1_EXC
            ],
            EnhancedAlarmType.BUS_ERR: [
                EnhancedAlarmType.COMMUN_FAIL
            ]
        }

    def reset_simulation(self):
        """Reset the simulation state"""
        self.alarm_log.clear()
        self.simulation_start_time = time.time()

    def _enrich_alarm(self, alarm: EnhancedAlarmEvent,
                      service_manager: ServiceManager):
        """Enrich alarm with hierarchical location info if not already set."""
        if alarm.location_info:
            return

        if not self.network_graph_wrapper:
            return

        ne = self.network_graph_wrapper.get_node_ne(alarm.node_id)
        if not ne:
            return

        sub_ports = ["OUT1/OUT2", "OUT11/OUT12", "IN1/IN2", "LINE1/LINE2"]

        # Link alarms: point to fiber port
        if alarm.edge and alarm.span_id:
            span = self.network_graph_wrapper.links.get(alarm.span_id)
            if span:
                fiber = span.get_fiber_for_direction(alarm.edge[0], alarm.edge[1])
                if fiber:
                    slot = ((_stable_hash(alarm.span_id) % 16) + 1)
                    board = ne.shelves[0]["slots"].get(slot, {}).get("board_type", "TNK3SLO1")
                    port = "1"
                    sub_port = sub_ports[_stable_hash(alarm.span_id) % len(sub_ports)]
                    layer = "OCh"
                    alarm.location_info = ne.format_location(
                        0, slot, board, port, sub_port, layer
                    )
                    return

        # Node alarms with service context
        if alarm.service_id:
            service = service_manager.get_service(alarm.service_id)
            if service and alarm.node_id in service.path_sequence:
                loc = service.get_wavelength_location_for_node(alarm.node_id, ne)
                if loc:
                    alarm.location_info = loc
                    return
                loc = service.get_oduk_location_for_node(alarm.node_id, ne)
                if loc:
                    alarm.location_info = loc
                    return

        # Fallback for generic node alarms
        slot = ((_stable_hash(alarm.node_id) % 16) + 1)
        board = ne.shelves[0]["slots"].get(slot, {}).get("board_type", "TNK3SLO1")
        port = "1"
        sub_port = sub_ports[_stable_hash(alarm.node_id) % len(sub_ports)]
        alarm.location_info = ne.format_location(0, slot, board, port, sub_port)

    def simulate_scenario(self, scenario_id: str, network_graph: nx.Graph,
                         service_manager: ServiceManager,
                         target_node: Optional[str] = None,
                         target_edge: Optional[Tuple[str, str]] = None,
                         physical_context: Optional[Dict[str, Any]] = None) -> List[EnhancedAlarmEvent]:
        """
        Simulate a specific fault scenario

        Args:
            scenario_id: ID of the scenario to simulate (S01-S20)
            network_graph: Network topology graph
            service_manager: Service manager containing services
            target_node: Target node for the fault (for scenarios affecting specific nodes)
            target_edge: Target edge for the fault (for scenarios affecting links)
            physical_context: Measured physical state from PhysicalTwin
                (extract_context). When given for a physical scenario
                (S01/S02/S03/S05/S06/S07), alarms are derived from state
                thresholds instead of replaying the scenario template.

        Returns:
            List of generated EnhancedAlarmEvent objects
        """
        if scenario_id not in self.active_scenarios:
            print(f"Error: Unknown scenario ID {scenario_id}")
            return []

        scenario = self.active_scenarios[scenario_id]
        generated_alarms = []
        self._event_seq = 0  # Reset per-run event id sequence

        print(f"\n=== SCENARIO SIMULATION: {scenario.name} ({scenario_id}) ===")
        print(f"Root Cause: {scenario.root_cause}")
        print(f"Logic Rule: {scenario.logic_rule}")

        # Determine affected components based on the scenario's category
        # (categories are defined in core.scenario_registry)
        category = scenario.category
        if category == "link":  # Link-based scenarios
            if not target_edge:
                # Select random edge
                edges = list(network_graph.edges())
                if not edges:
                    print("Error: No edges available for link-based scenario")
                    return []
                target_edge = self.rng.choice(edges)

            generated_alarms.extend(self._simulate_link_scenario(
                scenario, target_edge, network_graph, service_manager,
                physical_context=physical_context
            ))

        elif category == "node":  # Node component scenarios
            if not target_node:
                # Select random node
                nodes = list(network_graph.nodes())
                if not nodes:
                    print("Error: No nodes available for node-based scenario")
                    return []
                target_node = self.rng.choice(nodes)

            generated_alarms.extend(self._simulate_node_scenario(
                scenario, target_node, network_graph, service_manager,
                physical_context=physical_context
            ))

        elif category == "system":  # System-level scenarios
            # S10 with a physical context surfaces on the resolved link
            # (ALC fail -> target power not reached on that span)
            if (scenario_id == "S10" and physical_context
                    and physical_context.get("link") and target_edge):
                generated_alarms.extend(self._simulate_link_scenario(
                    scenario, target_edge, network_graph, service_manager,
                    physical_context=physical_context
                ))
            else:
                generated_alarms.extend(self._simulate_system_scenario(
                    scenario, network_graph, service_manager
                ))

        elif category == "hw_sw":  # Hardware/Software scenarios
            if not target_node:
                nodes = list(network_graph.nodes())
                target_node = self.rng.choice(nodes) if nodes else None

            generated_alarms.extend(self._simulate_hw_sw_scenario(
                scenario, target_node, network_graph, service_manager
            ))

        elif category == "management":  # Management plane scenarios
            generated_alarms.extend(self._simulate_management_scenario(
                scenario, network_graph, service_manager
            ))

        elif category == "protocol":  # Protocol scenarios
            if not target_node and not target_edge:
                nodes = list(network_graph.nodes())
                edges = list(network_graph.edges())
                target_node = self.rng.choice(nodes) if nodes else None
                target_edge = self.rng.choice(edges) if edges else None

            generated_alarms.extend(self._simulate_protocol_scenario(
                scenario, target_node, target_edge, network_graph, service_manager
            ))

        # Record the actual injection point (may have been randomly selected above).
        # Only the field relevant to the scenario category is kept.
        if category == "link":  # Link-based
            self.last_injection = {"target_node": None, "target_edge": target_edge}
        elif category in ("node", "hw_sw"):  # Node-based
            self.last_injection = {"target_node": target_node, "target_edge": None}
        elif scenario_id == "S10" and physical_context and physical_context.get("link"):
            # S10 surfaced on a resolved link via the state-driven path
            self.last_injection = {"target_node": None, "target_edge": target_edge}
        elif category in ("system", "management"):  # System / management: no single target
            self.last_injection = {"target_node": None, "target_edge": None}
        else:  # Protocol scenarios use both components
            self.last_injection = {"target_node": target_node, "target_edge": target_edge}

        # Fallback: ensure every alarm carries an event id and a chain id
        for alarm in generated_alarms:
            if alarm.event_id is None:
                alarm.event_id = self._next_event_id(scenario_id)
            if alarm.chain_id is None and alarm.is_primary:
                alarm.chain_id = alarm.event_id

        # Enrich all alarms with location info
        for alarm in generated_alarms:
            self._enrich_alarm(alarm, service_manager)

        # Record the run in the alarm log (statistics / export read from here)
        self.alarm_log.extend(generated_alarms)

        print(f"Total Alarms Generated: {len(generated_alarms)}")
        print("=== SCENARIO SIMULATION COMPLETED ===\n")

        return generated_alarms

    def _simulate_link_scenario(self, scenario: FaultScenario, failed_edge: Tuple[str, str],
                               network_graph: nx.Graph, service_manager: ServiceManager,
                               physical_context: Optional[Dict[str, Any]] = None) -> List[EnhancedAlarmEvent]:
        """Simulate link-based fault scenarios"""
        generated_alarms = []

        # Phase 3: with a physical context, alarms are derived from the
        # measured link state instead of replaying the scenario template.
        primary_alarms = list(scenario.primary_alarms)
        gated_derivatives: List[EnhancedAlarmType] = []
        propagate_services = True
        if physical_context is not None:
            link_state = physical_context.get("link") or physical_context.get("representative_link")
            if link_state is not None:
                gated = self._gate_link_scenario(scenario.scenario_id, physical_context)
                if gated is None:
                    print("Physical state shows no symptom on the target link: no alarms raised")
                    return generated_alarms
                primary_alarms, gated_derivatives, propagate_services = gated

        # Get services using this edge
        affected_services = service_manager.get_services_using_edge(failed_edge)
        print(f"Affected Services: {len(affected_services)}")

        # Generate primary alarms on the affected nodes. With a directional
        # physical context the fault lives on the strand carrying
        # failed_edge[0] -> failed_edge[1], so only the receiving end sees it;
        # without one, keep the legacy both-endpoints placement.
        fault_direction = (physical_context or {}).get("direction")
        if fault_direction:
            primary_nodes = [failed_edge[1]] * max(1, len(primary_alarms))
        else:
            primary_nodes = [failed_edge[0], failed_edge[1]]

        # Determine span and fiber direction for link alarms
        span = None
        if self.network_graph_wrapper:
            span = self.network_graph_wrapper.get_span_for_edge(failed_edge)

        for i, alarm_type in enumerate(primary_alarms):
            node_id = primary_nodes[i % len(primary_nodes)]

            direction = None
            if span:
                other_node = failed_edge[1] if node_id == failed_edge[0] else failed_edge[0]
                fiber = span.get_fiber_for_direction(node_id, other_node)
                direction = fiber.direction if fiber else None

            alarm = EnhancedAlarmEvent(
                timestamp=time.time() + i * 0.1,  # Stagger timestamps
                node_id=node_id,
                alarm_type=alarm_type,
                severity=AlarmSeverity.CRITICAL if alarm_type in [EnhancedAlarmType.OTS_LOS, EnhancedAlarmType.OSC_LOS] else AlarmSeverity.MAJOR,
                cause=self._state_aware_cause(scenario, failed_edge, physical_context),
                scenario_id=scenario.scenario_id,
                edge=failed_edge,
                is_primary=True,
                fiber_direction=direction,
                span_id=span.span_id if span else None,
                event_id=self._next_event_id(scenario.scenario_id)
            )
            alarm.chain_id = alarm.event_id  # Primary alarms are chain roots
            generated_alarms.append(alarm)
            print(f"Primary Alarm: {node_id} -> {alarm_type.value}")

        # Gated derivative alarms (e.g. BEFFEC_EXC when the measured OSNR
        # collapses under S02) — raised at the receiving end of the link
        root_event = generated_alarms[0] if generated_alarms else None
        for alarm_type in gated_derivatives:
            alarm = EnhancedAlarmEvent(
                timestamp=time.time() + len(primary_alarms) * 0.1,
                node_id=failed_edge[1],
                alarm_type=alarm_type,
                severity=self._get_alarm_severity(alarm_type),
                cause=f"State-derived derivative from {scenario.root_cause}",
                scenario_id=scenario.scenario_id,
                edge=failed_edge,
                is_primary=False,
                propagation_level=1,
                event_id=self._next_event_id(scenario.scenario_id),
                chain_id=root_event.chain_id if root_event else None,
                parent_alarm_id=root_event.event_id if root_event else None
            )
            generated_alarms.append(alarm)
            print(f"Derivative Alarm: {failed_edge[1]} -> {alarm_type.value}")

        # Propagate to affected services
        if propagate_services:
            for service in affected_services:
                service_alarms = self._propagate_service_fault(
                    scenario, service, failed_edge, network_graph,
                    root_event=root_event, directional=bool(fault_direction)
                )
                generated_alarms.extend(service_alarms)
                if service_alarms:
                    service.status = "FAILED"

        # Attach derivation evidence to state-gated alarms (which measured
        # quantity crossed which threshold — high-value training annotation)
        if physical_context is not None:
            ctx_link = physical_context.get("link") or physical_context.get("representative_link")
            if ctx_link is not None:
                for alarm in generated_alarms:
                    if alarm.evidence is None:
                        alarm.evidence = self._state_evidence(
                            alarm.alarm_type, ctx_link,
                            physical_context.get("thresholds") or {}
                        )

        # Apply suppression rules only after every alarm (including
        # propagated derivatives) exists — otherwise the suppressed types
        # never match and the rules are dead logic. Match by same node OR
        # same failed edge: an OTS-level LOS on a span explains the
        # OMS/OCh-level indications reported downstream along that span.
        for alarm in generated_alarms:
            if alarm.alarm_type in self.suppression_rules:
                suppressed_types = self.suppression_rules[alarm.alarm_type]
                for suppressed_type in suppressed_types:
                    # Mark any matching derivative alarms as suppressed
                    for other_alarm in generated_alarms:
                        if other_alarm.alarm_type != suppressed_type:
                            continue
                        same_node = other_alarm.node_id == alarm.node_id
                        same_edge = (alarm.edge is not None
                                     and other_alarm.edge == alarm.edge)
                        if same_node or same_edge:
                            other_alarm.suppressed_by = alarm.alarm_type

        return generated_alarms

    @staticmethod
    def _newly_affected_channels(link: Dict[str, Any], baseline: Dict[str, Any]) -> set:
        """Channels that newly crossed a threshold vs baseline (stage A).

        Both link dicts carry a "channels" classification from the twin's
        per-channel model ({los/low/high/osnr_hard/osnr_warn -> [Ch..]}).
        """
        affected = set()
        for cls_key in ("los", "low", "high", "osnr_hard", "osnr_warn"):
            cur = set(link["channels"].get(cls_key, []))
            was = set(baseline["channels"].get(cls_key, []))
            affected |= cur - was
        return affected

    @staticmethod
    def _service_hit_by_channel(service, node: str,
                                channel_impact: Dict[str, set]) -> bool:
        """Channel-selective service gating (stage A): a service counts as
        hit by a node fault only if its assigned DWDM channel newly crossed
        a threshold on one of the service's own incident links at the node.

        Conservative fallbacks: no wavelength assigned, or no channel data
        for the service's incident links -> treated as hit (legacy behavior).
        """
        if not channel_impact:
            return True
        channel = getattr(service, "assigned_wavelength", None)
        if not channel:
            return True
        path = service.path_sequence
        if node not in path:
            return False
        idx = path.index(node)
        neighbors = [path[idx - 1] if idx > 0 else None,
                     path[idx + 1] if idx < len(path) - 1 else None]
        touched = []
        for nbr in neighbors:
            if nbr is None:
                continue
            link_id = "-".join(sorted([str(node), str(nbr)]))
            if link_id in channel_impact:
                touched.append(channel_impact[link_id])
        if not touched:
            return True
        return any(channel in impacted for impacted in touched)

    @staticmethod
    def _state_worsened(link: Dict[str, Any], baseline: Dict[str, Any]) -> bool:
        """True when the impaired state crosses a threshold the baseline did
        not (new LOS / too-low / too-high / OSNR warn-or-collapse), or the
        link status regressed. A mere rx drop within tolerance is benign."""
        lc, bc = link["checks"], baseline["checks"]
        return (link["status"] != baseline["status"]
                or (lc["is_los"] and not bc["is_los"])
                or (lc["is_too_low"] and not bc["is_too_low"])
                or (lc["is_too_high"] and not bc["is_too_high"])
                or (lc["osnr_collapsed"] and not bc["osnr_collapsed"])
                or (lc["osnr_warning"] and not bc["osnr_warning"]))

    def _gate_link_scenario(self, scenario_id: str, physical_context: Dict[str, Any]
                            ) -> Optional[Tuple[List[EnhancedAlarmType], List[EnhancedAlarmType], bool]]:
        """
        Derive (primary alarms, derivative alarms, propagate-to-services)
        for a link-surface physical scenario from the measured link state.
        Returns None when the state shows no symptom worth alarming.
        """
        T = EnhancedAlarmType
        link_state = physical_context.get("link") or physical_context.get("representative_link")
        checks = link_state["checks"]
        is_los = checks["is_los"]

        if scenario_id == "S01":  # Fiber cut: signal is gone by construction
            return ([T.OTS_LOS, T.OSC_LOS], [], True)

        if scenario_id == "S02":  # Line attenuation high
            if is_los:  # attenuation so severe the signal is effectively lost
                return ([T.OTS_LOS, T.OSC_LOS], [], True)
            if checks["is_too_low"]:
                derivatives = []
                if checks["osnr_collapsed"]:
                    derivatives.append(T.BEFFEC_EXC)
                elif checks["osnr_warning"]:
                    derivatives.append(T.OSNR_WARNING)
                return ([T.IN_PWR_LOW], derivatives, False)
            if checks["osnr_collapsed"]:
                return ([T.BEFFEC_EXC], [], False)
            if checks["osnr_warning"]:
                return ([T.OSNR_WARNING], [], False)
            return None  # mild attenuation: no symptom

        if scenario_id == "S03":  # Input power overload
            if checks["is_too_high"]:
                return ([T.IN_PWR_HIGH, T.SUM_INPWR_HI], [T.B1_EXC], False)
            return None  # within receiver range: no symptom

        if scenario_id == "S10":  # ALC fail: control-loop alarms are intrinsic
            return ([T.ALC_ADJUST_FAIL], [T.OA_GAIN_NOT_ACHIEVED, T.VOADATA_MIS], is_los)

        return None  # no template for this scenario id

    @staticmethod
    def _state_evidence(alarm_type: "EnhancedAlarmType", link_state: Dict[str, Any],
                        thresholds: Dict[str, Any]) -> Dict[str, Any]:
        """Structured derivation evidence: which quantity crossed which threshold.
        Reports the measured telemetry value (stage D) when available."""
        t = thresholds or {}
        T = EnhancedAlarmType
        osnr = link_state.get("osnr_meas_dbm", link_state["osnr_db"])
        rx = link_state.get("rx_power_meas_dbm", link_state["rx_power_dbm"])
        if alarm_type in (T.BEFFEC_EXC, T.OSNR_WARNING, T.B1_EXC):
            return {"quantity": "osnr_db", "measured": osnr,
                    "hard_threshold": t.get("osnr_hard_db"),
                    "warn_threshold": t.get("osnr_warn_db")}
        return {"quantity": "rx_power_dbm", "measured": rx,
                "los_threshold": t.get("rx_power_los_dbm"),
                "low_threshold": t.get("rx_power_low_dbm"),
                "high_threshold": t.get("rx_power_high_dbm")}

    @staticmethod
    def _state_aware_cause(scenario: FaultScenario, failed_edge: Tuple[str, str],
                           physical_context: Optional[Dict[str, Any]]) -> str:
        """Cause string, enriched with measured values when available."""
        base = f"{scenario.root_cause} on link {failed_edge[0]}-{failed_edge[1]}"
        if not physical_context:
            return base
        link = physical_context.get("link") or physical_context.get("representative_link")
        if not link:
            return base
        return (f"{base} (rx_power={link['rx_power_dbm']} dBm, "
                f"osnr={link['osnr_db']} dB, status={link['status']})")

    def _simulate_node_scenario(self, scenario: FaultScenario, target_node: str,
                               network_graph: nx.Graph, service_manager: ServiceManager,
                               physical_context: Optional[Dict[str, Any]] = None) -> List[EnhancedAlarmEvent]:
        """Simulate node-based fault scenarios"""
        generated_alarms = []

        # Phase 3: for component scenarios (S04 mux/demux, S05 laser, S06 ALS,
        # S07 pump) the hardware-intrinsic primary alarms always fire, but
        # service impact and derivative alarms are derived from the measured
        # state of the affected link(s) *relative to baseline* (some links
        # may already be marginal without any fault).
        propagate_services = True
        state_derivatives: List[EnhancedAlarmType] = []
        gated_ctx_link = None
        channel_impact: Dict[str, set] = {}  # link_id -> newly affected channels
        if physical_context is not None and scenario.scenario_id in ("S04", "S05", "S06", "S07"):
            T = EnhancedAlarmType
            thresholds = physical_context.get("thresholds") or {}
            if scenario.scenario_id == "S04":
                link = physical_context.get("link")
                base = physical_context.get("baseline")
                if link is not None:
                    gated_ctx_link = link
                    degraded = base is not None and self._state_worsened(link, base)
                    propagate_services = degraded
                    if degraded:
                        state_derivatives.append(T.OCH_OCI)
                    if link["checks"]["is_too_low"]:
                        state_derivatives.append(T.OUT_PWR_LOW)
            else:  # S05 / S06 / S07: tx-power change hits every incident link
                pairs = [(l, b) for l, b in zip(physical_context.get("links", []),
                                                physical_context.get("baseline_links", []))
                         if b]
                propagate_services = any(self._state_worsened(l, b) for l, b in pairs)
                if any(l["checks"]["is_too_low"] and not b["checks"]["is_too_low"]
                       for l, b in pairs):
                    state_derivatives.append(T.OUT_PWR_LOW)
                if scenario.scenario_id == "S06":
                    state_derivatives.append(T.ALS_ACTIVE)
                # S07 gain cascade: downstream links keep an OSNR-only
                # penalty, so they can newly cross the OSNR warn threshold
                # even though their rx power is unchanged
                cascade_pairs = [(l, b) for l, b in
                                 zip(physical_context.get("cascade_links", []),
                                     physical_context.get("cascade_baseline_links", []))
                                 if b]
                if any(l["checks"]["osnr_warning"] and not b["checks"]["osnr_warning"]
                       for l, b in pairs + cascade_pairs):
                    state_derivatives.append(T.OSNR_WARNING)
                if (scenario.scenario_id == "S07" and
                        abs(physical_context.get("delta_db", 0.0)) >= thresholds.get("amp_gain_loss_warn_db", 3.0)):
                    state_derivatives.append(T.OA_LOW_GAIN)
                gated_ctx_link = physical_context.get("representative_link")
                # Stage A channel selectivity: a service through this node is
                # hit only if *its* DWDM channel newly crossed a threshold on
                # one of the service's incident links at the node
                channel_impact = {
                    l["link_id"]: self._newly_affected_channels(l, b)
                    for l, b in pairs if "channels" in l and "channels" in b
                }

        # Generate primary alarms on the target node
        for i, alarm_type in enumerate(scenario.primary_alarms):
            alarm = EnhancedAlarmEvent(
                timestamp=time.time() + i * 0.1,
                node_id=target_node,
                alarm_type=alarm_type,
                severity=self._get_alarm_severity(alarm_type),
                cause=f"{scenario.root_cause} on node {target_node}",
                scenario_id=scenario.scenario_id,
                is_primary=True,
                event_id=self._next_event_id(scenario.scenario_id)
            )
            alarm.chain_id = alarm.event_id  # Primary alarms are chain roots
            generated_alarms.append(alarm)
            print(f"Primary Alarm: {target_node} -> {alarm_type.value}")

        # State-derived derivative alarms (e.g. OUT_PWR_LOW when an incident
        # link's measured rx power actually dropped below the threshold)
        root_event = generated_alarms[0] if generated_alarms else None
        for alarm_type in state_derivatives:
            alarm = EnhancedAlarmEvent(
                timestamp=time.time() + len(scenario.primary_alarms) * 0.1,
                node_id=target_node,
                alarm_type=alarm_type,
                severity=self._get_alarm_severity(alarm_type),
                cause=f"State-derived derivative from {scenario.root_cause}",
                scenario_id=scenario.scenario_id,
                is_primary=False,
                propagation_level=1,
                event_id=self._next_event_id(scenario.scenario_id),
                chain_id=root_event.chain_id if root_event else None,
                parent_alarm_id=root_event.event_id if root_event else None
            )
            generated_alarms.append(alarm)
            print(f"Derivative Alarm: {target_node} -> {alarm_type.value}")

        # Get services passing through this node
        node_services = []
        for service in service_manager.get_all_services():
            if target_node in service.path_sequence:
                node_services.append(service)

        # Generate derivative alarms for affected services
        if propagate_services:
            for service in node_services:
                if not self._service_hit_by_channel(service, target_node, channel_impact):
                    continue
                service_alarms = self._propagate_node_fault(
                    scenario, service, target_node, network_graph,
                    root_event=root_event,
                    directional=physical_context is not None
                )
                generated_alarms.extend(service_alarms)

        # Attach derivation evidence to state-gated alarms
        if gated_ctx_link is not None:
            for alarm in generated_alarms:
                if alarm.evidence is None:
                    alarm.evidence = self._state_evidence(
                        alarm.alarm_type, gated_ctx_link,
                        (physical_context or {}).get("thresholds") or {}
                    )

        return generated_alarms

    def _simulate_system_scenario(self, scenario: FaultScenario,
                                 network_graph: nx.Graph, service_manager: ServiceManager) -> List[EnhancedAlarmEvent]:
        """Simulate system-wide fault scenarios"""
        generated_alarms = []

        # For system scenarios, affect all nodes or a subset
        nodes = list(network_graph.nodes())
        target_nodes = nodes if len(nodes) <= 5 else self.rng.sample(nodes, 5)

        for node_id in target_nodes:
            for i, alarm_type in enumerate(scenario.primary_alarms):
                alarm = EnhancedAlarmEvent(
                    timestamp=time.time() + len(target_nodes) * i * 0.1,
                    node_id=node_id,
                    alarm_type=alarm_type,
                    severity=self._get_alarm_severity(alarm_type),
                    cause=f"{scenario.root_cause} (system-wide issue)",
                    scenario_id=scenario.scenario_id,
                    is_primary=True
                )
                generated_alarms.append(alarm)
                print(f"System Alarm: {node_id} -> {alarm_type.value}")

        return generated_alarms

    def _simulate_hw_sw_scenario(self, scenario: FaultScenario, target_node: Optional[str],
                                network_graph: nx.Graph, service_manager: ServiceManager) -> List[EnhancedAlarmEvent]:
        """Simulate hardware/software fault scenarios"""
        generated_alarms = []

        if not target_node:
            return generated_alarms

        # Generate primary alarms
        for i, alarm_type in enumerate(scenario.primary_alarms):
            alarm = EnhancedAlarmEvent(
                timestamp=time.time() + i * 0.1,
                node_id=target_node,
                alarm_type=alarm_type,
                severity=self._get_alarm_severity(alarm_type),
                cause=f"{scenario.root_cause} on node {target_node}",
                scenario_id=scenario.scenario_id,
                is_primary=True,
                event_id=self._next_event_id(scenario.scenario_id)
            )
            alarm.chain_id = alarm.event_id  # Primary alarms are chain roots
            generated_alarms.append(alarm)
            print(f"HW/SW Alarm: {target_node} -> {alarm_type.value}")

        # Generate derivative alarms
        root_event = generated_alarms[-1] if generated_alarms else None
        for alarm_type in scenario.derivative_alarms:
            alarm = EnhancedAlarmEvent(
                timestamp=time.time() + len(scenario.primary_alarms) * 0.1,
                node_id=target_node,
                alarm_type=alarm_type,
                severity=self._get_alarm_severity(alarm_type),
                cause=f"Derivative alarm from {scenario.root_cause}",
                scenario_id=scenario.scenario_id,
                is_primary=False,
                propagation_level=1,
                event_id=self._next_event_id(scenario.scenario_id),
                chain_id=root_event.chain_id if root_event else None,
                parent_alarm_id=root_event.event_id if root_event else None
            )
            generated_alarms.append(alarm)
            print(f"Derivative Alarm: {target_node} -> {alarm_type.value}")

        return generated_alarms

    def _simulate_management_scenario(self, scenario: FaultScenario,
                                     network_graph: nx.Graph, service_manager: ServiceManager) -> List[EnhancedAlarmEvent]:
        """Simulate management plane fault scenarios"""
        generated_alarms = []

        # Management scenarios affect multiple nodes
        nodes = list(network_graph.nodes())
        affected_nodes = self.rng.sample(nodes, min(3, len(nodes)))

        for node_id in affected_nodes:
            for i, alarm_type in enumerate(scenario.primary_alarms):
                alarm = EnhancedAlarmEvent(
                    timestamp=time.time() + len(affected_nodes) * i * 0.1,
                    node_id=node_id,
                    alarm_type=alarm_type,
                    severity=self._get_alarm_severity(alarm_type),
                    cause=f"{scenario.root_cause} (management plane issue)",
                    scenario_id=scenario.scenario_id,
                    is_primary=True
                )
                generated_alarms.append(alarm)
                print(f"Management Alarm: {node_id} -> {alarm_type.value}")

        return generated_alarms

    def _simulate_protocol_scenario(self, scenario: FaultScenario, target_node: Optional[str],
                                  target_edge: Optional[Tuple[str, str]],
                                  network_graph: nx.Graph, service_manager: ServiceManager) -> List[EnhancedAlarmEvent]:
        """Simulate protocol-based fault scenarios"""
        generated_alarms = []

        # Determine affected components
        affected_components = []
        if target_node:
            affected_components.append(("node", target_node))
        if target_edge:
            affected_components.append(("edge", target_edge))

        if not affected_components:
            # Select random components
            nodes = list(network_graph.nodes())
            if nodes:
                affected_components.append(("node", self.rng.choice(nodes)))

        for comp_type, comp_id in affected_components:
            # Generate primary alarms
            for i, alarm_type in enumerate(scenario.primary_alarms):
                node_id = comp_id if comp_type == "node" else comp_id[0]

                alarm = EnhancedAlarmEvent(
                    timestamp=time.time() + i * 0.1,
                    node_id=node_id,
                    alarm_type=alarm_type,
                    severity=self._get_alarm_severity(alarm_type),
                    cause=f"{scenario.root_cause} on {comp_type} {comp_id}",
                    scenario_id=scenario.scenario_id,
                    edge=comp_id if comp_type == "edge" else None,
                    is_primary=True,
                    event_id=self._next_event_id(scenario.scenario_id)
                )
                alarm.chain_id = alarm.event_id  # Primary alarms are chain roots
                generated_alarms.append(alarm)
                print(f"Protocol Alarm: {node_id} -> {alarm_type.value}")

            # Generate derivative alarms
            root_event = generated_alarms[-1] if generated_alarms else None
            for alarm_type in scenario.derivative_alarms:
                node_id = comp_id if comp_type == "node" else comp_id[1]

                alarm = EnhancedAlarmEvent(
                    timestamp=time.time() + len(scenario.primary_alarms) * 0.1,
                    node_id=node_id,
                    alarm_type=alarm_type,
                    severity=self._get_alarm_severity(alarm_type),
                    cause=f"Protocol derivative alarm from {scenario.root_cause}",
                    scenario_id=scenario.scenario_id,
                    edge=comp_id if comp_type == "edge" else None,
                    is_primary=False,
                    propagation_level=1,
                    event_id=self._next_event_id(scenario.scenario_id),
                    chain_id=root_event.chain_id if root_event else None,
                    parent_alarm_id=root_event.event_id if root_event else None
                )
                generated_alarms.append(alarm)
                print(f"Protocol Derivative: {node_id} -> {alarm_type.value}")

        return generated_alarms

    def _propagate_service_fault(self, scenario: FaultScenario, service,
                                 failed_edge: Tuple[str, str],
                                 network_graph: nx.Graph,
                                 root_event: Optional[EnhancedAlarmEvent] = None,
                                 directional: bool = False) -> List[EnhancedAlarmEvent]:
        """Propagate fault through service path.

        AIS travels downstream (toward the service target); with a
        directional physical fault, BDI (OCH_BDI) travels back upstream
        toward the source on the intact reverse strand, and services whose
        flow runs opposite to the cut direction are unaffected (their strand
        is intact).
        """
        service_alarms = []

        # Find failure point in service path
        failure_point = service.get_failure_point(failed_edge)
        if not failure_point:
            return service_alarms

        # Directional alignment: the service's own orientation on the failed
        # edge must match the cut direction, otherwise this service's signal
        # travels on the intact strand
        if directional:
            path = service.path_sequence
            aligned = any((path[i], path[i + 1]) == tuple(failed_edge)
                          for i in range(len(path) - 1))
            if not aligned:
                return service_alarms

        # Get upstream and downstream slices
        upstream_nodes = service.get_upstream_slice(failure_point)
        downstream_nodes = service.get_downstream_slice(failure_point)

        print(f"Service {service.service_id} - Upstream: {upstream_nodes}, Downstream: {downstream_nodes}")

        # Chain identity: rooted at the primary alarm that caused this propagation
        chain_id = (f"{root_event.event_id}|{service.service_id}"
                    if root_event else f"{scenario.scenario_id}|{service.service_id}")

        # Generate downstream alarms (AIS propagation)
        for i, node in enumerate(downstream_nodes):
            alarm_type = EnhancedAlarmType.OMS_LOS_P if i == 0 else EnhancedAlarmType.OCH_LOS_P

            alarm = EnhancedAlarmEvent(
                timestamp=time.time() + (i + 1) * 0.1,
                node_id=node,
                alarm_type=alarm_type,
                severity=AlarmSeverity.MAJOR,
                cause=f"Downstream AIS propagation from {scenario.root_cause}",
                scenario_id=scenario.scenario_id,
                service_id=service.service_id,
                edge=failed_edge,
                is_primary=False,
                propagation_level=i + 1,
                event_id=self._next_event_id(scenario.scenario_id),
                chain_id=chain_id,
                parent_alarm_id=(root_event.event_id if i == 0 and root_event
                                 else (service_alarms[-1].event_id if i > 0 else None))
            )
            service_alarms.append(alarm)

        # Generate upstream alarms (BDI back-propagation on the intact
        # reverse strand), nearest upstream node first
        if directional:
            for i, node in enumerate(reversed(upstream_nodes)):
                alarm = EnhancedAlarmEvent(
                    timestamp=time.time() + (i + 1) * 0.1,
                    node_id=node,
                    alarm_type=EnhancedAlarmType.OCH_BDI,
                    severity=AlarmSeverity.MINOR,
                    cause=f"Upstream BDI back-propagation from {scenario.root_cause}",
                    scenario_id=scenario.scenario_id,
                    service_id=service.service_id,
                    edge=failed_edge,
                    is_primary=False,
                    propagation_level=i + 1,
                    event_id=self._next_event_id(scenario.scenario_id),
                    chain_id=chain_id,
                    parent_alarm_id=(root_event.event_id if i == 0 and root_event
                                     else (service_alarms[-1].event_id if service_alarms else None))
                )
                service_alarms.append(alarm)

        return service_alarms

    def _propagate_node_fault(self, scenario: FaultScenario, service,
                             failed_node: str, network_graph: nx.Graph,
                             root_event: Optional[EnhancedAlarmEvent] = None,
                             directional: bool = False) -> List[EnhancedAlarmEvent]:
        """Propagate node fault through service.

        The fault lives on the direction *leaving* the node (its
        transmitter), so services are always hit on their forward leg: AIS
        travels downstream; with a directional physical context, BDI
        (OCH_BDI) travels back upstream toward the source.
        """
        service_alarms = []

        # Find node position in service
        if failed_node not in service.path_sequence:
            return service_alarms

        node_index = service.path_sequence.index(failed_node)

        # Chain identity: rooted at the primary alarm that caused this propagation
        chain_id = (f"{root_event.event_id}|{service.service_id}"
                    if root_event else f"{scenario.scenario_id}|{service.service_id}")

        # Affect downstream services
        for i, node in enumerate(service.path_sequence[node_index + 1:]):
            alarm_type = EnhancedAlarmType.OCH_LOS_P

            alarm = EnhancedAlarmEvent(
                timestamp=time.time() + (i + 1) * 0.1,
                node_id=node,
                alarm_type=alarm_type,
                severity=AlarmSeverity.MAJOR,
                cause=f"Service disruption from node failure at {failed_node}",
                scenario_id=scenario.scenario_id,
                service_id=service.service_id,
                is_primary=False,
                propagation_level=i + 1,
                event_id=self._next_event_id(scenario.scenario_id),
                chain_id=chain_id,
                parent_alarm_id=(root_event.event_id if i == 0 and root_event
                                 else (service_alarms[-1].event_id if i > 0 else None))
            )
            service_alarms.append(alarm)

        # BDI back-propagation toward the source (nearest first)
        if directional:
            for i, node in enumerate(reversed(service.path_sequence[:node_index])):
                alarm = EnhancedAlarmEvent(
                    timestamp=time.time() + (i + 1) * 0.1,
                    node_id=node,
                    alarm_type=EnhancedAlarmType.OCH_BDI,
                    severity=AlarmSeverity.MINOR,
                    cause=f"Upstream BDI back-propagation from node failure at {failed_node}",
                    scenario_id=scenario.scenario_id,
                    service_id=service.service_id,
                    is_primary=False,
                    propagation_level=i + 1,
                    event_id=self._next_event_id(scenario.scenario_id),
                    chain_id=chain_id,
                    parent_alarm_id=(root_event.event_id if i == 0 and root_event
                                     else (service_alarms[-1].event_id if service_alarms else None))
                )
                service_alarms.append(alarm)

        return service_alarms

    def _get_alarm_severity(self, alarm_type: EnhancedAlarmType) -> AlarmSeverity:
        """Get severity level for alarm type"""
        critical_alarms = [
            EnhancedAlarmType.OTS_LOS, EnhancedAlarmType.OMS_LOS_P,
            EnhancedAlarmType.OCH_LOS_P, EnhancedAlarmType.BUS_ERR,
            EnhancedAlarmType.DBMS_ERROR
        ]

        major_alarms = [
            EnhancedAlarmType.IN_PWR_LOW, EnhancedAlarmType.IN_PWR_HIGH,
            EnhancedAlarmType.OTS_PMI, EnhancedAlarmType.BEFFEC_EXC,
            EnhancedAlarmType.MUT_LOS, EnhancedAlarmType.LSR_WILL_DIE,
            EnhancedAlarmType.PUMP_OFFLINE, EnhancedAlarmType.SWDL_COMMIT_FAIL,
            EnhancedAlarmType.NEID_CONFLICT
        ]

        if alarm_type in critical_alarms:
            return AlarmSeverity.CRITICAL
        elif alarm_type in major_alarms:
            return AlarmSeverity.MAJOR
        else:
            return AlarmSeverity.MINOR

    def get_alarm_statistics(self, alarms: Optional[List[EnhancedAlarmEvent]] = None) -> Dict[str, Any]:
        """Get comprehensive alarm statistics (per-run when alarms are passed,
        cumulative over the alarm log otherwise)"""
        if alarms is None:
            alarms = self.alarm_log
        if not alarms:
            return {
                "total_alarms": 0,
                "affected_nodes": 0,
                "affected_services": 0,
                "scenario_distribution": {},
                "severity_distribution": {},
                "primary_vs_derivative": {"primary": 0, "derivative": 0},
                "suppressed_alarms": 0
            }

        total_alarms = len(alarms)
        affected_nodes = len(set(alarm.node_id for alarm in alarms))
        affected_services = len(set(alarm.service_id for alarm in alarms if alarm.service_id))

        # Scenario distribution
        scenario_dist = {}
        for alarm in alarms:
            if alarm.scenario_id:
                scenario_dist[alarm.scenario_id] = scenario_dist.get(alarm.scenario_id, 0) + 1

        # Severity distribution
        severity_dist = {}
        for alarm in alarms:
            severity_dist[alarm.severity.value] = severity_dist.get(alarm.severity.value, 0) + 1

        # Primary vs derivative
        primary_count = sum(1 for alarm in alarms if alarm.is_primary)
        derivative_count = total_alarms - primary_count

        # Suppressed alarms
        suppressed_count = sum(1 for alarm in alarms if alarm.suppressed_by)

        return {
            "total_alarms": total_alarms,
            "affected_nodes": affected_nodes,
            "affected_services": affected_services,
            "scenario_distribution": scenario_dist,
            "severity_distribution": severity_dist,
            "primary_vs_derivative": {"primary": primary_count, "derivative": derivative_count},
            "suppressed_alarms": suppressed_count
        }

    def export_alarm_log(self) -> List[Dict[str, Any]]:
        """Export alarm log for JSON/CSV export"""
        return [alarm.to_dict() for alarm in self.alarm_log]

    def get_scenario_list(self) -> List[Dict[str, str]]:
        """Get list of all available scenarios"""
        return [
            {
                "id": scenario.scenario_id,
                "name": scenario.name,
                "root_cause": scenario.root_cause,
                "primary_alarms": [alarm.value for alarm in scenario.primary_alarms],
                "derivative_alarms": [alarm.value for alarm in scenario.derivative_alarms]
            }
            for scenario in self.active_scenarios.values()
        ]

    def __str__(self) -> str:
        return f"EnhancedAlarmPropagator: {len(self.alarm_log)} alarms logged, {len(self.active_scenarios)} scenarios available"