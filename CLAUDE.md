# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

This is an OTN (Optical Transport Network) Advanced Fault Simulation System - a sophisticated network fault analysis tool that implements 20 predefined fault scenarios based on Graph Theory and OTN Layer Hierarchy. The system provides realistic alarm generation and propagation analysis with bidirectional (downstream AIS, upstream BDI) propagation modeling.

## Development Commands

### Running the Application
```bash
# Primary entry point - Streamlit web interface
uv run streamlit run otn_advanced_sim.py

# Batch dataset generation demo
uv run python main_generator.py --demo
```

### Installing Dependencies
```bash
uv sync
```

### Testing
```bash
# Full test suite (21 tests: thresholds, propagation, executor order, reproducibility)
uv run pytest tests/ -q
```

## Architecture

### Entry Point
- **[otn_advanced_sim.py](otn_advanced_sim.py)** - Streamlit web application providing interactive UI for network topology generation, fault injection, and alarm visualization

### Core Modules (`core/`)

The core modules follow a layered architecture pattern:

1. **[network_graph.py](core/network_graph.py)** - `NetworkGraph` class
   - Manages network topology creation (MESH, RING, STAR)
   - Handles pathfinding using NetworkX
   - Uses Haversine formula for geographic distance calculation
   - Nodes: OTN sites (OADM, OXC, ROADM) with capacity/attributes
   - Links: Fiber connections with distance, fiber_type, capacity

2. **[service_manager.py](core/service_manager.py)** - `ServiceManager`, `ServicePath` classes
   - Creates and manages service paths (Business Paths)
   - Supports long-path services (70-80% of network nodes) and short-path services
   - Tracks service status (ACTIVE, FAILED, DEGRADED)
   - Methods for edge containment checking, upstream/downstream slicing

3. **[enhanced_propagator.py](core/enhanced_propagator.py)** - `EnhancedAlarmPropagator` class
   - Implements 20 predefined fault scenarios (S01-S20)
   - Handles alarm generation with suppression rules
   - Models OTN layer hierarchy (Physical → OTS → OTU → ODU → OCH)
   - Bidirectional propagation: downstream AIS, upstream BDI
   - 80+ alarm types with severity levels (CRITICAL, MAJOR, MINOR, WARNING)
   - Ground-truth linkage: each `EnhancedAlarmEvent` carries `event_id` / `chain_id` / `parent_alarm_id`; actual injection point exposed via `last_injection`

4. **[simulation_engine.py](core/simulation_engine.py)** - `OTNSimulationEngine` class
   - Main orchestration layer coordinating all components
   - `SimulationRequest` / `SimulationResult` dataclasses (result records `target_node` / `target_edge` as ground truth, plus the cumulative `physical_state` snapshot)
   - Topology assembly via `engine.load_topology(ng, sm, graph)` — the only supported wiring path (both UI modes and the generator use it)
   - Scenario enumeration via `list_all_scenarios()` (delegates to the scenario registry)

5. **[physics.py](core/physics.py)** - `OpticalPhysics` class
   - OSNR (Optical Signal-to-Noise Ratio) calculations
   - Link budget analysis with fiber attenuation, amplifier gain
   - Chromatic dispersion (CD) and PMD calculations
   - Fiber type characteristics: G.652 (standard SMF), G.655 (NZ-DSF), G.657 (bending-insensitive)
   - Power level checks and link quality scoring (0-100 scale)
   - Dataclasses: `OpticalSignal`, `FiberParameters`, `AmplifierParameters`

6. **[physical_twin.py](core/physical_twin.py)** - `PhysicalTwin` class (Phase 3)
   - Per-link deterministic fiber lengths / span & amplifier layout (seeded)
   - Baseline rx power / OSNR / link quality from `physics.py` (`estimate_osnr_db`: 58 + P_ch − NF − 10·log10(N) rule-of-thumb, the single OSNR model in the codebase)
   - Scenario impairments for all physical scenarios (S01–S10, mapped in `core/scenario_registry.py`) degrade or cut links: fault -> state -> alarm. The engine computes cumulative twin state per intervention and passes a physical context to the propagator; the eight state-gated scenarios (S01–S07, S10) derive alarms from measured thresholds (rx power / OSNR / LOS status) instead of replaying templates. S08/S09 (kind `none`, logical-detection scenarios) and all S11–S20 keep template replay.
   - Per-channel model (stage A): each link carries 40 DWDM channels with deterministic offsets (gain tilt + seeded per-channel variation) via `channel_states()` / `channel_classification()`; S05/S07 service propagation is gated per service by whether its own channel newly crossed a threshold
   - Gain cascade (S07, kind `gain_cascade`): incident links drop in power + OSNR (node_tx surface); links 2..`cascade_max_depth` hops away keep an OSNR-only penalty decaying by `cascade_osnr_decay` per hop (downstream amplifiers restore power, not OSNR)

