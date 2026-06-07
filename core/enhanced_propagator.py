"""
Enhanced OTN Fault Simulation Engine
Implements comprehensive fault injection and alarm propagation based on the 20 scenarios
"""

import networkx as nx
import time
import random
from typing import Dict, List, Tuple, Optional, Any, Set
from dataclasses import dataclass
from enum import Enum
import json

from .service_manager import ServiceManager

# Enhanced alarm types based on the 20 scenarios
class EnhancedAlarmType(Enum):
    """OTN Alarm Types with comprehensive coverage"""
    # Physical/Optical Layer Faults
    OTS_LOS = "OTS_LOS"              # 6120 - Optical Transport Section Loss of Signal
    OSC_LOS = "OSC_LOS"              # 6061 - Optical Supervisory Channel Loss of Signal
    OMS_LOS_P = "OMS_LOS_P"          # 6012 - Optical Multiplex Section Loss of Signal (Protection)
    OCH_LOS_P = "OCH_LOS_P"          # 5914 - Optical Channel Loss of Signal (Protection)
    IN_PWR_LOW = "IN_PWR_LOW"        # 7776 - Input Power Low
    OTS_PMI = "OTS_PMI"              # 6125 - OTS Power Monitoring Indication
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
    FAIL = "设备故障(FAIL)"          # 9101 - Equipment Failure (real data)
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

    # === 真实数据告警类型补充 ===
    # 来自真实OTN系统的告警类型，与真实数据对齐

    # 物理层告警 (与真实数据对齐)
    RLOS = "输入光信号丢失(RLOS)"              # 输入光信号丢失
    IOP_LOW = "输入光功率过低(IOP_LOW)"        # 输入光功率过低(真实数据)
    IOP_HIGH = "输入光功率过高(IOP_HIGH)"      # 输入光功率过高
    GAIN_LOW = "增益不足(GAIN_LOW)"            # 增益不足(真实数据)
    ILS = "输入光丢失(ILS)"                    # 输入光丢失
    OLS = "输出光丢失(OLS)"                    # 输出光丢失
    OOP_HIGH = "输出光功率过高(OOP_HIGH)"       # 输出光功率过高
    LOC_FAULT = "本地缺陷告警(LOC_FAULT)"       # 本地缺陷告警
    LINK_LOS = "连接信号丢失(LINK_LOS)"         # 连接信号丢失
    LASER_OFF = "激光器软关断(LASER_OFF)"       # 激光器软关断

    # OTU层告警
    OTU_AIS = "OTU告警指示(OTU_AIS)"            # OTU告警指示
    OTU_SSF = "OTU服务层信号失效(OTU_SSF)"      # OTU服务层信号失效
    OTU_LOF_VIB = "OTU帧丢失-震荡(OTU_LOF-Vibration)"  # OTU帧丢失震荡

    # ODU层告警
    ODU_LOF = "ODU帧丢失(ODU_LOF)"              # ODU帧丢失
    ODU_AIS = "ODU告警指示(ODU_AIS)"            # ODU告警指示
    OPU_MSIM = "OPU复用结构指示丢失(OPU_MSIM)" # OPU复用结构指示丢失
    OPU_CSF = "OPU客户信号失效(OPU_CSF)"        # OPU客户信号失效

    # PM层告警
    PM_BDI = "PM后向缺陷指示(PM_BDI)"            # PM后向缺陷指示
    PM_AIS = "PM告警指示(PM_AIS)"               # PM告警指示
    PM_BIP8_SD = "PM信号劣化(PM_BIP8_SD)"       # PM BIP8信号劣化
    PM_BEI_SD = "PM后向信号劣化(PM_BEI_SD)"     # PM后向信号劣化
    PM_OCI = "PM开放连接指示(PM_OCI)"           # PM开放连接指示
    PM_SSF = "PM服务层信号失效(PM_SSF)"          # PM服务层信号失效
    PM_TIM = "PM踪迹标识失配(PM_TIM)"           # PM踪迹标识失配
    PM_LCK = "PM连接锁定(PM_LCK)"               # PM连接锁定

    # SM层告警
    SM_BDI = "SM后向缺陷指示(SM_BDI)"           # SM后向缺陷指示
    SM_BIP8_SD = "SM信号劣化(SM_BIP8_SD)"       # SM BIP8信号劣化
    SM_BEI_SD = "SM后向信号劣化(SM_BEI_SD)"     # SM后向信号劣化
    SM_TIM = "SM踪迹标识失配(SM_TIM)"           # SM踪迹标识失配

    # FEC/GFP层告警
    FEC_C_SD = "FEC线路信号劣化(FEC_C_SD)"      # FEC线路信号劣化
    FEC_D_SD = "FEC解码信号劣化(FEC_D_SD)"      # FEC解码信号劣化
    GFP_CSF = "GFP客户信号丢失(GFP_CSF)"         # GFP客户信号丢失
    GFP_LFD = "GFP层帧定界丢失(GFP_LFD)"        # GFP层帧定界丢失

    # 服务层告警
    SRV_INT_REAL = "业务中断告警(SRV_INT)"       # 业务中断告警
    SER_SLA_DEG = "业务降级(SER_SLA_DEG)"       # 业务降级

    # 设备/电源告警
    UNIT_FAIL = "单元盘故障(FAIL)"              # 单元盘故障
    POWERALM = "电源故障告警(POWERALM)"         # 电源故障告警
    POWER_FULL_ALM = "整机功耗告警(POWER_FULL_ALM)"  # 整机功耗告警
    POWER_EXC_THR = "整机功耗越限告警(POWER_EXC_THR)"  # 整机功耗越限
    SPEED_FLUCT = "转速波动(SPEED_FLUCT)"        # 转速波动

    # 保护倒换告警
    RX_W_TO_P = "接收方向主备切换(RX_W_TO_P)"   # 接收方向主备切换
    RX_P_TO_W = "接收方向备主切换(RX_P_TO_W)"   # 接收方向备主切换
    RX_SWTR = "接收方向等待恢复(RX_SWTR)"       # 接收方向等待恢复

    # 其他
    CFG_MISMATCH = "配置失配(CFG_MISMATCH)"     # 配置失配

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

