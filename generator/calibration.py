"""
Real-data Calibration (Phase 3).
Fits a calibration profile from a historical alarm log CSV (CausalTime-style
semi-synthetic alignment): alarm-name frequencies, severity distribution,
inter-arrival jitter, clear delay and scenario sampling weights. When no real
data is available, falls back to a rule-based default profile and reports the
fallback via `fitted=False` so the dataset card can record the known bias.
"""

import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any, Tuple

import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.config import GeneratorConfig

# Tolerant column-name candidates for historical alarm logs
_NAME_COLS = ("名称", "告警名称", "alarm_name")
_TIME_COLS = ("发生时间", "最近发生时间", "occur_time")
_SEVERITY_COLS = ("级别", "告警级别", "severity")
_CLEAR_COLS = ("清除时间", "clear_time")


@dataclass
class CalibrationProfile:
    """Distribution profile fitted from historical alarms (or fallback)."""
    fitted: bool = False
    source_path: Optional[str] = None
    record_count: int = 0
    alarm_name_freq: Dict[str, int] = field(default_factory=dict)
    severity_dist: Dict[str, float] = field(default_factory=dict)
    time_jitter_min: float = 2.0       # Std of event-time jitter (minutes)
    clear_delay_min: float = 30.0      # Mean raise->clear delay (minutes)
    scenario_weights: Dict[str, float] = field(default_factory=dict)  # scenario_id -> weight
    top_cooccurrence: List[Tuple[str, str, int]] = field(default_factory=list)

    def summary(self) -> Dict[str, Any]:
        """Compact summary for the dataset card."""
        return {
            "fitted": self.fitted,
            "source_path": self.source_path,
            "record_count": self.record_count,
            "time_jitter_min": round(self.time_jitter_min, 2),
            "clear_delay_min": round(self.clear_delay_min, 2),
            "weighted_scenarios": len(self.scenario_weights),
            "top_alarms": sorted(self.alarm_name_freq.items(),
                                 key=lambda kv: kv[1], reverse=True)[:5],
        }


def _pick_column(df, candidates) -> Optional[str]:
    for col in candidates:
        if col in df.columns:
            return col
    return None


def fit_from_csv(path: str, alarm_to_scenario: Dict[str, str] = None,
                 config: GeneratorConfig = None) -> CalibrationProfile:
    """
    Fit a calibration profile from a historical alarm log CSV.

    Args:
        path: Path to the historical CSV (Chinese alarm-log schema)
        alarm_to_scenario: alarm name -> scenario_id mapping for weight fitting
        config: Configuration instance

    Returns:
        CalibrationProfile (fitted=False with defaults if the file is unusable)
    """
    config = config or GeneratorConfig()
    profile = CalibrationProfile(
        time_jitter_min=config.default_time_jitter_min,
        clear_delay_min=config.default_clear_delay_min,
    )

    if not path or not os.path.exists(path):
        return profile

    try:
        import pandas as pd
        df = pd.read_csv(path, encoding="utf-8-sig")
    except Exception as e:
        print(f"  Calibration: failed to read {path}: {e}, using default profile")
        return profile

    name_col = _pick_column(df, _NAME_COLS)
    time_col = _pick_column(df, _TIME_COLS)
    if not name_col or not time_col:
        print(f"  Calibration: required columns missing in {path}, using default profile")
        return profile

    profile.fitted = True
    profile.source_path = path
    profile.record_count = len(df)

    # Alarm-name frequency
    profile.alarm_name_freq = df[name_col].dropna().value_counts().to_dict()

    # Severity distribution
    sev_col = _pick_column(df, _SEVERITY_COLS)
    if sev_col:
        counts = df[sev_col].dropna().value_counts()
        total = counts.sum()
        profile.severity_dist = {str(k): round(v / total, 4) for k, v in counts.items()}

    # Inter-arrival jitter: std of gaps between consecutive alarms (minutes)
    times = pd.to_datetime(df[time_col], errors="coerce").dropna().sort_values()
    if len(times) > 2:
        gaps_min = times.diff().dropna().dt.total_seconds() / 60.0
        gaps_min = gaps_min[gaps_min >= 0]
        if len(gaps_min) > 1:
            # Jitter is the fine-grained deviation, capped to stay sane
            profile.time_jitter_min = float(min(30.0, max(0.5, gaps_min.std() / 10.0)))

    # Clear delay: mean raise->clear gap when a clear-time column exists
    clear_col = _pick_column(df, _CLEAR_COLS)
    if clear_col:
        clears = pd.to_datetime(df[clear_col], errors="coerce")
        occurs = pd.to_datetime(df[time_col], errors="coerce")
        delays = ((clears - occurs).dt.total_seconds() / 60.0).dropna()
        delays = delays[delays > 0]
        if len(delays) > 0:
            profile.clear_delay_min = float(min(24 * 60.0, max(1.0, delays.mean())))

    # Scenario sampling weights from alarm-name frequencies
    if alarm_to_scenario:
        weights: Dict[str, float] = {}
        for alarm_name, freq in profile.alarm_name_freq.items():
            sid = alarm_to_scenario.get(str(alarm_name))
            if sid:
                weights[sid] = weights.get(sid, 0.0) + float(freq)
        if weights:
            profile.scenario_weights = weights

    # Top co-occurring alarm pairs (same 10-minute bucket heuristic)
    if len(times) > 10:
        bucket = times.dt.floor("10min")
        cooc: Dict[Tuple[str, str], int] = {}
        names = df.loc[times.index, name_col].astype(str)
        for _, group in names.groupby(bucket):
            uniq = sorted(set(group))
            for i in range(len(uniq)):
                for j in range(i + 1, len(uniq)):
                    pair = (uniq[i], uniq[j])
                    cooc[pair] = cooc.get(pair, 0) + 1
        profile.top_cooccurrence = sorted(
            ((a, b, c) for (a, b), c in cooc.items()),
            key=lambda x: x[2], reverse=True
        )[:10]

    return profile


def default_profile(config: GeneratorConfig = None) -> CalibrationProfile:
    """Rule-based fallback profile (no real data)."""
    config = config or GeneratorConfig()
    return CalibrationProfile(
        fitted=False,
        time_jitter_min=config.default_time_jitter_min,
        clear_delay_min=config.default_clear_delay_min,
    )


def load_calibration_profile(config: GeneratorConfig,
                             alarm_to_scenario: Dict[str, str] = None
                             ) -> CalibrationProfile:
    """
    Load the calibration profile: fit from the configured real-data CSV when
    present, otherwise fall back to the default profile.
    """
    if not config.calibration_enabled:
        return default_profile(config)
    profile = fit_from_csv(config.real_alarm_csv_path, alarm_to_scenario, config)
    if profile.fitted:
        print(f"  Calibration: fitted from {profile.source_path} "
              f"({profile.record_count} records, "
              f"jitter={profile.time_jitter_min:.2f}min, "
              f"clear_delay={profile.clear_delay_min:.1f}min)")
    else:
        print("  Calibration: no real data, using default profile (known bias)")
    return profile
