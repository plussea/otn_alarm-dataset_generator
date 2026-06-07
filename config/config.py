"""
Configuration module for OTN alarm sample generator.
All configurable parameters are centralized here for easy adjustment.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Tuple
import os


class GeneratorMode(Enum):
    """Generator operation modes"""
    DEMO = "demo"
    FULL = "full"


@dataclass
class GeneratorConfig:
    """Configuration for alarm sample generator"""

    # Episode/Step configuration
    episode_count: int = 50
    steps_per_episode: int = 100

    # Demo mode configuration
    demo_episodes: int = 2
    demo_steps: int = 10

    # Topology configuration
    mesh_probability: float = 0.9
    node_count_range: Tuple[int, int] = (10, 20)
    mesh_connectivity: float = 0.4

    # Time configuration
    start_time_str: str = "2025/3/5 10:15"
    step_intervals: Tuple[int, int, int] = (6, 12, 72)  # hours

    # Service configuration
    service_coverage_range: Tuple[float, float] = (0.6, 0.9)
    service_count: int = 8

    # Output directories
    topology_dir: str = "data/topology"
    alarm_dataset_dir: str = "data/alarm_datasets"

    # Random seed for reproducibility
    seed: int = 42

    # Alarm severity mapping (internal -> Chinese display)
    SEVERITY_MAP = {
        "CRITICAL": "紧急",
        "MAJOR": "重要",
        "MINOR": "次要",
        "WARNING": "提示"
    }

    # Node type mapping (for display)
    NODE_TYPE_MAP = {
        "NE": "Optical Node",
        "OA": "Optical Amplifier"
    }

    # Alarm severity target distribution (aligned with real data)
    # Target: 紧急 46%, 主要 34%, 次要 16%, 提示 4%
    SEVERITY_TARGET_RATIOS = {
        "紧急": 0.46,
        "重要": 0.34,
        "次要": 0.16,
        "提示": 0.04
    }

    # Unified alarm codes (mapping from alarm name to unified code)
    # Based on real OTN system alarm codes
    UNIFIED_ALARM_CODES = {
        # Physical layer alarms
        "输入光信号丢失(RLOS)": 1921,
        "输入光功率过低(IOP_LOW)": 698,
        "输入光功率过高(IOP_HIGH)": 686,
        "输出光功率过高(OOP_HIGH)": 682,
        "输入光丢失(ILS)": 1919,
        "输出光丢失(OLS)": 1920,
        "增益不足(GAIN_LOW)": 8289,
        "本地缺陷告警(LOC_FAULT)": 5730,
        "连接信号丢失(LINK_LOS)": 5731,
        "激光器软关断(LASER_OFF)": 5621,

        # OTU层
        "OTU帧丢失(OTU_LOF)": 60088,
        "OTU告警指示(OTU_AIS)": 60085,
        "OTU服务层信号失效(OTU_SSF)": 60092,
        "OTU帧丢失-震荡(OTU_LOF-Vibration)": 60089,

        # ODU层
        "ODU帧丢失(ODU_LOF)": 60078,
        "ODU告警指示(ODU_AIS)": 60080,
        "OPU复用结构指示丢失(OPU_MSIM)": 60100,
        "OPU客户信号失效(OPU_CSF)": 60102,

        # PM层
        "PM后向缺陷指示(PM_BDI)": 1522,
        "PM告警指示(PM_AIS)": 1518,
        "PM信号劣化(PM_BIP8_SD)": 1520,
        "PM后向信号劣化(PM_BEI_SD)": 1524,
        "PM开放连接指示(PM_OCI)": 1526,
        "PM服务层信号失效(PM_SSF)": 1530,
        "PM踪迹标识失配(PM_TIM)": 1532,
        "PM连接锁定(PM_LCK)": 1534,

        # SM层
        "SM后向缺陷指示(SM_BDI)": 1502,
        "SM信号劣化(SM_BIP8_SD)": 1500,
        "SM后向信号劣化(SM_BEI_SD)": 1504,
        "SM踪迹标识失配(SM_TIM)": 1510,

        # FEC/GFP层
        "FEC线路信号劣化(FEC_C_SD)": 5200,
        "FEC解码信号劣化(FEC_D_SD)": 5210,
        "GFP客户信号丢失(GFP_CSF)": 5220,
        "GFP层帧定界丢失(GFP_LFD)": 5230,

        # 服务层
        "业务中断告警(SRV_INT)": 7807,
        "业务降级(SER_SLA_DEG)": 7810,

        # 设备/电源
        "单元盘故障(FAIL)": 9100,
        "设备故障(FAIL)": 9101,
        "电源故障告警(POWERALM)": 9200,
        "整机功耗告警(POWER_FULL_ALM)": 9210,
        "整机功耗越限告警(POWER_EXC_THR)": 9220,
        "转速波动(SPEED_FLUCT)": 9230,

        # 保护倒换
        "接收方向主备切换(RX_W_TO_P)": 9300,
        "接收方向备主切换(RX_P_TO_W)": 9310,
        "接收方向等待恢复(RX_SWTR)": 9320,

        # 其他
        "配置失配(CFG_MISMATCH)": 9400,

        # Existing alarm type mappings (English)
        "OTS_LOS": 6120,
        "OSC_LOS": 6061,
        "OMS_LOS_P": 6012,
        "OCH_LOS_P": 5914,
        "IN_PWR_LOW": 7776,
        "IN_PWR_HIGH": 7740,
        "B1_EXC": 7133,
        "MUT_LOS": 8194,
        "LSR_WILL_DIE": 8069,
        "LSR_BCM_ALM": 5690,
        "LASER_SHUT": 5620,
        "ALS_TRIGGERED": 5192,
        "PUMP_OFFLINE": 6224,
        "BUS_ERR": 7358,
        "COMMUN_FAIL": 7489,
        "HARD_ERR": 7675,
        "DBMS_ERROR": 7564,
        "STORAGE_FAIL": 6342,
        "NEID_CONFLICT": 5886,
        "NEIP_CONFUSION": 5887,
        "APS_FAIL": 5205,
        "OTUk_LOF": 8501,
    }

    # Alarm category mapping (layer-based)
    ALARM_CATEGORIES = {
        # Physical layer
        "OTS": "物理层故障",
        "OSC": "物理层故障",
        "OMS": "物理层故障",
        "OCH": "物理层故障",
        "IN_PWR": "物理层故障",
        "OUT_PWR": "物理层故障",
        "BEFFEC": "物理层故障",
        "B1": "物理层故障",
        "MUT": "物理层故障",
        "LSR": "物理层故障",
        "ALS": "物理层故障",
        "LASER": "物理层故障",
        "PUMP": "物理层故障",
        "OA": "物理层故障",
        "ALC": "物理层故障",
        "VOADATA": "物理层故障",
        "WAVE": "物理层故障",
        "SPECTRA": "物理层故障",
        "SERVICE_TYPE": "物理层故障",
        "OCH_OCI": "物理层故障",
        "OOP": "物理层故障",
        "ILS": "物理层故障",
        "OLS": "物理层故障",
        "LOC": "物理层故障",
        "LINK": "物理层故障",
        # Protocol layer
        "OTUk": "协议层故障",
        "OTU_": "协议层故障",
        "ODU": "协议层故障",
        "OPU": "协议层故障",
        "PM_": "协议层故障",
        "SM_": "协议层故障",
        "SRV": "协议层故障",
        "SER_SLA": "协议层故障",
        "TPN": "协议层故障",
        "OSUFLEX": "协议层故障",
        "ETHOAM": "协议层故障",
        "FLOW": "协议层故障",
        "STORM": "协议层故障",
        "SYNC": "协议层故障",
        "LTI": "协议层故障",
        "R_SLIP": "协议层故障",
        "R_OOF": "协议层故障",
        "APS": "协议层故障",
        "K1_K2": "协议层故障",
        "FOP": "协议层故障",
        "PTP": "协议层故障",
        "TIME": "协议层故障",
        "FEC": "协议层故障",
        "GFP": "协议层故障",
        "RX_": "协议层故障",
        # System layer
        "BUS": "系统层故障",
        "COMMUN": "系统层故障",
        "HARD": "系统层故障",
        "XCP": "系统层故障",
        "SWDL": "系统层故障",
        "BIOS": "系统层故障",
        "NEID": "系统层故障",
        "NEIP": "系统层故障",
        "DCN": "系统层故障",
        "SUBNET": "系统层故障",
        "SHELF": "系统层故障",
        "CLUSTER": "系统层故障",
        "SUBRACK": "系统层故障",
        "DBMS": "系统层故障",
        "STORAGE": "系统层故障",
        "DB_MEM": "系统层故障",
        "CFG": "系统层故障",
        # Equipment/Power
        "FAIL": "设备故障",
        "POWER": "设备故障",
        "SPEED": "设备故障",
        "UNIT": "设备故障",
    }

    # Export mode constants
    EXPORT_MODE_LEGACY = "legacy"
    EXPORT_MODE_EXTENDED = "extended"


# Default configuration instance
DEFAULT_CONFIG = GeneratorConfig()


def ensure_dirs(config: GeneratorConfig = None):
    """
    Ensure output directories exist.

    Args:
        config: Configuration instance (uses DEFAULT_CONFIG if None)
    """
    if config is None:
        config = DEFAULT_CONFIG

    os.makedirs(config.topology_dir, exist_ok=True)
    os.makedirs(config.alarm_dataset_dir, exist_ok=True)
    print(f"Output directories prepared:\n- Topology: {config.topology_dir}\n- Alarm datasets: {config.alarm_dataset_dir}")


if __name__ == "__main__":
    # Test configuration loading
    print("OTN Alarm Sample Generator Configuration")
    print("=" * 50)
    config = DEFAULT_CONFIG
    print(f"Episode count: {config.episode_count}")
    print(f"Steps per episode: {config.steps_per_episode}")
    print(f"Mesh probability: {config.mesh_probability}")
    print(f"Node count range: {config.node_count_range}")
    print(f"Step intervals: {config.step_intervals}")
    print(f"Service coverage: {config.service_coverage_range}")

    ensure_dirs(config)
