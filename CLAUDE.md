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

4. **[simulation_engine.py](core/simulation_engine.py)** - `OTNSimulationEngine` class
   - Main orchestration layer coordinating all components
   - `SimulationRequest` / `SimulationResult` dataclasses
   - Batch execution of all scenarios
   - Export to JSON/CSV formats

5. **[physics.py](core/physics.py)** - `OpticalPhysics` class
   - OSNR (Optical Signal-to-Noise Ratio) calculations
   - Link budget analysis with fiber attenuation, amplifier gain
   - Chromatic dispersion (CD) and PMD calculations
   - Fiber type characteristics: G.652 (standard SMF), G.655 (NZ-DSF), G.657 (bending-insensitive)
   - Power level checks and link quality scoring (0-100 scale)
   - Dataclasses: `OpticalSignal`, `FiberParameters`, `AmplifierParameters`

6. **[frontend_integration.py](core/frontend_integration.py)** - `OTNSimulationFrontend` class
   - Renders scenario selector (physical/electrical/protocol categories)
   - Network configuration UI with topology type, node count, connectivity factor
   - Simulation execution with progress feedback
   - Alarm visualization with Plotly charts (severity pie, node bar, propagation levels)
   - Data export to CSV/JSON with Chinese encoding support
   - Batch scenario execution for all 20 scenarios
   - Session state management for results persistence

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