### Frontend (`otn_advanced_sim.py`)

Streamlit entry with two modes (both on the **core engine**, `core/simulation_engine.py`):

- **自动生成模式** (`run_auto_mode`) - sidebar wizard (① topology ② services ③ fault injection) with seed input and step progress; fault injection builds a declarative `InterventionPlan` (scenario + target + intensity + mode: normal / multi_fault / intermittent / masked / recovery) executed via `generator/intervention_executor.py`; main area tabs: topology & services / alarm events / propagation chains (chain_id tree) / physical state (twin link table) / export (dossier JSON + 5-column CSV)
- **人工网管配置模式** (`run_manual_config_wizard`) - 4-phase wizard (NE creation / rack boards / cable spans / lambda assignment + simulation), topology built by `ManualTopologyBuilder`

### Generator Modules (`generator/`)

Dataset generation pipeline (entry: `main_generator.py`). Produces four data objects per run (see prd.md §8):

1. **`alarm_view.csv`** (per-step `alarm_ep{N}_step{M}.csv`, fixed 5 columns) - model-input view, backward compatible
2. **`dossier_ep{N}.json`** (`dossier_exporter.py`) - per-episode ground-truth dossier: topology ref, services, and per-step truth assembled by `truth_builder.py` (sample identity / root cause / propagation / business impact / evaluation)
3. **`benchmark.parquet`** (`benchmark_exporter.py`) - one row per step: flattened truth fields + features + train/val/test split + difficulty tier (requires pyarrow)
4. **`dataset_card.md`** (`dataset_card.py`) - governance report: coverage, distributions, long-tail ratio, known biases

The dossier alarm entries (`truth_builder.py`) are the single serialization authority — truth fields (`chain_id`, `parent_alarm_id`, `is_suppressed`, `propagation_level`, `service_id`, `event_kind`, `evidence`) live there, and the 5-column CSV is derived from them by `alarm_exporter.py` (`build_csv_rows` / `export_step_csv`, non-clear events only). Root-cause records are assembled by `truth_builder.build_root_record` (called from `intervention_executor.py`). Reproducibility: per-episode and per-step derived seeds (`config.seed + episode_idx`, then `episode_seed * 1000 + step_idx`); stable hashing (`_stable_hash`) replaces built-in `hash()` in core.

Phase 2 (causal intervention layer): each step is driven by a declarative `InterventionPlan` (`intervention_sampler.py`, Chaos-Mesh-style) executed by `intervention_executor.py`. Long-tail patterns (`config.long_tail_ratio`, default 0.2): `multi_fault` (concurrent faults, multi-root), `intermittent` (raise/clear oscillation cycles, `duplicate`/`clear` events), `masked` (same-target fault shadowed by a stronger later one), `recovery` (clear events appended). Event timing uses minute offsets within the step (`occur_offset_min`). Multi-root truth lives in `root_causes` (dossier) and `secondary_truths` (benchmark).

Phase 3 (physical twin + real calibration): `core/physical_twin.py` turns "fault -> alarm" into "fault -> state -> alarm" — deterministic per-link fiber lengths/spans, baseline rx-power/OSNR/quality from `core/physics.py` (`estimate_osnr_db` rule-of-thumb: 58 + P_ch − NF − 10·log10(N); the old `calculate_osnr` model was removed as mathematically broken). For the eight state-gated physical scenarios (S01–S07, S10) the engine computes the twin state under cumulative impairments (`SimulationRequest.intensity` / `prior_impairments`) and hands the propagator a physical context (`PhysicalTwin.extract_context`); alarms are then gated by measured thresholds (e.g. mild S02 attenuation raises nothing, severe attenuation escalates to OTS_LOS). Suppression runs after propagation and matches by same node or same failed edge. Each step dossier carries a `physical_state` snapshot (from the engine result, cumulative across the plan); benchmark gains `min_osnr_db`/`min_rx_power_dbm`/`impaired_link_count`/`los_link_count`. `generator/calibration.py` (CausalTime-style) fits alarm-name frequency, severity distribution, inter-arrival jitter, clear delay and co-occurrence from a historical alarm CSV (`config.real_alarm_csv_path`); fitted values drive event-time jitter, recovery clear delay and weighted scenario sampling. Without real data it falls back to the default profile and records the known bias in the dataset card.

