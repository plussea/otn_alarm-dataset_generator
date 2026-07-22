"""
Intervention Sampler - Declarative fault-injection plans (Phase 2).
Inspired by Chaos Mesh: interventions are composable, reproducible and
parameterized. Each plan describes which causal-graph nodes are intervened,
with which scenario, and under which long-tail pattern.
"""

import random
from dataclasses import dataclass, field
from typing import List, Tuple, Optional

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.config import GeneratorConfig
from generator.scenario_sampler import ScenarioSampler


@dataclass
class Intervention:
    """One fault intervention on a causal-graph node."""
    scenario_id: str
    target_node: Optional[str] = None
    target_edge: Optional[List[str]] = None
    intensity: float = 1.0
    role: str = "primary"  # primary | secondary | masked | masking


@dataclass
class InterventionPlan:
    """Declarative injection plan for one step."""
    mode: str = "normal"  # normal | multi_fault | intermittent | masked | recovery
    interventions: List[Intervention] = field(default_factory=list)
    cycles: int = 1            # intermittent: number of raise/clear cycles
    clear_at_end: bool = False  # recovery: append clear events after raises


class InterventionSampler:
    """
    Samples intervention plans: mostly single-fault normal steps, plus a
    configurable ratio of long-tail patterns (multi-fault, intermittent,
    masked, recovery).
    """

    def __init__(self, config: GeneratorConfig = None,
                 scenario_sampler: ScenarioSampler = None):
        """
        Initialize the intervention sampler.

        Args:
            config: Configuration instance
            scenario_sampler: Existing scenario/location sampler to reuse
        """
        self.config = config or GeneratorConfig()
        self.scenario_sampler = scenario_sampler or ScenarioSampler()
        # Phase 3: calibrated scenario sampling weights (scenario_id -> weight).
        # When set, scenario choice follows the fitted real-data distribution
        # instead of the balanced undersampling history.
        self.scenario_weights: dict = {}

    def sample_plan(self, nodes: List[str],
                    edges: List[List[str]]) -> InterventionPlan:
        """
        Sample the intervention plan for one step.

        Args:
            nodes: Topology node ids
            edges: Topology edges

        Returns:
            InterventionPlan for this step
        """
        if not self.config.long_tail_modes or random.random() >= self.config.long_tail_ratio:
            return InterventionPlan(mode="normal",
                                    interventions=[self._sample_intervention(nodes, edges)])

        mode = random.choice(list(self.config.long_tail_modes))

        if mode == "multi_fault":
            count = random.randint(2, self.config.max_concurrent_faults)
            interventions = []
            for i in range(count):
                role = "primary" if i == 0 else "secondary"
                interventions.append(self._sample_intervention(nodes, edges, role=role))
            return InterventionPlan(mode=mode, interventions=interventions)

        if mode == "intermittent":
            cycles = random.randint(2, self.config.intermittent_max_cycles)
            return InterventionPlan(mode=mode,
                                    interventions=[self._sample_intervention(nodes, edges)],
                                    cycles=cycles)

        if mode == "masked":
            # Two faults on the same target: the second (masking) dominates
            target_node, target_edge = self.scenario_sampler.sample_failure_location(nodes, edges)
            masked = Intervention(
                scenario_id=self._sample_scenario(),
                target_node=target_node, target_edge=target_edge,
                intensity=0.5, role="masked"
            )
            masking = Intervention(
                scenario_id=self._sample_scenario(),
                target_node=target_node, target_edge=target_edge,
                intensity=1.0, role="masking"
            )
            return InterventionPlan(mode=mode, interventions=[masked, masking])

        # recovery
        return InterventionPlan(mode="recovery",
                                interventions=[self._sample_intervention(nodes, edges)],
                                clear_at_end=True)

    def _sample_intervention(self, nodes: List[str], edges: List[List[str]],
                             role: str = "primary") -> Intervention:
        """Sample one intervention (scenario + injection point)."""
        scenario_id = self._sample_scenario()
        target_node, target_edge = self.scenario_sampler.sample_failure_location(nodes, edges)
        return Intervention(scenario_id=scenario_id, target_node=target_node,
                            target_edge=target_edge, role=role)

    def _sample_scenario(self) -> str:
        """Sample a scenario id, honoring calibrated weights when available."""
        if self.scenario_weights:
            from generator.scenario_sampler import ALL_SCENARIOS
            weights = [self.scenario_weights.get(sid, 0.0) for sid in ALL_SCENARIOS]
            if any(w > 0 for w in weights):
                scenario = random.choices(ALL_SCENARIOS, weights=weights, k=1)[0]
                self.scenario_sampler.scenario_history.append(scenario)
                return scenario
        return self.scenario_sampler.sample_scenario()
