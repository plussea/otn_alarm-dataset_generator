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

    # Ground-truth dataset artifacts (Phase 1: truth-first rebuild)
    dossier_filename_tpl: str = "dossier_ep{}.json"
    benchmark_filename: str = "benchmark.parquet"
    dataset_card_filename: str = "dataset_card.md"

    # Evaluation field generation
    false_root_candidate_cap: int = 5
    difficulty_alarm_thresholds: Tuple[int, int] = (10, 30)  # easy < t1 <= medium < t2 <= hard

    # Long-tail intervention modes (Phase 2: causal intervention)
    long_tail_ratio: float = 0.2  # Fraction of steps using a long-tail intervention mode
    long_tail_modes: Tuple[str, ...] = ("multi_fault", "intermittent", "masked", "recovery")
    max_concurrent_faults: int = 3  # Max simultaneous interventions for multi_fault
    intermittent_max_cycles: int = 3  # Max raise/clear cycles for intermittent faults

    # Physical twin (Phase 3: fault -> state -> alarm)
    physical_twin_enabled: bool = True
    twin_link_length_range_km: Tuple[float, float] = (40.0, 120.0)  # Per-link fiber length
    twin_span_length_km: float = 80.0  # Span length between optical amplifiers
    twin_tx_power_dbm: float = 0.0  # Default launch power

    # Per-channel DWDM model (physical model stage A: channel selectivity)
    twin_channel_count: int = 40  # DWDM channels per link (Ch1..Ch40)
    twin_gain_tilt_db: float = 2.0  # EDFA gain tilt, edge-to-edge across the band
    twin_channel_variation_db: float = 0.5  # Per-channel mux/connector loss variation (±)

    # S07 pump-failure cascade (gain loss propagates downstream)
    twin_cascade_max_depth: int = 3  # Downstream hops that keep an OSNR penalty
    twin_cascade_osnr_decay: float = 0.6  # Per-hop decay of the cascade OSNR penalty

    # Alarm processing model (physical model stage C: hysteresis + soak)
    alarm_raise_soak_min: float = 2.0  # Sustained violation before an alarm raises
    alarm_clear_soak_min: float = 5.0  # Sustained recovery before it clears
    alarm_hysteresis_db: float = 1.0  # Clear margin required beyond the raise threshold

    # Time trajectories (stage C: intermittent/recovery emerge from physics)
    trajectory_sample_interval_min: float = 5.0  # State sampling interval
    intermittent_walk_std_db: float = 1.5  # Fluctuation std for intermittent faults

    # Measurement model (physical model stage D: telemetry != truth)
    measurement_noise_std_db: float = 0.3  # Gaussian readout noise on power/OSNR
    measurement_quant_step_db: float = 0.1  # Telemetry quantization step
    measurement_missing_prob: float = 0.02  # Per-sample telemetry dropout (series)

    # Real-data calibration (Phase 3: distribution alignment)
    calibration_enabled: bool = True
    real_alarm_csv_path: str = "true_data/查询告警日志.csv"  # Historical alarm log (optional)
    default_time_jitter_min: float = 2.0  # Fallback event-time jitter std (minutes)
    default_clear_delay_min: float = 30.0  # Fallback recovery clear delay (minutes)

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


# Default configuration instance
DEFAULT_CONFIG = GeneratorConfig()


# State -> alarm thresholds (Phase 3: fault -> state -> alarm).
# Single authority for alarm-derivation thresholds; core modules query them
# via get_thresholds(). The structure reserves per-rate tiers ("10G", "100G",
# ...) — only "default" exists for now; adding a tier is data-only.
STATE_THRESHOLDS = {
    "default": {
        "rx_power_los_dbm": -28.0,      # rx at or below -> LOS (loss of signal)
        "rx_power_low_dbm": -25.0,      # LOS..this -> IN_PWR_LOW
        "rx_power_high_dbm": -5.0,      # rx above this -> IN_PWR_HIGH (overload)
        "osnr_hard_db": 15.0,           # at or below -> signal undecodable (BEFFEC_EXC)
        "osnr_warn_db": 20.0,           # hard..this -> degradation warning (OSNR_WARNING)
        "tx_power_min_dbm": -5.0,       # laser low-power threshold
        "amp_gain_loss_warn_db": 3.0,   # amplifier gain-drop alarm threshold
    },
    # Future: "10G": {...}, "100G": {...}
}


def get_thresholds(rate: str = None) -> dict:
    """State->alarm thresholds for a rate tier; falls back to the default tier."""
    if rate and rate in STATE_THRESHOLDS:
        return STATE_THRESHOLDS[rate]
    return STATE_THRESHOLDS["default"]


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
