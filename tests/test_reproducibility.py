"""
Reproducibility contract tests for the injectable-rng refactor.

The generation chain must not depend on the implicit global ``random``
state: a step is replayable from its seed alone. These tests assert that
same-seed runs produce byte-identical event streams, that different seeds
actually diverge, and that ScenarioSampler's ``seed`` parameter is a real
randomness source (not a stored-but-unused dead parameter).
"""

import random

from core.physical_twin import PhysicalTwin
from core.simulation_engine import OTNSimulationEngine
from generator.intervention_executor import execute_intervention_plan
from generator.intervention_sampler import Intervention, InterventionPlan
from generator.scenario_sampler import ScenarioSampler

TOPO_SEED = 42
STEP_SEED = TOPO_SEED * 1000 + 1
NODE_COUNT = 6


def build_engine(topo_seed: int = TOPO_SEED) -> OTNSimulationEngine:
    """Fresh engine whose full setup chain draws from random.Random(topo_seed)."""
    engine = OTNSimulationEngine(rng=random.Random(topo_seed))
    assert engine.initialize_network("RING", NODE_COUNT)
    engine.create_services(5, path_type="long")
    engine.set_physical_twin(PhysicalTwin(engine.current_network, seed=topo_seed))
    return engine


def run_plan(step_seed: int = STEP_SEED, topo_seed: int = TOPO_SEED):
    """Execute a two-intervention plan with calibration=None (offsets exact)."""
    engine = build_engine(topo_seed)
    engine.set_rng(random.Random(step_seed))
    # No explicit targets: the engine resolves injection points from its rng
    plan = InterventionPlan(mode="normal", interventions=[
        Intervention(scenario_id="S01", intensity=1.0, role="primary"),
        Intervention(scenario_id="S04", intensity=1.0, role="primary"),
    ])
    events, roots, _, _ = execute_intervention_plan(
        engine, plan, calibration=None, rng=random.Random(step_seed)
    )
    return events


def event_signature(events):
    """The fields that define the observable event stream."""
    return [
        (e.event_id, e.alarm_type.value, e.node_id, e.occur_offset_min)
        for e in events
    ]


def test_same_seed_reproduces_event_stream():
    """Two independent runs with identical seeds produce identical events."""
    sig_a = event_signature(run_plan())
    sig_b = event_signature(run_plan())
    assert sig_a, "plan produced no events; nothing to compare"
    assert sig_a == sig_b


def test_different_seed_diverges():
    """At least one nearby seed must change the event stream."""
    baseline = event_signature(run_plan(step_seed=STEP_SEED))
    for offset in range(1, 20):
        other = event_signature(run_plan(step_seed=STEP_SEED + offset))
        if other != baseline:
            return
    raise AssertionError("20 different step seeds all produced identical streams")


def test_scenario_sampler_seed_is_live():
    """Two ScenarioSampler(seed=7) instances produce the same scenario sequence."""
    sampler_a = ScenarioSampler(seed=7)
    sampler_b = ScenarioSampler(seed=7)
    seq_a = [sampler_a.sample_scenario() for _ in range(25)]
    seq_b = [sampler_b.sample_scenario() for _ in range(25)]
    assert seq_a == seq_b

    # And the seed actually steers sampling: a different seed diverges
    # (25 draws make an accidental full match astronomically unlikely)
    sampler_c = ScenarioSampler(seed=8)
    seq_c = [sampler_c.sample_scenario() for _ in range(25)]
    assert seq_c != seq_a


def test_sampler_failure_location_uses_own_rng():
    """Failure-location sampling is reproducible per seeded instance."""
    nodes = ["N1", "N2", "N3", "N4", "N5"]
    edges = [["N1", "N2"], ["N2", "N3"], ["N3", "N4"], ["N4", "N5"]]
    sampler_a = ScenarioSampler(seed=11)
    sampler_b = ScenarioSampler(seed=11)
    locs_a = [sampler_a.sample_failure_location(nodes, edges) for _ in range(10)]
    locs_b = [sampler_b.sample_failure_location(nodes, edges) for _ in range(10)]
    assert locs_a == locs_b
