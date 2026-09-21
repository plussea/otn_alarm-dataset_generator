"""
Scenario Registry - single source of truth for scenario knowledge.

Holds the alarm-type enum, severity enum, FaultScenario dataclass, the 20
scenario definitions (S01-S20) with their dispatch category and physical
impairment mapping, the numeric alarm-code table, and derived exports
(ALL_SCENARIOS, SCENARIO_IMPAIRMENTS, STATE_GATED_SCENARIOS,
PHYSICAL_SCENARIOS, ELECTRICAL_SCENARIOS).

Other modules must import from here (directly or via the re-exports in
core/enhanced_propagator.py, core/physical_twin.py and
generator/scenario_sampler.py) instead of keeping their own hardcoded lists.

Scenario categories (dispatch semantics in EnhancedAlarmPropagator.simulate_scenario):
    link:       S01, S02, S03, S06
    node:       S04, S05, S07, S08
    system:     S09, S10
    hw_sw:      S11, S12
    management: S13
    protocol:   S14-S20
"""

from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, List, Optional, Set

# Enhanced alarm types based on the 20 scenarios
class EnhancedAlarmType(Enum):
    """OTN Alarm Types with comprehensive coverage"""
    # Physical/Optical Layer Faults
    OTS_LOS = "OTS_LOS"              # 6120 - Optical Transport Section Loss of Signal
    OSC_LOS = "OSC_LOS"              # 6061 - Optical Supervisory Channel Loss of Signal
    OMS_LOS_P = "OMS_LOS_P"          # 6012 - Optical Multiplex Section Loss of Signal (Protection)
    OCH_LOS_P = "OCH_LOS_P"          # 5914 - Optical Channel Loss of Signal (Protection)
    OCH_BDI = "OCH_BDI"              # 5917 - Optical Channel Backward Defect Indication
    IN_PWR_LOW = "IN_PWR_LOW"        # 7776 - Input Power Low
    OTS_PMI = "OTS_PMI"              # 6125 - OTS Power Monitoring Indication
    OSNR_WARNING = "OSNR_WARNING"    # OSNR degradation warning (between warn/hard thresholds)
    BEFFEC_EXC = "BEFFEC_EXC"        # 7205 - Pre-FEC Bit Error Rate Excessive
    IN_PWR_HIGH = "IN_PWR_HIGH"      # 7740 - Input Power High
    SUM_INPWR_HI = "SUM_INPWR_HI"    # 6364 - Sum Input Power High
    B1_EXC = "B1_EXC"                # 7133 - B1 Bit Error Rate Excessive
    MUT_LOS = "MUT_LOS"              # 8194 - Multiplexer Unit Loss of Signal
    OCH_OCI = "OCH_OCI"              # 5916 - Optical Channel Open Connection Indication
    LSR_WILL_DIE = "LSR_WILL_DIE"    # 8069 - Laser Will Die
    LSR_BCM_ALM = "LSR_BCM_ALM"      # 5690 - Laser Bias Current Monitor Alarm
    OUT_PWR_LOW = "OUT_PWR_LOW"      # 8659 - Output Power Low
    TEMP_HEAT = "TEMP_HEAT"          # 6422 - Temperature High
    ALS_TRIGGERED = "ALS_TRIGGERED"  # 5192 - Automatic Laser Shutdown Triggered
    LASER_SHUT = "LASER_SHUT"        # 5620 - Laser Shutdown
    ALS_ACTIVE = "ALS_ACTIVE"        # 5190 - Automatic Laser Shutdown Active
    PUMP_OFFLINE = "PUMP_OFFLINE"    # 6224 - Pump Laser Offline
    PUM_BCM_ALM = "PUM_BCM_ALM"      # 6217 - Pump Bias Current Monitor Alarm
    OA_LOW_GAIN = "OA_LOW_GAIN"      # 8289 - Optical Amplifier Low Gain
    LASER_MODULE_MISMATCH = "LASER_MODULE_MISMATCH"  # 7917 - Laser Module Mismatch
    LASER_MOD_ERR = "LASER_MOD_ERR"  # 7896 - Laser Module Error
    SERVICE_TYPE_EXCEED_LICENSE = "SERVICE_TYPE_EXCEED_LICENSE"  # 6305
    SPECTRA_ANALYSE_FAIL = "SPECTRA_ANALYSE_FAIL"  # 6324 - Spectrum Analysis Fail
    WAVE_ADD_ABN = "WAVE_ADD_ABN"    # 6478 - Wavelength Add Abnormal
    WAVE_DROP_ABN = "WAVE_DROP_ABN"  # 6479 - Wavelength Drop Abnormal
    ALC_ADJUST_FAIL = "ALC_ADJUST_FAIL"  # 5166 - Automatic Level Control Adjust Fail
    OA_GAIN_NOT_ACHIEVED = "OA_GAIN_NOT_ACHIEVED"  # 5907
    VOADATA_MIS = "VOADATA_MIS"      # 6469 - VOA Data Mismatch

    # Electrical/Protocol/System Faults
    BUS_ERR = "BUS_ERR"              # 7358 - Bus Error
    COMMUN_FAIL = "COMMUN_FAIL"      # 7489 - Communication Failure
    HARD_ERR = "HARD_ERR"            # 7675 - Hardware Error
    XCP_DEGRADE = "XCP_DEGRADE"      # 9158 - Cross-connect Processor Degrade
    SWDL_COMMIT_FAIL = "SWDL_COMMIT_FAIL"  # 6379 - Software Download Commit Fail
    SWDL_PKGVER_MM = "SWDL_PKGVER_MM"      # 6384 - Software Download Package Version Mismatch
    SWDL_ROLLBACK_FAIL = "SWDL_ROLLBACK_FAIL"  # 6388
    BIOS_STATUS = "BIOS_STATUS"      # 7264 - BIOS Status
    NEID_CONFLICT = "NEID_CONFLICT"  # 5886 - Network Element ID Conflict
    NEIP_CONFUSION = "NEIP_CONFUSION"  # 5887 - Network Element IP Confusion
    DCN_SUBNET_MIXED_UP = "DCN_SUBNET_MIXED_UP"  # 5348
    SUBNET_RT_CONFLICT = "SUBNET_RT_CONFLICT"    # 6353
    TPN_MISMATCH = "TPN_MISMATCH"    # 6434 - Tributary Port Number Mismatch
    OSUFLEX_LOFLOM = "OSUFLEX_LOFLOM"  # 6072 - OSUflex Loss of Frame/Loss of Multi-frame
    OSUFLEX_PM_AIS = "OSUFLEX_PM_AIS"  # 6075 - OSUflex Path Monitoring AIS
    ETHOAM_SELF_LOOP = "ETHOAM_SELF_LOOP"  # 5456
    FLOW_OVER = "FLOW_OVER"          # 5493 - Flow Over
    PORT_EXC_TRAFFIC = "PORT_EXC_TRAFFIC"  # 6181
    STORM_CUR_QUENUM_OVER = "STORM_CUR_QUENUM_OVER"  # 6343
    SYNC_C_LOS = "SYNC_C_LOS"        # 9018 - Synchronization Clock Loss of Signal
    LTI = "LTI"                      # 5701 - Loss of Time Information
    R_SLIP = "R_SLIP"                # 8802 - Receiver Slip
    R_OOF = "R_OOF"                  # 8250 - Receiver Out of Frame
    OTUk_LOF = "OTUk_LOF"            # 8501 - OTUk Loss of Frame
    APS_FAIL = "APS_FAIL"            # 5205 - Automatic Protection Switching Fail
    K1_K2_M = "K1_K2_M"              # 5579 - K1/K2 Mismatch
    FOP_PM = "FOP_PM"                # 5509 - Failure of Protocol Path Monitoring
    APS_INDI = "APS_INDI"            # 5202 - APS Indicator
    SHELF_WRONG_CONNECT = "SHELF_WRONG_CONNECT"  # 6309
    CLUSTER_SHELF_ISOLATE = "CLUSTER_SHELF_ISOLATE"  # 5317
    SUBRACK_COMM_PS = "SUBRACK_COMM_PS"  # 6354
    SUBRACK_ID_CONFLICT = "SUBRACK_ID_CONFLICT"  # 8920
    PTP_ATTR_MISMATCH = "PTP_ATTR_MISMATCH"  # 6200
    PTP_SYNC_LOS = "PTP_SYNC_LOS"    # 6212
    TIME_LOCK_FAIL = "TIME_LOCK_FAIL"  # 6425
    DBMS_ERROR = "DBMS_ERROR"        # 7564 - Database Management System Error
    STORAGE_FAIL = "STORAGE_FAIL"    # 6342 - Storage Failure
    DB_MEM_DIFF = "DB_MEM_DIFF"      # 5330 - Database Memory Difference
    CFG_DATASAVE_FAIL = "CFG_DATASAVE_FAIL"  # 5295