Stage C (time + alarm processing): impairments can carry a time trajectory (`step` / `ramp` / `random_walk`; see `PhysicalTwin.compute_state_series`), and `core/alarm_processing.py` converts the sampled margin series into raise/clear events with hysteresis + soak times. For physical scenarios, `intervention_executor` derives intermittent/recovery lifecycles from this pipeline (alarms re-derived at the first raise time); non-physical scenarios keep the scripted duplicate/clear fallback.

Stage D (measurement model): telemetry != truth. `PhysicalTwin._measure_value` applies Gaussian readout noise + quantization (0.1 dB step, seeded per twin); all decision points — `extract_context` threshold checks, per-channel classification, the stage-C margin series, and alarm `evidence` — run on measured values. Series polls drop out with `config.measurement_missing_prob`. Dossier `physical_state` snapshots keep ground truth (training annotation); measured values appear only in the decision path.

### UI Modules (`ui/`)

- `rack_visualizer.py` - rack/slot configuration UI for manual NE setup
- `cable_config_dialog.py` - cable & span configuration dialogs
- `lambda_assignment.py` - wavelength assignment UI
- `topology_io.py` - manual topology import/export

## Key Design Patterns

### Fault Scenario Architecture
Each of the 20 scenarios (S01-S20) is defined as a `FaultScenario` with:
- `primary_alarms`: Root cause alarms at failure point
- `derivative_alarms`: Propagated alarms
- `logic_rule`: Description of propagation behavior
- Scenario categories:
  - **S01-S10**: Physical layer failures (fiber cut, attenuation, laser issues)
  - **S11-S20**: Electrical/protocol failures (bus errors, software, DCN, APS, PTP, database)

### Alarm Propagation Rules
- **Direction-aware strands (stage B)**: link state is per-direction (`directions.forward/backward`); a fiber cut/attenuation kills only the strand matching the target-edge direction, so only the receiving end sees LOS
- **Downstream (AIS)**: Alarm Indication Signal propagates toward destination
- **Upstream (BDI)**: `OCH_BDI` back-propagates to the source on the intact reverse strand; services flowing opposite to the cut direction are unaffected
- **Suppression**: Higher-priority alarms suppress lower-priority ones (e.g., OTS_LOS suppresses OMS_LOS_P)

### Service Path Management
- Services use `ServicePath` with ordered `path_sequence`
- Edge containment checks handle bidirectional (undirected) graph edges
- `get_upstream_slice()` / `get_downstream_slice()` for fault impact analysis

## Important Constraints

### Network Topology
- Node count: 5-20 nodes (configurable)
- MESH connectivity: 0.1-0.8 factor
- Geographic positions use continental US bounding box (25°-49°N, 125°-66°W)
- Distance calculated via Haversine formula (Earth radius: 6371km)

### Service Creation
- Long-path services target 70-80% of network nodes
- Uses NetworkX `shortest_path()` for baseline paths
- Custom path generation extends paths by visiting unvisited neighbors

### Chinese Language Support
- UI includes Chinese alarm names and descriptions
- CSV export uses UTF-8 encoding to handle Chinese characters
- Alarm definitions include bilingual information

## Common Operations

### Adding a New Fault Scenario
`core/scenario_registry.py` is the single source of truth: scenario definitions (`FaultScenario` with `category` / `impairment`), `SCENARIO_IMPAIRMENTS`, alarm-code mapping, and all derived exports live there; `enhanced_propagator.py` dispatches by `category` and re-exports the registry for backward compatibility.
1. Add the `FaultScenario` in `scenario_registry.py` (primary/derivative alarms, category, impairment kind)
2. If it introduces a new impairment kind, extend `PhysicalTwin.compute_state` dispatch
3. Add golden test case in `tests/`

### Modifying Alarm Definitions
- Edit the `EnhancedAlarmType` enum in `core/scenario_registry.py` (single source; re-exported via `enhanced_propagator.py` for compatibility)
- Update `ALARM_CODES` in `scenario_registry.py` for new alarm codes
- Severity classification lives in `EnhancedAlarmPropagator._get_alarm_severity()`

### Extending Topology Types
- Add new method to `NetworkGraph` class
- Follow existing pattern: `create_*_topology()`
- Update `otn_advanced_sim.py` UI to include new topology

## File Organization Notes

- Main app is monolithic (`otn_advanced_sim.py`) with embedded alarm definitions
- Core modules use relative imports: `from .service_manager import ServiceManager`
