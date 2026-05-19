"""
Optical Physics Module for OTN Alarm Simulation System
Implements OSNR calculations and optical signal quality metrics
"""

import math
import numpy as np
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass
import sys
import os

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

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

    def __init__(self):
        """Initialize OpticalPhysics with default parameters"""
        self.fiber_params = FiberParameters()
        self.amp_params = AmplifierParameters()
        self.osnr_threshold = 15.0  # dB - typical threshold for DWDM systems
        self.power_margin = 3.0     # dB - power margin for system design

    def calculate_osnr(self, distance_km: float, num_amplifiers: int = 0,
                      initial_power_dbm: float = 0.0) -> float:
        """
        Calculate OSNR for a fiber link

        Args:
            distance_km: Total fiber distance in kilometers
            num_amplifiers: Number of optical amplifiers in the link
            initial_power_dbm: Initial signal power in dBm

        Returns:
            OSNR in dB
        """
        # Fiber attenuation loss
        fiber_loss = self.fiber_params.attenuation_db_per_km * distance_km

        # Total amplifier gain (compensates for fiber loss)
        total_amp_gain = num_amplifiers * self.amp_params.gain_db

        # Final received power
        received_power = initial_power_dbm - fiber_loss + total_amp_gain

        # Noise calculation (simplified model)
        # ASE noise from amplifiers
        ase_noise_db = num_amplifiers * (self.amp_params.noise_figure_db + 10 * math.log10(self.amp_params.gain_db))

        # Signal power at receiver
        signal_power_db = received_power

        # OSNR calculation (simplified)
        # OSNR = Signal Power - Noise Power
        osnr_db = signal_power_db - ase_noise_db

        # Add additional noise factors (simplified)
        # 1. Thermal noise contribution
        thermal_noise_db = -174 + 10 * math.log10(12.5e9)  # Thermal noise for 12.5 GHz bandwidth

        # 2. Nonlinear effects penalty (increases with distance and power)
        nonlinear_penalty = 0.1 * (distance_km / 100) * max(0, signal_power_db - 0)

        # Total noise
        total_noise = max(ase_noise_db, thermal_noise_db) + nonlinear_penalty

        # Final OSNR
        final_osnr = signal_power_db - total_noise

        return max(0, final_osnr)  # Ensure non-negative OSNR

    def calculate_link_budget(self, distance_km: float, num_spans: int = 1,
                             initial_power_dbm: float = 0.0) -> Dict[str, float]:
        """
        Calculate detailed link budget for a fiber link

        Args:
            distance_km: Total fiber distance
            num_spans: Number of fiber spans (between amplifiers)
            initial_power_dbm: Initial transmitted power

        Returns:
            Dictionary containing link budget parameters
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
            "received_power_dbm": final_received_power,
            "osnr_db": self.calculate_osnr(distance_km, num_amplifiers, initial_power_dbm)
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
        Check if received power levels are within acceptable range

        Args:
            received_power_dbm: Received signal power in dBm

        Returns:
            Dictionary containing power level checks
        """
        # Typical receiver sensitivity ranges
        min_acceptable_power = -25.0  # dBm
        max_acceptable_power = -5.0   # dBm
        optimal_power_range = (-15.0, -10.0)  # dBm

        return {
            "is_too_low": received_power_dbm < min_acceptable_power,
            "is_too_high": received_power_dbm > max_acceptable_power,
            "is_optimal": optimal_power_range[0] <= received_power_dbm <= optimal_power_range[1],
            "is_acceptable": min_acceptable_power <= received_power_dbm <= max_acceptable_power,
            "margin_above_min": received_power_dbm - min_acceptable_power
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

    def simulate_power_variation(self, base_power_dbm: float, variation_db: float = 2.0) -> List[float]:
        """
        Simulate power variations over time

        Args:
            base_power_dbm: Base power level in dBm
            variation_db: Maximum variation in dB

        Returns:
            List of power samples with random variations
        """
        # Generate samples with normal distribution
        num_samples = 100
        power_samples = []

        for _ in range(num_samples):
            # Add random variation (Gaussian distribution)
            variation = np.random.normal(0, variation_db / 3)  # 3-sigma rule
            power = base_power_dbm + variation
            power_samples.append(power)

        return power_samples

    def get_fiber_type_characteristics(self, fiber_type: str) -> Dict[str, float]:
        """
        Get physical characteristics for different fiber types

        Args:
            fiber_type: Type of fiber (G.652, G.655, G.657)

        Returns:
            Dictionary containing fiber characteristics
        """
        fiber_characteristics = {
            "G.652": {  # Standard Single-Mode Fiber
                "attenuation_db_per_km": 0.2,
                "dispersion_ps_nm_km": 17.0,
                "pmd_coefficient_ps_sqrt_km": 0.5,
                "effective_area_um2": 80.0
            },
            "G.655": {  # Non-Zero Dispersion-Shifted Fiber
                "attenuation_db_per_km": 0.22,
                "dispersion_ps_nm_km": 2.0,
                "pmd_coefficient_ps_sqrt_km": 0.3,
                "effective_area_um2": 72.0
            },
            "G.657": {  # Bending-Insensitive Fiber
                "attenuation_db_per_km": 0.25,
                "dispersion_ps_nm_km": 17.0,
                "pmd_coefficient_ps_sqrt_km": 0.6,
                "effective_area_um2": 80.0
            }
        }

        return fiber_characteristics.get(fiber_type, fiber_characteristics["G.652"])

    def __str__(self) -> str:
        return f"OpticalPhysics: OSNR threshold={self.osnr_threshold}dB, Power margin={self.power_margin}dB"


# Create a global instance for standalone function access
_physics_instance = OpticalPhysics()


def calculate_osnr(distance_km: float, num_amplifiers: int = 0, initial_power_dbm: float = 0.0) -> float:
    """
    Standalone function to calculate OSNR for a fiber link

    Args:
        distance_km: Total fiber distance in kilometers
        num_amplifiers: Number of optical amplifiers in the link
        initial_power_dbm: Initial signal power in dBm

    Returns:
        OSNR in dB
    """
    return _physics_instance.calculate_osnr(distance_km, num_amplifiers, initial_power_dbm)