class AlarmSeverity(Enum):
    """Enhanced Alarm Severity Levels"""
    CRITICAL = "CRITICAL"  # Emergency/Critical
    MAJOR = "MAJOR"         # Major
    MINOR = "MINOR"         # Minor
    WARNING = "WARNING"     # Warning

@dataclass
class FaultScenario:
    """Represents a fault scenario with its root cause and expected alarms"""
    scenario_id: str
    name: str
    root_cause: str
    primary_alarms: List[EnhancedAlarmType]
    derivative_alarms: List[EnhancedAlarmType]
    logic_rule: str
    # Dispatch category: "link" / "node" / "system" / "hw_sw" / "management" / "protocol"
    category: str = ""
    # Physical impairment mapping (physical scenarios S01-S10 only):
    # kind: "link_loss"    (extra dB on the target link),
    #       "link_cut"     (target link loses signal),
    #       "node_tx"      (dB delta on the target node's transmit power),
    #       "gain_cascade" (like node_tx, plus an OSNR penalty cascading to
    #                       links further downstream — pump/amplifier failures),
    #       "none"         (logical failure with no optical effect)
    impairment: Optional[Dict[str, Any]] = None


# Numeric alarm codes keyed by alarm-type value (EnhancedAlarmEvent lookup table)
ALARM_CODES: Dict[str, str] = {
    "OTS_LOS": "6120",
    "OSC_LOS": "6061",
    "OMS_LOS_P": "6012",
    "OCH_LOS_P": "5914",
    "OCH_BDI": "5917",
    "IN_PWR_LOW": "7776",
    "OTS_PMI": "6125",
    "BEFFEC_EXC": "7205",
    "IN_PWR_HIGH": "7740",
    "SUM_INPWR_HI": "6364",
    "B1_EXC": "7133",
    "MUT_LOS": "8194",
    "OCH_OCI": "5916",
    "LSR_WILL_DIE": "8069",
    "LSR_BCM_ALM": "5690",
    "OUT_PWR_LOW": "8659",
    "TEMP_HEAT": "6422",
    "ALS_TRIGGERED": "5192",
    "LASER_SHUT": "5620",
    "ALS_ACTIVE": "5190",
    "PUMP_OFFLINE": "6224",
    "PUM_BCM_ALM": "6217",
    "OA_LOW_GAIN": "8289",
    "LASER_MODULE_MISMATCH": "7917",
    "LASER_MOD_ERR": "7896",
    "SERVICE_TYPE_EXCEED_LICENSE": "6305",
    "SPECTRA_ANALYSE_FAIL": "6324",
    "WAVE_ADD_ABN": "6478",
    "WAVE_DROP_ABN": "6479",
    "ALC_ADJUST_FAIL": "5166",
    "OA_GAIN_NOT_ACHIEVED": "5907",
    "VOADATA_MIS": "6469",
    "BUS_ERR": "7358",
    "COMMUN_FAIL": "7489",
    "HARD_ERR": "7675",
    "XCP_DEGRADE": "9158",
    "SWDL_COMMIT_FAIL": "6379",
    "SWDL_PKGVER_MM": "6384",
    "SWDL_ROLLBACK_FAIL": "6388",
    "BIOS_STATUS": "7264",
    "NEID_CONFLICT": "5886",
    "NEIP_CONFUSION": "5887",
    "DCN_SUBNET_MIXED_UP": "5348",
    "SUBNET_RT_CONFLICT": "6353",
    "TPN_MISMATCH": "6434",
    "OSUFLEX_LOFLOM": "6072",
    "OSUFLEX_PM_AIS": "6075",
    "ETHOAM_SELF_LOOP": "5456",
    "FLOW_OVER": "5493",
    "PORT_EXC_TRAFFIC": "6181",
    "STORM_CUR_QUENUM_OVER": "6343",
    "SYNC_C_LOS": "9018",
    "LTI": "5701",
    "R_SLIP": "8802",
    "R_OOF": "8250",
    "OTUk_LOF": "8501",
    "APS_FAIL": "5205",
    "K1_K2_M": "5579",
    "FOP_PM": "5509",
    "APS_INDI": "5202",
    "SHELF_WRONG_CONNECT": "6309",
    "CLUSTER_SHELF_ISOLATE": "5317",
    "SUBRACK_COMM_PS": "6354",
    "SUBRACK_ID_CONFLICT": "8920",
    "PTP_ATTR_MISMATCH": "6200",
    "PTP_SYNC_LOS": "6212",
    "TIME_LOCK_FAIL": "6425",
    "DBMS_ERROR": "7564",
    "STORAGE_FAIL": "6342",
    "DB_MEM_DIFF": "5330",
    "CFG_DATASAVE_FAIL": "5295"
}