class EnhancedAlarmEvent:
    """Enhanced alarm event with comprehensive information"""

    def __init__(self, timestamp: float, node_id: str, alarm_type: EnhancedAlarmType,
                 severity: AlarmSeverity, cause: str, scenario_id: str = None,
                 service_id: Optional[str] = None, edge: Optional[Tuple[str, str]] = None,
                 is_primary: bool = False, propagation_level: int = 0,
                 suppressed_by: Optional[EnhancedAlarmType] = None,
                 location_info: Optional[str] = None,
                 fiber_direction: Optional[str] = None,
                 span_id: Optional[str] = None):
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
            "alarm_code": self._get_alarm_code()
        }

    def get_alarm_code(self) -> str:
        """Get the numeric alarm code from the prompt"""
        alarm_codes = {
            "OTS_LOS": "6120",
            "OSC_LOS": "6061",
            "OMS_LOS_P": "6012",
            "OCH_LOS_P": "5914",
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
        return alarm_codes.get(self.alarm_type.value, "000000")

class EnhancedAlarmPropagator:
    """Enhanced alarm propagation engine implementing 20 fault scenarios"""

    def __init__(self, network_graph_wrapper=None):
        """Initialize the enhanced alarm propagator"""
        self.alarm_log: List[EnhancedAlarmEvent] = []
        self.active_scenarios: Dict[str, FaultScenario] = self._init_scenarios()
        self.simulation_start_time = time.time()
        self.suppression_rules = self._init_suppression_rules()
        self.network_graph_wrapper = network_graph_wrapper

    def _init_scenarios(self) -> Dict[str, FaultScenario]:
        """
        Initialize all fault scenarios (S01-S40).

        S01-S20: Original synthetic scenarios
        S21-S40: Real data aligned scenarios based on 12,448 real OTN alarm records
        """
        scenarios = {}

        # === Original S01-S20 scenarios ===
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

        # === New S21-S40 scenarios based on real OTN data ===
        # These scenarios cover the complete alarm propagation chains observed in real data
        # Based on analysis of 12,448 real alarm records

        # ============ S21: 光纤断裂 - RLOS传播链 ============
        # 覆盖率: 10.1% (RLOS最常见)
        # 传播链: RLOS → OTUk_LOF → ODU_LOF → PM_BDI → SM_BDI → SRV_INT
        scenarios["S21"] = FaultScenario(
            scenario_id="S21",
            name="Fiber Break - RLOS Propagation",
            root_cause="Physical fiber cut or severe bend causes input light loss",
            primary_alarms=[
                EnhancedAlarmType.RLOS,           # 输入光信号丢失
                EnhancedAlarmType.ILS,            # 输入光丢失
            ],
            derivative_alarms=[
                EnhancedAlarmType.OTUk_LOF,       # OTU帧丢失
                EnhancedAlarmType.OTU_AIS,        # OTU告警指示
                EnhancedAlarmType.OTU_SSF,        # OTU服务层信号失效
                EnhancedAlarmType.OTU_LOF_VIB,   # OTU帧丢失震荡
                EnhancedAlarmType.ODU_LOF,        # ODU帧丢失
                EnhancedAlarmType.ODU_AIS,        # ODU告警指示
                EnhancedAlarmType.PM_BDI,         # PM后向缺陷指示
                EnhancedAlarmType.PM_AIS,        # PM告警指示
                EnhancedAlarmType.PM_SSF,         # PM服务层信号失效
                EnhancedAlarmType.PM_TIM,         # PM踪迹标识失配
                EnhancedAlarmType.PM_LCK,         # PM连接锁定
                EnhancedAlarmType.SM_BDI,         # SM后向缺陷指示
                EnhancedAlarmType.SRV_INT_REAL,   # 业务中断告警
            ],
            logic_rule="光纤断裂导致RLOS逐层传播: 物理层→OTU层→ODU层→PM层→SM层→服务层。RLOS抑制ILS，OTUk_LOF抑制OTU_AIS，ODU_AIS抑制PM_AIS，PM_BDI抑制SM_BDI。"
        )

        # ============ S22: 光功率衰减 - 业务降级 ============
        # 覆盖率: 9.8% (IOP_LOW)
        # 传播链: IOP_LOW → OTUk_LOF → ODU_LOF → PM_BDI → SRV_INT
        #       或: IOP_LOW → PM_BIP8_SD → PM_BEI_SD → SER_SLA_DEG
        scenarios["S22"] = FaultScenario(
            scenario_id="S22",
            name="Optical Power Degradation",
            root_cause="Fiber loss increase or amplifier gain insufficient causes low input power",
            primary_alarms=[
                EnhancedAlarmType.IN_PWR_LOW,     # 输入光功率过低
                EnhancedAlarmType.IOP_LOW,        # 输入光功率过低(真实数据)
            ],
            derivative_alarms=[
                EnhancedAlarmType.OTUk_LOF,      # OTU帧丢失
                EnhancedAlarmType.ODU_LOF,        # ODU帧丢失
                EnhancedAlarmType.PM_BIP8_SD,     # PM信号劣化
                EnhancedAlarmType.PM_BEI_SD,      # PM后向信号劣化
                EnhancedAlarmType.PM_BDI,         # PM后向缺陷指示
                EnhancedAlarmType.SER_SLA_DEG,    # 业务降级
                EnhancedAlarmType.SRV_INT_REAL,   # 业务中断(严重时)
            ],
            logic_rule="光功率衰减导致信号劣化: IOP_LOW→PM_BIP8_SD→PM_BEI_SD→SER_SLA_DEG(降级)。严重时IOP_LOW→OTUk_LOF→ODU_LOF→PM_BDI→SRV_INT(中断)。"
        )

        # ============ S23: 激光器故障 ============
        # 传播链: LASER_OFF → OTS_LOS → OCH_LOS_P → OTUk_LOF → SRV_INT
        scenarios["S23"] = FaultScenario(
            scenario_id="S23",
            name="Laser Failure",
            root_cause="Laser aging or fault causes abnormal output power",
            primary_alarms=[
                EnhancedAlarmType.LASER_OFF,      # 激光器软关断
                EnhancedAlarmType.LASER_SHUT,     # 激光器关闭
            ],
            derivative_alarms=[
                EnhancedAlarmType.OTS_LOS,        # 光传输段信号丢失
                EnhancedAlarmType.OCH_LOS_P,     # 光通道信号丢失
                EnhancedAlarmType.OMS_LOS_P,     # 光复用段信号丢失
                EnhancedAlarmType.OTUk_LOF,      # OTU帧丢失
                EnhancedAlarmType.SRV_INT_REAL,  # 业务中断
            ],
            logic_rule="激光器故障导致输出功率异常，过高的OOP_HIGH或过低的IN_PWR_LOW触发OTS_LOS，逐层传播导致业务中断。"
        )

        # ============ S25: 配置失配 ============
        # 传播链: CFG_MISMATCH → OPU_MSIM → OPU_CSF → PM_OCI → PM_BDI → SRV_INT
        scenarios["S25"] = FaultScenario(
            scenario_id="S25",
            name="Configuration Mismatch",
            root_cause="NE configuration error causes service interruption",
            primary_alarms=[
                EnhancedAlarmType.CFG_MISMATCH,  # 配置失配
            ],
            derivative_alarms=[
                EnhancedAlarmType.OPU_MSIM,       # OPU复用结构指示丢失
                EnhancedAlarmType.OPU_CSF,       # OPU客户信号失效
                EnhancedAlarmType.PM_OCI,        # PM开放连接指示
                EnhancedAlarmType.PM_BDI,        # PM后向缺陷
                EnhancedAlarmType.SER_SLA_DEG,   # 业务降级
            ],
            logic_rule="配置失配导致复用结构异常，客户信号失效，路径监控检测到开放连接指示。"
        )

        # ============ S26: FEC线路信号劣化 ============
        # 传播链: FEC_C_SD → PM_BIP8_SD → PM_BEI_SD → SER_SLA_DEG → SRV_INT
        scenarios["S26"] = FaultScenario(
            scenario_id="S26",
            name="FEC Line Signal Degradation",
            root_cause="Long-distance transmission causes high BER",
            primary_alarms=[
                EnhancedAlarmType.FEC_C_SD,      # FEC线路信号劣化
            ],
            derivative_alarms=[
                EnhancedAlarmType.PM_BIP8_SD,    # PM信号劣化
                EnhancedAlarmType.PM_BEI_SD,    # PM后向信号劣化
                EnhancedAlarmType.SER_SLA_DEG,  # 业务降级
                EnhancedAlarmType.PM_BDI,        # 严重时触发BDI
            ],
            logic_rule="FEC线路信号劣化导致BIP8误码检测，信号质量持续下降导致业务降级。"
        )

        # ============ S28: GFP客户信号丢失 ============
        # 传播链: GFP_CSF → GFP_LFD → OPU_CSF → PM_OCI
        scenarios["S28"] = FaultScenario(
            scenario_id="S28",
            name="GFP Client Signal Failure",
            root_cause="Client side signal loss causes GFP frame anomalies",
            primary_alarms=[
                EnhancedAlarmType.GFP_CSF,       # GFP客户信号丢失
            ],
            derivative_alarms=[
                EnhancedAlarmType.GFP_LFD,       # GFP层帧定界丢失
                EnhancedAlarmType.OPU_CSF,       # OPU客户信号失效
                EnhancedAlarmType.PM_OCI,        # PM开放连接指示
            ],
            logic_rule="客户侧信号丢失导致GFP帧定界失败，客户信号失效触发路径监控开放连接指示。"
        )

        # ============ S29: 设备故障级联 ============
        # 传播链: FAIL → POWERALM → SPEED_FLUCT → LOC_FAULT → SRV_INT
        scenarios["S29"] = FaultScenario(
            scenario_id="S29",
            name="Equipment Failure Cascade",
            root_cause="Board or unit failure causes cascading effects",
            primary_alarms=[
                EnhancedAlarmType.UNIT_FAIL,     # 单元盘故障
                EnhancedAlarmType.FAIL,          # 设备故障
            ],
            derivative_alarms=[
                EnhancedAlarmType.POWERALM,      # 电源故障告警
                EnhancedAlarmType.POWER_FULL_ALM,  # 整机功耗告警
                EnhancedAlarmType.SPEED_FLUCT,   # 转速波动
                EnhancedAlarmType.LOC_FAULT,     # 本地缺陷告警
                EnhancedAlarmType.SRV_INT_REAL,   # 业务中断
            ],
            logic_rule="设备故障导致电源异常，功耗上升，转速波动，本地缺陷，最终导致业务中断。"
        )

        # ============ S31: 接收方向保护倒换 ============
        # 传播链: RLOS → SRV_INT → RX_W_TO_P → RX_SWTR → RX_P_TO_W → 恢复
        scenarios["S31"] = FaultScenario(
            scenario_id="S31",
            name="Protection Switch - RX Direction",
            root_cause="Main channel failure triggers protection switching",
            primary_alarms=[
                EnhancedAlarmType.RX_W_TO_P,     # 接收方向主备切换
            ],
            derivative_alarms=[
                EnhancedAlarmType.SRV_INT_REAL,  # 短暂业务中断
                EnhancedAlarmType.SER_SLA_DEG,  # 降级运行
            ],
            logic_rule="主用光纤断裂触发保护倒换，短暂业务中断后切换到备用通道，经历等待恢复后完成倒换。"
        )

        # ============ S32: OTU帧丢失震荡 ============
        # 传播链: IOP_LOW → OTUk_LOF → OTU_LOF_VIB → OTU_SSF → SRV_INT
        scenarios["S32"] = FaultScenario(
            scenario_id="S32",
            name="OTU Frame Loss Vibration",
            root_cause="Critical optical power causes OTU frame loss oscillation",
            primary_alarms=[
                EnhancedAlarmType.OTUk_LOF,       # OTU帧丢失
                EnhancedAlarmType.OTU_LOF_VIB,     # OTU帧丢失震荡
            ],
            derivative_alarms=[
                EnhancedAlarmType.OTU_SSF,       # OTU服务层信号失效
                EnhancedAlarmType.ODU_LOF,       # ODU帧丢失
                EnhancedAlarmType.PM_BDI,        # 后向缺陷
                EnhancedAlarmType.SRV_INT_REAL,  # 业务中断(震荡持续时)
            ],
            logic_rule="光功率临界状态导致OTU帧反复丢失和恢复，震荡触发服务层失效。"
        )

        # ============ S33: PM连接锁定 ============
        # 传播链: PM_LCK → PM_TIM → PM_BDI → SRV_INT
        scenarios["S33"] = FaultScenario(
            scenario_id="S33",
            name="PM Connection Lock",
            root_cause="Path monitoring detects connection lock",
            primary_alarms=[
                EnhancedAlarmType.PM_LCK,        # PM连接锁定
            ],
            derivative_alarms=[
                EnhancedAlarmType.PM_TIM,        # PM踪迹标识失配
                EnhancedAlarmType.PM_BDI,        # PM后向缺陷
                EnhancedAlarmType.SRV_INT_REAL,  # 业务中断
            ],
            logic_rule="连接锁定导致踪迹标识失配，后向缺陷指示表明对端故障。"
        )

        # ============ S34: SM踪迹标识失配 ============
        # 传播链: SM_TIM → SM_BDI → OTU_AIS → ODU_AIS → SRV_INT
        scenarios["S34"] = FaultScenario(
            scenario_id="S34",
            name="SM Trail Mismatch",
            root_cause="Section monitoring detects trail identifier mismatch",
            primary_alarms=[
                EnhancedAlarmType.SM_TIM,         # SM踪迹标识失配
            ],
            derivative_alarms=[
                EnhancedAlarmType.SM_BDI,         # SM后向缺陷指示
                EnhancedAlarmType.OTU_AIS,        # OTU告警指示
                EnhancedAlarmType.ODU_AIS,        # ODU告警指示
                EnhancedAlarmType.SRV_INT_REAL,   # 业务中断
            ],
            logic_rule="SM踪迹标识失配导致后向缺陷，逐层传播告警指示到业务层。"
        )

        # ============ S35: OPU客户信号失效 ============
        # 传播链: OPU_CSF → OPU_MSIM → PM_OCI → PM_BDI → SRV_INT
        scenarios["S35"] = FaultScenario(
            scenario_id="S35",
            name="OPU Client Signal Failure",
            root_cause="Client service signal failure at OPU layer",
            primary_alarms=[
                EnhancedAlarmType.OPU_CSF,       # OPU客户信号失效
            ],
            derivative_alarms=[
                EnhancedAlarmType.OPU_MSIM,      # OPU复用结构指示丢失
                EnhancedAlarmType.PM_OCI,         # PM开放连接指示
                EnhancedAlarmType.PM_BDI,         # PM后向缺陷
                EnhancedAlarmType.SRV_INT_REAL,   # 业务中断
            ],
            logic_rule="客户信号失效导致复用结构异常，路径监控检测到开放连接。"
        )

        # ============ S36: 业务中断自动恢复 ============
        # 传播链: RLOS → ... → SRV_INT → 恢复 → 清除所有告警
        scenarios["S36"] = FaultScenario(
            scenario_id="S36",
            name="Service Interruption Auto Recovery",
            root_cause="Transient fault causes interruption then auto recovery",
            primary_alarms=[
                EnhancedAlarmType.RLOS,           # 输入光信号丢失
            ],
            derivative_alarms=[
                EnhancedAlarmType.OTUk_LOF,       # OTU帧丢失
                EnhancedAlarmType.ODU_AIS,      # ODU告警指示
                EnhancedAlarmType.PM_BDI,        # PM后向缺陷
                EnhancedAlarmType.SRV_INT_REAL,  # 业务中断
            ],
            logic_rule="瞬时故障自动恢复场景: 故障发生后逐层传播告警，故障清除后依次清除衍生告警，最终恢复正常。"
        )

        # ============ S37: 信号劣化升级 ============
        # 传播链: FEC_C_SD → PM_BIP8_SD → PM_BDI → SRV_INT (降级→中断)
        scenarios["S37"] = FaultScenario(
            scenario_id="S37",
            name="Signal Degradation Escalation",
            root_cause="Signal quality degradation escalates to service interruption",
            primary_alarms=[
                EnhancedAlarmType.FEC_C_SD,      # FEC线路信号劣化
            ],
            derivative_alarms=[
                EnhancedAlarmType.PM_BIP8_SD,    # PM信号劣化
                EnhancedAlarmType.PM_BDI,        # 后向缺陷(恶化时)
                EnhancedAlarmType.SER_SLA_DEG,   # 业务降级
                EnhancedAlarmType.SRV_INT_REAL,  # 严重时业务中断
            ],
            logic_rule="信号持续劣化导致误码率超过阈值，触发后向缺陷指示，服务从降级升级为中断。"
        )

        # ============ S38: 多点链路故障 ============
        # 传播链: 多节点RLOS → 多链路OTUk_LOF → 多SRV_INT
        scenarios["S38"] = FaultScenario(
            scenario_id="S38",
            name="Multi-point Link Failure",
            root_cause="Multiple nodes simultaneously experience link failure",
            primary_alarms=[
                EnhancedAlarmType.RLOS,          # 多点RLOS
                EnhancedAlarmType.ILS,           # 多点ILS
            ],
            derivative_alarms=[
                EnhancedAlarmType.OTUk_LOF,      # 多链路OTU帧丢失
                EnhancedAlarmType.ODU_LOF,       # 多ODU帧丢失
                EnhancedAlarmType.PM_BDI,        # 多点BDI
                EnhancedAlarmType.SRV_INT_REAL,  # 多业务中断
            ],
            logic_rule="多点故障场景: 多个节点同时发生光纤断裂，每个节点独立触发传播链，产生大量级联告警。"
        )

        return scenarios

    def _init_suppression_rules(self) -> Dict[EnhancedAlarmType, List[EnhancedAlarmType]]:
        """Initialize alarm suppression rules - extended for real data scenarios"""
        return {
            # Original rules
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
            ],
            # S21 propagation chain suppression
            EnhancedAlarmType.RLOS: [
                EnhancedAlarmType.ILS
            ],
            EnhancedAlarmType.OTUk_LOF: [  # OTU frame loss
                EnhancedAlarmType.OTU_AIS, EnhancedAlarmType.OTU_SSF
            ],
            EnhancedAlarmType.ODU_AIS: [
                EnhancedAlarmType.PM_AIS
            ],
            EnhancedAlarmType.PM_BDI: [
                EnhancedAlarmType.SM_BDI
            ],
            # S25 configuration chain suppression
            EnhancedAlarmType.CFG_MISMATCH: [
                EnhancedAlarmType.OPU_MSIM
            ],
            EnhancedAlarmType.OPU_CSF: [
                EnhancedAlarmType.PM_OCI
            ],
            # S26/S27 FEC chain suppression
            EnhancedAlarmType.FEC_C_SD: [
                EnhancedAlarmType.FEC_D_SD
            ],
            # S28 GFP chain suppression
            EnhancedAlarmType.GFP_CSF: [
                EnhancedAlarmType.GFP_LFD
            ],
            EnhancedAlarmType.GFP_LFD: [
                EnhancedAlarmType.OPU_CSF
            ],
            # S29 equipment chain suppression
            EnhancedAlarmType.FAIL: [
                EnhancedAlarmType.POWERALM
            ],
            EnhancedAlarmType.POWER_FULL_ALM: [
                EnhancedAlarmType.POWER_EXC_THR
            ],
            # S32 OTU vibration chain suppression
            EnhancedAlarmType.OTU_LOF_VIB: [
                EnhancedAlarmType.OTU_SSF
            ],
            # S33 PM lock chain suppression
            EnhancedAlarmType.PM_LCK: [
                EnhancedAlarmType.PM_TIM
            ],
            # S34 SM trail chain suppression
            EnhancedAlarmType.SM_TIM: [
                EnhancedAlarmType.SM_BDI
            ],
            # PM signal degradation chain
            EnhancedAlarmType.PM_BIP8_SD: [
                EnhancedAlarmType.PM_BEI_SD
            ],
            # Service layer escalation
            EnhancedAlarmType.SER_SLA_DEG: [
                EnhancedAlarmType.SRV_INT_REAL
            ],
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
                    slot = ((hash(alarm.span_id) % 16) + 1)
                    board = ne.shelves[0]["slots"].get(slot, {}).get("board_type", "TNK3SLO1")
                    port = "1"
                    sub_port = sub_ports[hash(alarm.span_id) % len(sub_ports)]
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
        slot = ((hash(alarm.node_id) % 16) + 1)
        board = ne.shelves[0]["slots"].get(slot, {}).get("board_type", "TNK3SLO1")
        port = "1"
        sub_port = sub_ports[hash(alarm.node_id) % len(sub_ports)]
        alarm.location_info = ne.format_location(0, slot, board, port, sub_port)

    def simulate_scenario(self, scenario_id: str, network_graph: nx.Graph,
                         service_manager: ServiceManager,
                         target_node: Optional[str] = None,
                         target_edge: Optional[Tuple[str, str]] = None) -> List[EnhancedAlarmEvent]:
        """
        Simulate a specific fault scenario

        Args:
            scenario_id: ID of the scenario to simulate (S01-S20)
            network_graph: Network topology graph
            service_manager: Service manager containing services
            target_node: Target node for the fault (for scenarios affecting specific nodes)
            target_edge: Target edge for the fault (for scenarios affecting links)

        Returns:
            List of generated EnhancedAlarmEvent objects
        """
        if scenario_id not in self.active_scenarios:
            print(f"Error: Unknown scenario ID {scenario_id}")
            return []

        scenario = self.active_scenarios[scenario_id]
        generated_alarms = []

        print(f"\n=== SCENARIO SIMULATION: {scenario.name} ({scenario_id}) ===")
        print(f"Root Cause: {scenario.root_cause}")
        print(f"Logic Rule: {scenario.logic_rule}")

        # Determine affected components based on scenario type
        if scenario_id in ["S01", "S02", "S03", "S06"]:  # Link-based scenarios
            if not target_edge:
                # Select random edge
                edges = list(network_graph.edges())
                if not edges:
                    print("Error: No edges available for link-based scenario")
                    return []
                target_edge = random.choice(edges)

            generated_alarms.extend(self._simulate_link_scenario(
                scenario, target_edge, network_graph, service_manager
            ))

        elif scenario_id in ["S04", "S05", "S07", "S08"]:  # Node component scenarios
            if not target_node:
                # Select random node
                nodes = list(network_graph.nodes())
                if not nodes:
                    print("Error: No nodes available for node-based scenario")
                    return []
                target_node = random.choice(nodes)

            generated_alarms.extend(self._simulate_node_scenario(
                scenario, target_node, network_graph, service_manager
            ))

        elif scenario_id in ["S09", "S10"]:  # System-level scenarios
            generated_alarms.extend(self._simulate_system_scenario(
                scenario, network_graph, service_manager
            ))

        elif scenario_id in ["S11", "S12"]:  # Hardware/Software scenarios
            if not target_node:
                nodes = list(network_graph.nodes())
                target_node = random.choice(nodes) if nodes else None

            generated_alarms.extend(self._simulate_hw_sw_scenario(
                scenario, target_node, network_graph, service_manager
            ))

        elif scenario_id in ["S13"]:  # Management plane scenarios
            generated_alarms.extend(self._simulate_management_scenario(
                scenario, network_graph, service_manager
            ))

        elif scenario_id in ["S14", "S15", "S16", "S17", "S18", "S19", "S20"]:  # Protocol scenarios
            if not target_node and not target_edge:
                nodes = list(network_graph.nodes())
                edges = list(network_graph.edges())
                target_node = random.choice(nodes) if nodes else None
                target_edge = random.choice(edges) if edges else None

            generated_alarms.extend(self._simulate_protocol_scenario(
                scenario, target_node, target_edge, network_graph, service_manager
            ))

        # Enrich all alarms with location info
        for alarm in generated_alarms:
            self._enrich_alarm(alarm, service_manager)

        print(f"Total Alarms Generated: {len(generated_alarms)}")
        print("=== SCENARIO SIMULATION COMPLETED ===\n")

        return generated_alarms

    def _simulate_link_scenario(self, scenario: FaultScenario, failed_edge: Tuple[str, str],
                               network_graph: nx.Graph, service_manager: ServiceManager) -> List[EnhancedAlarmEvent]:
        """Simulate link-based fault scenarios"""
        generated_alarms = []

        # Get services using this edge
        affected_services = service_manager.get_services_using_edge(failed_edge)
        print(f"Affected Services: {len(affected_services)}")

        # Generate primary alarms on the affected nodes
        primary_nodes = [failed_edge[0], failed_edge[1]]

        # Determine span and fiber direction for link alarms
        span = None
        if self.network_graph_wrapper:
            span = self.network_graph_wrapper.get_span_for_edge(failed_edge)

        for i, alarm_type in enumerate(scenario.primary_alarms):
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
                cause=f"{scenario.root_cause} on link {failed_edge[0]}-{failed_edge[1]}",
                scenario_id=scenario.scenario_id,
                edge=failed_edge,
                is_primary=True,
                fiber_direction=direction,
                span_id=span.span_id if span else None
            )
            generated_alarms.append(alarm)
            print(f"Primary Alarm: {node_id} -> {alarm_type.value}")

        # Apply suppression rules
        for alarm in generated_alarms:
            if alarm.alarm_type in self.suppression_rules:
                suppressed_types = self.suppression_rules[alarm.alarm_type]
                for suppressed_type in suppressed_types:
                    # Mark any matching derivative alarms as suppressed
                    for other_alarm in generated_alarms:
                        if (other_alarm.alarm_type == suppressed_type and
                            other_alarm.node_id == alarm.node_id):
                            other_alarm.suppressed_by = alarm.alarm_type

        # Propagate to affected services
        for service in affected_services:
            service_alarms = self._propagate_service_fault(
                scenario, service, failed_edge, network_graph
            )
            generated_alarms.extend(service_alarms)
            service.status = "FAILED"

        return generated_alarms

    def _simulate_node_scenario(self, scenario: FaultScenario, target_node: str,
                               network_graph: nx.Graph, service_manager: ServiceManager) -> List[EnhancedAlarmEvent]:
        """Simulate node-based fault scenarios"""
        generated_alarms = []

        # Generate primary alarms on the target node
        for i, alarm_type in enumerate(scenario.primary_alarms):
            alarm = EnhancedAlarmEvent(
                timestamp=time.time() + i * 0.1,
                node_id=target_node,
                alarm_type=alarm_type,
                severity=self._get_alarm_severity(alarm_type),
                cause=f"{scenario.root_cause} on node {target_node}",
                scenario_id=scenario.scenario_id,
                is_primary=True
            )
            generated_alarms.append(alarm)
            print(f"Primary Alarm: {target_node} -> {alarm_type.value}")

        # Get services passing through this node
        node_services = []
        for service in service_manager.get_all_services():
            if target_node in service.path_sequence:
                node_services.append(service)

        # Generate derivative alarms for affected services
        for service in node_services:
            service_alarms = self._propagate_node_fault(
                scenario, service, target_node, network_graph
            )
            generated_alarms.extend(service_alarms)

        return generated_alarms

    def _simulate_system_scenario(self, scenario: FaultScenario,
                                 network_graph: nx.Graph, service_manager: ServiceManager) -> List[EnhancedAlarmEvent]:
        """Simulate system-wide fault scenarios"""
        generated_alarms = []

        # For system scenarios, affect all nodes or a subset
        nodes = list(network_graph.nodes())
        target_nodes = nodes if len(nodes) <= 5 else random.sample(nodes, 5)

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
                is_primary=True
            )
            generated_alarms.append(alarm)
            print(f"HW/SW Alarm: {target_node} -> {alarm_type.value}")

        # Generate derivative alarms
        for alarm_type in scenario.derivative_alarms:
            alarm = EnhancedAlarmEvent(
                timestamp=time.time() + len(scenario.primary_alarms) * 0.1,
                node_id=target_node,
                alarm_type=alarm_type,
                severity=self._get_alarm_severity(alarm_type),
                cause=f"Derivative alarm from {scenario.root_cause}",
                scenario_id=scenario.scenario_id,
                is_primary=False,
                propagation_level=1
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
        affected_nodes = random.sample(nodes, min(3, len(nodes)))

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
                affected_components.append(("node", random.choice(nodes)))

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
                    is_primary=True
                )
                generated_alarms.append(alarm)
                print(f"Protocol Alarm: {node_id} -> {alarm_type.value}")

            # Generate derivative alarms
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
                    propagation_level=1
                )
                generated_alarms.append(alarm)
                print(f"Protocol Derivative: {node_id} -> {alarm_type.value}")

        return generated_alarms

    def _propagate_service_fault(self, scenario: FaultScenario, service,
                                 failed_edge: Tuple[str, str],
                                 network_graph: nx.Graph) -> List[EnhancedAlarmEvent]:
        """Propagate fault through service path"""
        service_alarms = []

        # Find failure point in service path
        failure_point = service.get_failure_point(failed_edge)
        if not failure_point:
            return service_alarms

        # Get upstream and downstream slices
        upstream_nodes = service.get_upstream_slice(failure_point)
        downstream_nodes = service.get_downstream_slice(failure_point)

        print(f"Service {service.service_id} - Upstream: {upstream_nodes}, Downstream: {downstream_nodes}")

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
                propagation_level=i + 1
            )
            service_alarms.append(alarm)

        return service_alarms

    def _propagate_node_fault(self, scenario: FaultScenario, service,
                             failed_node: str, network_graph: nx.Graph) -> List[EnhancedAlarmEvent]:
        """Propagate node fault through service"""
        service_alarms = []

        # Find node position in service
        if failed_node not in service.path_sequence:
            return service_alarms

        node_index = service.path_sequence.index(failed_node)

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
                propagation_level=i + 1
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

    def get_alarm_statistics(self) -> Dict[str, Any]:
        """Get comprehensive alarm statistics"""
        if not self.alarm_log:
            return {
                "total_alarms": 0,
                "affected_nodes": 0,
                "affected_services": 0,
                "scenario_distribution": {},
                "severity_distribution": {},
                "primary_vs_derivative": {"primary": 0, "derivative": 0},
                "suppressed_alarms": 0
            }

        total_alarms = len(self.alarm_log)
        affected_nodes = len(set(alarm.node_id for alarm in self.alarm_log))
        affected_services = len(set(alarm.service_id for alarm in self.alarm_log if alarm.service_id))

        # Scenario distribution
        scenario_dist = {}
        for alarm in self.alarm_log:
            if alarm.scenario_id:
                scenario_dist[alarm.scenario_id] = scenario_dist.get(alarm.scenario_id, 0) + 1

        # Severity distribution
        severity_dist = {}
        for alarm in self.alarm_log:
            severity_dist[alarm.severity.value] = severity_dist.get(alarm.severity.value, 0) + 1

        # Primary vs derivative
        primary_count = sum(1 for alarm in self.alarm_log if alarm.is_primary)
        derivative_count = total_alarms - primary_count

        # Suppressed alarms
        suppressed_count = sum(1 for alarm in self.alarm_log if alarm.suppressed_by)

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