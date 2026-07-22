# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

This is an OTN (Optical Transport Network) Advanced Fault Simulation System - a sophisticated network fault analysis tool that implements 20 predefined fault scenarios based on Graph Theory and OTN Layer Hierarchy. The system provides realistic alarm generation and propagation analysis with bidirectional (downstream AIS, upstream BDI) propagation modeling.

## Development Commands

### Running the Application
```bash
# Primary entry point - Streamlit web interface
streamlit run otn_advanced_sim.py

# Alternative: Run from core simulation engine directly
python -m core.simulation_engine
```

### Installing Dependencies
```bash
pip install -r requirements.txt
```

### Testing
```bash
# Run a specific scenario via CLI
python -m core.simulation_engine

# Run all 20 fault scenarios
python core/simulation_engine.py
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
   - `SimulationRequest` / `SimulationResult` dataclasses (result records `target_node` / `target_edge` as ground truth)
   - Batch execution of all scenarios
   - Export to JSON/CSV formats

5. **[physics.py](core/physics.py)** - `OpticalPhysics` class
   - OSNR (Optical Signal-to-Noise Ratio) calculations
   - Link budget analysis with fiber attenuation, amplifier gain
   - Chromatic dispersion (CD) and PMD calculations
   - Fiber type characteristics: G.652 (standard SMF), G.655 (NZ-DSF), G.657 (bending-insensitive)
   - Power level checks and link quality scoring (0-100 scale)
   - Dataclasses: `OpticalSignal`, `FiberParameters`, `AmplifierParameters`

6. **[physical_twin.py](core/physical_twin.py)** - `PhysicalTwin` class (Phase 3)
   - Per-link deterministic fiber lengths / span & amplifier layout (seeded)
   - Baseline rx power / OSNR / link quality from `physics.py` (OSNR via 58 + P_ch − NF − 10·log10(N))
   - Scenario impairments (S01/S02/S03/S05/S06/S07) degrade or cut links: fault -> state -> alarm

7. **[causal_graph.py](core/causal_graph.py)** - Causal DAG skeleton (Phase 2)
   - Device / link / service nodes with propagation edges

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

`data_collector.py` passes truth fields (`chain_id`, `parent_alarm_id`, `is_suppressed`, `propagation_level`, `service_id`, `event_kind`) through `AlarmRecord`; the 5-column CSV export stays unchanged (non-clear events only). Reproducibility: per-episode and per-step derived seeds (`config.seed + episode_idx`, then `episode_seed * 1000 + step_idx`); stable hashing (`_stable_hash`) replaces built-in `hash()` in core.

Phase 2 (causal intervention layer): each step is driven by a declarative `InterventionPlan` (`intervention_sampler.py`, Chaos-Mesh-style) executed by `intervention_executor.py`. Long-tail patterns (`config.long_tail_ratio`, default 0.2): `multi_fault` (concurrent faults, multi-root), `intermittent` (raise/clear oscillation cycles, `duplicate`/`clear` events), `masked` (same-target fault shadowed by a stronger later one), `recovery` (clear events appended). Event timing uses minute offsets within the step (`occur_offset_min`). `core/causal_graph.py` provides the device/link/service DAG skeleton. Multi-root truth lives in `root_causes` (dossier) and `secondary_truths` (benchmark).

Phase 3 (physical twin + real calibration): `core/physical_twin.py` turns "fault -> alarm" into "fault -> state -> alarm" — deterministic per-link fiber lengths/spans, baseline rx-power/OSNR/quality from `core/physics.py` (OSNR via the 58 + P_ch − NF − 10·log10(N) rule-of-thumb), and scenario impairments (S01/S02/S03/S05/S06/S07) that degrade or cut links. Each step dossier carries a `physical_state` snapshot; benchmark gains `min_osnr_db`/`min_rx_power_dbm`/`impaired_link_count`/`los_link_count`. `generator/calibration.py` (CausalTime-style) fits alarm-name frequency, severity distribution, inter-arrival jitter, clear delay and co-occurrence from a historical alarm CSV (`config.real_alarm_csv_path`); fitted values drive event-time jitter, recovery clear delay and weighted scenario sampling. Without real data it falls back to the default profile and records the known bias in the dataset card.

### UI Modules (`ui/`)

1. **[graph_viz.py](ui/graph_viz.py)** - `NetworkVisualizer` class
   - PyVis-based interactive network visualization with directed graphs
   - Color-coded alarm states (normal=grey, LOS=red, AIS=orange, BDI=yellow, OSNR_warning=purple)
   - Service path highlighting with directional arrows
   - Node shapes: OXC=diamond, ROADM=dot, OADM=square, HUB=star
   - HTML generation for Streamlit embedding with UTF-8 encoding
   - Methods: `create_network_visualization()`, `display_in_streamlit()`, `create_service_path_visualization()`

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
- **Downstream (AIS)**: Alarm Indication Signal propagates toward destination
- **Upstream (BDI)**: Backward Defect Indication returns to source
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
1. Add scenario to `_init_scenarios()` in `enhanced_propagator.py`
2. Define `primary_alarms` and `derivative_alarms` using `EnhancedAlarmType` enum
3. Add scenario handler in `simulate_scenario()` if needed
4. Update scenario categorization logic

### Modifying Alarm Definitions
- Edit `EnhancedAlarmType` enum in `enhanced_propagator.py`
- Update `get_alarm_code()` mapping for new alarm codes
- Add severity classification in `_get_alarm_severity()`

### Extending Topology Types
- Add new method to `NetworkGraph` class
- Follow existing pattern: `create_*_topology()`
- Update `otn_advanced_sim.py` UI to include new topology

## File Organization Notes

- Main app is monolithic (`otn_advanced_sim.py`) with embedded alarm definitions
- Core modules use relative imports: `from .service_manager import ServiceManager`
- `sys.path.append` used in some modules for module resolution
- PyVis visualizations generate HTML files in temp directory for Streamlit display
