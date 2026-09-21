"""
Optical Physics Module for OTN Alarm Simulation System
Implements OSNR estimation and optical signal quality metrics.

OSNR authority: `estimate_osnr_db` (rule-of-thumb: 58 + P_ch - NF - 10*log10(N),
unamplified links get a typical floor). This is the single OSNR model in the
codebase; PhysicalTwin delegates to it.

Alarm-derivation thresholds come from config.config.get_thresholds() (single
authority); pass a custom dict to override in tests.
"""

import math
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass

from config.config import get_thresholds


@dataclass
class OpticalSignal:
    """Represents an optical signal with its properties"""
    power_dbm: float  # Signal power in dBm
    osnr_db: float    # Optical Signal to Noise Ratio in dB
    wavelength: float # Wavelength in nm
    cd_ps_nm: float   # Chromatic Dispersion in ps/nm
    pmd_ps: float     # Polarization Mode Dispersion in ps


@dataclass
class FiberParameters:
    """Physical parameters of optical fiber"""
    attenuation_db_per_km: float = 0.2  # Fiber attenuation
    dispersion_ps_nm_km: float = 17.0   # Chromatic dispersion
    pmd_coefficient_ps_sqrt_km: float = 0.5  # PMD coefficient
    nonlinearity_coefficient: float = 1.3e-3  # Nonlinear coefficient


@dataclass
class AmplifierParameters:
    """Optical amplifier parameters"""
    gain_db: float = 20.0        # Amplifier gain
    noise_figure_db: float = 5.0  # Amplifier noise figure
    output_power_dbm: float = 20.0  # Maximum output power