# Scenario -> physical impairment mapping (kinds documented on FaultScenario.impairment)
_IMPAIRMENTS: Dict[str, Dict[str, Any]] = {
    "S01": {"kind": "link_cut"},                                   # Fiber Cut
    "S02": {"kind": "link_loss", "db_per_intensity": 12.0},        # Line Attenuation High
    "S03": {"kind": "node_tx", "db_per_intensity": 5.0},           # Input Power Overload (attenuator removed)
    "S04": {"kind": "link_loss", "db_per_intensity": 10.0},        # Mux/Demux Failure (channel block ~ partial loss)
    "S05": {"kind": "node_tx", "db_per_intensity": -8.0},          # Laser Aging
    "S06": {"kind": "node_tx", "db_per_intensity": -60.0},         # ALS Triggered (laser shut)
    "S07": {"kind": "gain_cascade", "db_per_intensity": -6.0},     # Raman Pump Offline (gain loss cascades downstream)
    "S08": {"kind": "none"},                                       # Optical Module Mismatch (logical detection)
    "S09": {"kind": "none"},                                       # Spectrum Analysis Fail (monitoring lost, signal path intact)
    "S10": {"kind": "link_loss", "db_per_intensity": 4.0},         # ALC Adjustment Fail (target power not reached)
}

