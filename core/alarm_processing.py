"""
Alarm processing model (physical model stage C).

Real NMS alarm generation is not an instantaneous function of the measured
value: a violation must persist for a soak time before the alarm raises, and
the value must recover past a hysteresis margin for a clear-soak time before
the alarm clears. This module turns a sampled observable series into
raise/clear lifecycle events, so intermittent flapping and recovery timing
emerge from physics instead of being scripted.

The observable is a *margin* in dB: margin < 0 means the threshold is
violated (e.g. rx_power - low_threshold). Raise requires margin < 0 sustained
for `raise_soak_min`; clear requires margin > `hysteresis_db` sustained for
`clear_soak_min`.
"""

from typing import List, Tuple


def apply_alarm_processing(samples: List[Tuple[float, float]],
                           raise_soak_min: float = 2.0,
                           clear_soak_min: float = 5.0,
                           hysteresis_db: float = 1.0
                           ) -> List[Tuple[float, str]]:
    """Convert a (time_min, margin_db) series into raise/clear events.

    Args:
        samples: (t_min, margin_db) pairs in ascending time order; margin < 0
            means the alarm condition holds
        raise_soak_min: how long the violation must persist to raise
        clear_soak_min: how long recovery must persist to clear
        hysteresis_db: margin must exceed this (positive) value to clear

    Returns:
        [(t_min, "raise" | "clear")] in time order, starting with "raise" if
        any. The event time is when the condition *started* (soak look-back),
        matching NMS behavior of dating the alarm at violation onset.
    """
    events: List[Tuple[float, str]] = []
    raised = False
    violation_since = None  # t when the current violation run started
    recovery_since = None   # t when the current recovery run started

    for t, margin in samples:
        violated = margin < 0.0
        recovered = margin > hysteresis_db

        if not raised:
            if violated:
                if violation_since is None:
                    violation_since = t
                if t - violation_since >= raise_soak_min:
                    events.append((violation_since, "raise"))
                    raised = True
                    violation_since = None
            else:
                violation_since = None
        else:
            if recovered:
                if recovery_since is None:
                    recovery_since = t
                if t - recovery_since >= clear_soak_min:
                    events.append((recovery_since, "clear"))
                    raised = False
                    recovery_since = None
            else:
                recovery_since = None
            # A raise-soak re-arms only after a clear; re-violation while
            # raised needs no action
            violation_since = None

    return events


def margin_db(link_state: dict, thresholds: dict) -> float:
    """Worst-case alarm margin of a link state, in dB.

    Combines the two alarm-bearing observables (rx power vs the low-power
    threshold, OSNR vs the warn threshold) into a single margin: negative
    means at least one threshold is violated. LOS is subsumed: a LOS-level rx
    power is far below the low-power threshold.
    """
    rx_margin = link_state["rx_power_dbm"] - thresholds["rx_power_low_dbm"]
    osnr_margin = link_state["osnr_db"] - thresholds["osnr_warn_db"]
    return min(rx_margin, osnr_margin)