class OpticalPhysics:
    """Handles optical physics calculations for the OTN network"""

    def __init__(self, thresholds: Optional[Dict[str, float]] = None):
        """Initialize OpticalPhysics; thresholds default to config's default tier."""
        self.fiber_params = FiberParameters()
        self.amp_params = AmplifierParameters()
        self.thresholds = dict(thresholds) if thresholds else get_thresholds()
        self.osnr_threshold = self.thresholds["osnr_hard_db"]  # kept for compatibility
        self.power_margin = 3.0     # dB - power margin for system design

    def estimate_osnr_db(self, p_ch_dbm: float, num_amps: int,
                         extra_loss_db: float = 0.0,
                         nominal_tx_dbm: float = 0.0,
                         unamplified_floor_db: float = 45.0) -> float:
        """
        Estimate OSNR via the standard rule-of-thumb (GNPy-lite).

        Each amplifier contributes OSNR = 58 + P_ch - NF (0.1nm reference);
        N amplifiers degrade by 10*log10(N). Unamplified links get a typical
        floor, shifted by the tx deviation from nominal. Extra span loss
        degrades OSNR 1:1.

        Args:
            p_ch_dbm: Per-channel launch power in dBm (incl. any tx delta)
            num_amps: Number of inline optical amplifiers
            extra_loss_db: Additional span loss (e.g. from an impairment)
            nominal_tx_dbm: Nominal launch power the floor is calibrated at
            unamplified_floor_db: OSNR floor for links without amplifiers

        Returns:
            Estimated OSNR in dB (never negative)
        """
        if num_amps <= 0:
            base = unamplified_floor_db + (p_ch_dbm - nominal_tx_dbm)
        else:
            single = 58.0 + p_ch_dbm - self.amp_params.noise_figure_db
            base = single - 10 * math.log10(num_amps)
        return max(0.0, base - extra_loss_db)

    def calculate_link_budget(self, distance_km: float, num_spans: int = 1,
                             initial_power_dbm: float = 0.0) -> Dict[str, float]:
        """
        Calculate detailed link budget for a fiber link

        Args:
            distance_km: Total fiber distance
            num_spans: Number of fiber spans (between amplifiers)
            initial_power_dbm: Initial transmitted power

        Returns:
            Dictionary containing link budget parameters. OSNR is NOT part of
            the budget; use estimate_osnr_db() for that.
        """
        span_length = distance_km / num_spans

        # Fiber losses
        span_loss = self.fiber_params.attenuation_db_per_km * span_length
        total_fiber_loss = span_loss * num_spans

        # Connector losses (2 connectors per span)
        connector_loss = 0.5  # dB per connector
        total_connector_loss = connector_loss * 2 * num_spans

        # System margin
        system_margin = 3.0  # dB

        # Total loss
        total_loss = total_fiber_loss + total_connector_loss + system_margin

        # Received power
        received_power = initial_power_dbm - total_loss

        # Number of amplifiers needed (if any)
        num_amplifiers = max(0, num_spans - 1)

        # Amplifier gain compensation
        amp_gain_compensation = num_amplifiers * self.amp_params.gain_db

        # Final received power with amplification
        final_received_power = received_power + amp_gain_compensation

        return {
            "span_length_km": span_length,
            "span_loss_db": span_loss,
            "total_fiber_loss_db": total_fiber_loss,
            "total_connector_loss_db": total_connector_loss,
            "system_margin_db": system_margin,
            "total_loss_db": total_loss,
            "num_amplifiers": num_amplifiers,
            "received_power_dbm": final_received_power
        }

    def calculate_chromatic_dispersion(self, distance_km: float, wavelength_nm: float = 1550.0) -> float:
        """
        Calculate chromatic dispersion for a fiber link

        Args:
            distance_km: Fiber distance in kilometers
            wavelength_nm: Optical wavelength in nanometers

        Returns:
            Total chromatic dispersion in ps/nm
        """
        # Chromatic dispersion accumulates linearly with distance
        total_cd = self.fiber_params.dispersion_ps_nm_km * distance_km

        # Wavelength dependence (simplified model)
        # Dispersion varies with wavelength around 1550nm
        wavelength_factor = 1.0 + 0.0001 * (wavelength_nm - 1550.0)

        return total_cd * wavelength_factor

    def calculate_pmd(self, distance_km: float) -> float:
        """
        Calculate Polarization Mode Dispersion for a fiber link

        Args:
            distance_km: Fiber distance in kilometers

        Returns:
            Total PMD in picoseconds
        """
        # PMD accumulates with square root of distance
        total_pmd = self.fiber_params.pmd_coefficient_ps_sqrt_km * math.sqrt(distance_km)

        return total_pmd

    def check_power_levels(self, received_power_dbm: float) -> Dict[str, bool]:
        """
        Check received power against the configured thresholds.

        Args:
            received_power_dbm: Received signal power in dBm

        Returns:
            Dictionary containing power level checks; "is_los" uses the
            LOS threshold, "is_too_low" the low-power (sensitivity) threshold,
            "is_too_high" the overload threshold.
        """
        t = self.thresholds
        min_acceptable_power = t["rx_power_low_dbm"]
        max_acceptable_power = t["rx_power_high_dbm"]
        optimal_power_range = (-15.0, -10.0)  # dBm

        return {
            "is_los": received_power_dbm <= t["rx_power_los_dbm"],
            "is_too_low": received_power_dbm < min_acceptable_power,
            "is_too_high": received_power_dbm > max_acceptable_power,
            "is_optimal": optimal_power_range[0] <= received_power_dbm <= optimal_power_range[1],
            "is_acceptable": min_acceptable_power <= received_power_dbm <= max_acceptable_power,
            "margin_above_min": received_power_dbm - min_acceptable_power
        }

    def check_osnr(self, osnr_db: float) -> Dict[str, bool]:
        """
        Check OSNR against the configured hard/warn thresholds.

        Returns:
            {"osnr_collapsed": <= hard, "osnr_warning": hard < x <= warn,
             "osnr_acceptable": > warn-ish (>= hard), "osnr_margin_db": ...}
        """
        t = self.thresholds
        hard = t["osnr_hard_db"]
        warn = t["osnr_warn_db"]
        return {
            "osnr_collapsed": osnr_db <= hard,
            "osnr_warning": hard < osnr_db <= warn,
            "osnr_acceptable": osnr_db > hard,
            "osnr_margin_db": osnr_db - hard
        }

    def evaluate_link_quality(self, distance_km: float, received_power_dbm: float,
                            osnr_db: float) -> Dict[str, any]:
        """
        Evaluate overall link quality and potential issues

        Args:
            distance_km: Link distance in kilometers
            received_power_dbm: Received signal power in dBm
            osnr_db: Measured OSNR in dB

        Returns:
            Dictionary containing quality assessment
        """
        # Power quality checks
        power_checks = self.check_power_levels(received_power_dbm)

        # OSNR quality check
        osnr_margin = osnr_db - self.osnr_threshold
        osnr_acceptable = osnr_db >= self.osnr_threshold

        # Dispersion calculations
        total_cd = self.calculate_chromatic_dispersion(distance_km)
        total_pmd = self.calculate_pmd(distance_km)

        # CD penalty (simplified model)
        cd_penalty = min(3.0, (total_cd / 2000.0) ** 2)  # Penalty increases with high CD

        # PMD penalty (simplified model)
        pmd_penalty = min(2.0, (total_pmd / 50.0) ** 2)  # Penalty increases with high PMD

        # Overall link quality score (0-100)
        quality_score = 100

        # Deduct points for various issues
        if not power_checks["is_acceptable"]:
            quality_score -= 30
        elif not power_checks["is_optimal"]:
            quality_score -= 10

        if not osnr_acceptable:
            quality_score -= 40
        elif osnr_margin < 3.0:
            quality_score -= 15

        quality_score -= (cd_penalty * 10)
        quality_score -= (pmd_penalty * 10)

        # Determine quality level
        if quality_score >= 90:
            quality_level = "EXCELLENT"
        elif quality_score >= 75:
            quality_level = "GOOD"
        elif quality_score >= 60:
            quality_level = "FAIR"
        elif quality_score >= 40:
            quality_level = "POOR"
        else:
            quality_level = "CRITICAL"

        return {
            "quality_score": max(0, min(100, quality_score)),
            "quality_level": quality_level,
            "power_acceptable": power_checks["is_acceptable"],
            "osnr_acceptable": osnr_acceptable,
            "osnr_margin_db": osnr_margin,
            "total_cd_ps_nm": total_cd,
            "total_pmd_ps": total_pmd,
            "cd_penalty_db": cd_penalty,
            "pmd_penalty_db": pmd_penalty,
            "recommendations": self._generate_recommendations(power_checks, osnr_acceptable,
                                                             total_cd, total_pmd)
        }

    def _generate_recommendations(self, power_checks: Dict[str, bool],
                                osnr_acceptable: bool, total_cd: float,
                                total_pmd: float) -> List[str]:
        """Generate recommendations for link improvement"""
        recommendations = []

        if not power_checks["is_acceptable"]:
            if power_checks["is_too_low"]:
                recommendations.append("Increase transmit power or add optical amplifier")
            elif power_checks["is_too_high"]:
                recommendations.append("Add optical attenuator to reduce received power")

        if not osnr_acceptable:
            recommendations.append("Improve OSNR with better amplifiers or reduced span loss")

        if total_cd > 1500:
            recommendations.append("Consider dispersion compensation modules")

        if total_pmd > 30:
            recommendations.append("Check for PMD issues, consider low-PMD fiber")

        if not recommendations:
            recommendations.append("Link parameters are within acceptable ranges")

        return recommendations

    def __str__(self) -> str:
        return f"OpticalPhysics: OSNR threshold={self.osnr_threshold}dB, Power margin={self.power_margin}dB"