# Scenario -> dispatch category (see module docstring)
_CATEGORIES: Dict[str, str] = {
    "S01": "link", "S02": "link", "S03": "link",
    "S04": "node", "S05": "node", "S06": "node", "S07": "node", "S08": "node",
    "S09": "system", "S10": "system",
    "S11": "hw_sw", "S12": "hw_sw",
    "S13": "management",
    "S14": "protocol", "S15": "protocol", "S16": "protocol", "S17": "protocol",
    "S18": "protocol", "S19": "protocol", "S20": "protocol",
}


def _build_scenarios() -> Dict[str, FaultScenario]:
    """Build the 20 fault scenarios (S01-S20) with category and impairment"""
    scenarios = {}

    # S01: Fiber Cut
    scenarios["S01"] = FaultScenario(
        scenario_id="S01",
        name="Fiber Cut",
        root_cause="Sever physical fiber cable between Site A and Site B",
        primary_alarms=[EnhancedAlarmType.OTS_LOS, EnhancedAlarmType.OSC_LOS],
        derivative_alarms=[EnhancedAlarmType.OMS_LOS_P, EnhancedAlarmType.OCH_LOS_P],
        logic_rule="Loss of light at FIU/OA triggers OTS_LOS. Signal loss propagates to OMS, OCh, and OTU layers. Peer site reports BDI."
    )

    # S02: Line Attenuation High
    scenarios["S02"] = FaultScenario(
        scenario_id="S02",
        name="Line Attenuation High",
        root_cause="Increase fiber span loss (bending/aging) causing low optical power",
        primary_alarms=[EnhancedAlarmType.IN_PWR_LOW],
        derivative_alarms=[EnhancedAlarmType.OTS_PMI, EnhancedAlarmType.BEFFEC_EXC],
        logic_rule="Low power reduces OSNR, causing Pre-FEC errors. If errors exceed threshold, Signal Degrade is triggered."
    )

    # S03: Input Power Overload
    scenarios["S03"] = FaultScenario(
        scenario_id="S03",
        name="Input Power Overload",
        root_cause="Remove attenuator, causing Rx power to exceed overload threshold",
        primary_alarms=[EnhancedAlarmType.IN_PWR_HIGH, EnhancedAlarmType.SUM_INPWR_HI],
        derivative_alarms=[EnhancedAlarmType.B1_EXC],
        logic_rule="Saturation causes non-linear effects and bit errors. Severe distortion leads to Frame Loss."
    )

    # S04: Mux/Demux Failure
    scenarios["S04"] = FaultScenario(
        scenario_id="S04",
        name="Mux/Demux Failure",
        root_cause="Simulate internal failure of M40/D40 board for specific channel",
        primary_alarms=[EnhancedAlarmType.MUT_LOS],
        derivative_alarms=[EnhancedAlarmType.OCH_OCI],
        logic_rule="Mux failure blocks specific wavelengths. Downstream detects LOS but system logic inserts OCI."
    )

    # S05: Laser Aging
    scenarios["S05"] = FaultScenario(
        scenario_id="S05",
        name="Laser Aging",
        root_cause="Degrade laser bias current on OTU/Line board",
        primary_alarms=[EnhancedAlarmType.LSR_WILL_DIE, EnhancedAlarmType.LSR_BCM_ALM],
        derivative_alarms=[EnhancedAlarmType.OUT_PWR_LOW, EnhancedAlarmType.TEMP_HEAT],
        logic_rule="Aging laser draws excessive bias current, causing temp rise and output power drop."
    )

    # S06: ALS Triggered
    scenarios["S06"] = FaultScenario(
        scenario_id="S06",
        name="ALS Triggered",
        root_cause="Trigger Automatic Laser Shutdown due to fiber break",
        primary_alarms=[EnhancedAlarmType.ALS_TRIGGERED, EnhancedAlarmType.LASER_SHUT],
        derivative_alarms=[EnhancedAlarmType.ALS_ACTIVE],
        logic_rule="Safety mechanism shuts down laser. Downstream reports LOS. System reports ALS is active."
    )

    # S07: Pumping Laser Failure
    scenarios["S07"] = FaultScenario(
        scenario_id="S07",
        name="Pumping Laser Failure",
        root_cause="Disable Pump Laser on EDFA/RAU board",
        primary_alarms=[EnhancedAlarmType.PUMP_OFFLINE, EnhancedAlarmType.PUM_BCM_ALM],
        derivative_alarms=[EnhancedAlarmType.OA_LOW_GAIN, EnhancedAlarmType.OUT_PWR_LOW],
        logic_rule="Loss of pump source causes OA gain drop, leading to low output power and signal degradation."
    )

    # S08: Optical Module Mismatch
    scenarios["S08"] = FaultScenario(
        scenario_id="S08",
        name="Optical Module Mismatch",
        root_cause="Insert non-supported SFP/XFP module",
        primary_alarms=[EnhancedAlarmType.LASER_MODULE_MISMATCH],
        derivative_alarms=[EnhancedAlarmType.LASER_MOD_ERR, EnhancedAlarmType.SERVICE_TYPE_EXCEED_LICENSE],
        logic_rule="Hardware logic detects mismatch between configured logical board and physical module parameters."
    )

    # S09: Spectrum Analysis Fail
    scenarios["S09"] = FaultScenario(
        scenario_id="S09",
        name="Spectrum Analysis Fail",
        root_cause="Simulate MCA (Monitor) board failure",
        primary_alarms=[EnhancedAlarmType.SPECTRA_ANALYSE_FAIL],
        derivative_alarms=[EnhancedAlarmType.WAVE_ADD_ABN, EnhancedAlarmType.WAVE_DROP_ABN],
        logic_rule="Optical Spectrum Analyzer module failure prevents power/wavelength monitoring."
    )

    # S10: ALC Adjustment Fail
    scenarios["S10"] = FaultScenario(
        scenario_id="S10",
        name="ALC Adjustment Fail",
        root_cause="Automatic Level Control loop cannot reach target power",
        primary_alarms=[EnhancedAlarmType.ALC_ADJUST_FAIL],
        derivative_alarms=[EnhancedAlarmType.OA_GAIN_NOT_ACHIEVED, EnhancedAlarmType.VOADATA_MIS],
        logic_rule="Line loss change exceeds VOA/OA adjustment range. ALC algorithm times out or hits limit."
    )

    # S11: Backplane Bus Failure
    scenarios["S11"] = FaultScenario(
        scenario_id="S11",
        name="Backplane Bus Failure",
        root_cause="Simulate disconnection between Slot X (OTU) and Cross-connect",
        primary_alarms=[EnhancedAlarmType.BUS_ERR],
        derivative_alarms=[EnhancedAlarmType.COMMUN_FAIL, EnhancedAlarmType.HARD_ERR, EnhancedAlarmType.XCP_DEGRADE],
        logic_rule="Physical bus error prevents data exchange. Cross-connect board detects capacity degradation."
    )

    # S12: Software Upgrade Fail
    scenarios["S12"] = FaultScenario(
        scenario_id="S12",
        name="Software Upgrade Fail",
        root_cause="Corrupt package file during upgrade process",
        primary_alarms=[EnhancedAlarmType.SWDL_COMMIT_FAIL, EnhancedAlarmType.SWDL_PKGVER_MM],
        derivative_alarms=[EnhancedAlarmType.SWDL_ROLLBACK_FAIL, EnhancedAlarmType.BIOS_STATUS],
        logic_rule="Verification fails, committing new software fails, potentially leaving board in BIOS state."
    )

    # S13: DCN Conflict
    scenarios["S13"] = FaultScenario(
        scenario_id="S13",
        name="DCN Conflict",
        root_cause="Set duplicate NEID or IP for two nodes",
        primary_alarms=[EnhancedAlarmType.NEID_CONFLICT, EnhancedAlarmType.NEIP_CONFUSION],
        derivative_alarms=[EnhancedAlarmType.DCN_SUBNET_MIXED_UP, EnhancedAlarmType.SUBNET_RT_CONFLICT],
        logic_rule="Management plane logic detects collision. Routing tables become unstable."
    )

    # S14: OSUflex Configuration Error
    scenarios["S14"] = FaultScenario(
        scenario_id="S14",
        name="OSUflex Configuration Error",
        root_cause="Mismatch TPN (Tributary Port Number) on peer ends",
        primary_alarms=[EnhancedAlarmType.TPN_MISMATCH],
        derivative_alarms=[EnhancedAlarmType.OSUFLEX_LOFLOM, EnhancedAlarmType.OSUFLEX_PM_AIS],
        logic_rule="Next-gen OTN mapping error. TPN mismatch prevents frame alignment, triggering downstream AIS."
    )

    # S15: Ethernet Broadcast Storm
    scenarios["S15"] = FaultScenario(
        scenario_id="S15",
        name="Ethernet Broadcast Storm",
        root_cause="Create logical loop on Ethernet Layer 2",
        primary_alarms=[EnhancedAlarmType.ETHOAM_SELF_LOOP, EnhancedAlarmType.FLOW_OVER],
        derivative_alarms=[EnhancedAlarmType.PORT_EXC_TRAFFIC, EnhancedAlarmType.STORM_CUR_QUENUM_OVER],
        logic_rule="Loop causes exponential traffic growth. CPU becomes busy processing interrupts."
    )

    # S16: Clock Sync Loss
    scenarios["S16"] = FaultScenario(
        scenario_id="S16",
        name="Clock Sync Loss",
        root_cause="Disconnect external clock source cable",
        primary_alarms=[EnhancedAlarmType.SYNC_C_LOS, EnhancedAlarmType.LTI],
        derivative_alarms=[EnhancedAlarmType.R_SLIP, EnhancedAlarmType.R_OOF, EnhancedAlarmType.OTUk_LOF],
        logic_rule="Loss of reference clock causes frequency drift. Buffers slip, eventually causing frame alignment loss."
    )

    # S17: APS Protocol Fail
    scenarios["S17"] = FaultScenario(
        scenario_id="S17",
        name="APS Protocol Fail",
        root_cause="Configure mismatching Protection Types (1+1 vs 1:1)",
        primary_alarms=[EnhancedAlarmType.APS_FAIL, EnhancedAlarmType.K1_K2_M],
        derivative_alarms=[EnhancedAlarmType.FOP_PM, EnhancedAlarmType.APS_INDI],
        logic_rule="Protocol byte mismatch prevents protection logic state machine from converging."
    )

    # S18: Cluster Link Failure
    scenarios["S18"] = FaultScenario(
        scenario_id="S18",
        name="Cluster Link Failure",
        root_cause="Disconnect cable between Master and Slave Subracks",
        primary_alarms=[EnhancedAlarmType.SHELF_WRONG_CONNECT, EnhancedAlarmType.CLUSTER_SHELF_ISOLATE],
        derivative_alarms=[EnhancedAlarmType.SUBRACK_COMM_PS, EnhancedAlarmType.SUBRACK_ID_CONFLICT],
        logic_rule="Inter-shelf communication loss isolates the slave shelf. If redundant link exists, protection switch occurs."
    )

    # S19: 1588v2 PTP Failure
    scenarios["S19"] = FaultScenario(
        scenario_id="S19",
        name="1588v2 PTP Failure",
        root_cause="Mismatch PTP attributes (e.g., Domain, Delay Mechanism)",
        primary_alarms=[EnhancedAlarmType.PTP_ATTR_MISMATCH],
        derivative_alarms=[EnhancedAlarmType.PTP_SYNC_LOS, EnhancedAlarmType.TIME_LOCK_FAIL],
        logic_rule="PTP packets dropped due to attribute mismatch. Slave cannot lock to Master, causing Time Lock Fail."
    )

    # S20: Database Corruption
    scenarios["S20"] = FaultScenario(
        scenario_id="S20",
        name="Database Corruption",
        root_cause="Simulate flash write error during DB backup",
        primary_alarms=[EnhancedAlarmType.DBMS_ERROR, EnhancedAlarmType.STORAGE_FAIL],
        derivative_alarms=[EnhancedAlarmType.DB_MEM_DIFF, EnhancedAlarmType.CFG_DATASAVE_FAIL],
        logic_rule="File system failure prevents data persistence. Memory database differs from Flash database."
    )

    for scenario_id, scenario in scenarios.items():
        scenario.category = _CATEGORIES[scenario_id]
        scenario.impairment = _IMPAIRMENTS.get(scenario_id)

    return scenarios


# The 20 fault scenarios, keyed by scenario id (insertion-ordered S01..S20)
SCENARIOS: Dict[str, FaultScenario] = _build_scenarios()

# Ordered list of all scenario IDs
ALL_SCENARIOS: List[str] = list(SCENARIOS.keys())

# Physical-layer scenarios (S01-S10) / electrical & protocol scenarios (S11-S20)
PHYSICAL_SCENARIOS: List[str] = ALL_SCENARIOS[:10]
ELECTRICAL_SCENARIOS: List[str] = ALL_SCENARIOS[10:]

# Scenario -> physical impairment mapping, derived from each scenario's
# impairment field (physical scenarios S01-S10 only)
SCENARIO_IMPAIRMENTS: Dict[str, Dict[str, Any]] = {
    sid: scenario.impairment
    for sid, scenario in SCENARIOS.items()
    if scenario.impairment is not None
}

# Scenarios whose alarms are derived from measured state when a twin context
# is available (the "none" kind scenarios keep hardware-intrinsic templates)
STATE_GATED_SCENARIOS: Set[str] = {
    sid for sid, spec in SCENARIO_IMPAIRMENTS.items() if spec["kind"] != "none"
}
