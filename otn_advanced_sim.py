#!/usr/bin/env python3
"""
OTN Advanced Fault Simulation System with Propagation Algorithm
Implements sophisticated fault propagation based on Graph Theory and OTN Layer Hierarchy
"""

import streamlit as st
import pandas as pd
import networkx as nx
import plotly.graph_objects as go
from typing import Dict, List
import json
from datetime import datetime
import random

# Manual config mode imports
from ui.rack_visualizer import get_default_rack
from ui.cable_config_dialog import render_cable_config, render_span_visualization
from ui.lambda_assignment import render_lambda_assignment
from ui.topology_io import export_manual_topology, save_topology_to_file
from core.simulation_engine import OTNSimulationEngine as RealOTNSimulationEngine, SimulationRequest
from core.topology_builders import ManualTopologyBuilder, AutoTopologyBuilder
from core.physical_twin import PhysicalTwin
from generator.intervention_executor import execute_intervention_plan
from generator.truth_builder import build_step_dossier, alarm_events_to_entries
from generator.alarm_exporter import build_csv_rows, CSV_FIELDNAMES
from config.config import GeneratorConfig

# Configure Streamlit page
st.set_page_config(
    page_title="OTN Advanced Fault Simulator",
    page_icon="🔬",
    layout="wide",
    initial_sidebar_state="expanded"
)


# ---------------------------------------------------------------------------
# Auto Mode (core engine + intervention-plan injection)
# ---------------------------------------------------------------------------

TOPOLOGY_OPTIONS = {
    "网状网络 (MESH)": "MESH",
    "环形网络 (RING)": "RING",
    "星型网络 (STAR)": "STAR",
    "链式网络 (LINEAR)": "LINEAR",
}

MODE_OPTIONS = {
    "normal · 单故障": "normal",
    "multi_fault · 多故障并发": "multi_fault",
    "intermittent · 间歇振荡": "intermittent",
    "masked · 故障遮蔽": "masked",
    "recovery · 故障恢复": "recovery",
}

SEVERITY_ZH = GeneratorConfig.SEVERITY_MAP


def _init_auto_state():
    """Initialize session state for auto mode."""
    if "auto_state" not in st.session_state:
        st.session_state.auto_state = {
            "engine": None,
            "twin": None,
            "topology_ready": False,
            "topology_desc": "",
            "services_created": 0,
            "events": [],
            "roots": [],
            "pattern": None,
            "physical_state": None,
            "dossier": None,
        }


_DIRECTION_ZH = {"forward": "正向", "backward": "反向"}


def _format_evidence(evidence) -> str:
    """Compact rendering of derivation evidence (stage D measured values).

    Example: "rx_power=-27.3dBm | LOS≤-28 低≤-23 高≥-8"
    """
    if not evidence:
        return ""
    quantity = evidence.get("quantity", "")
    measured = evidence.get("measured")
    unit = "dBm" if quantity == "rx_power_dbm" else "dB"
    q_label = "rx_power" if quantity == "rx_power_dbm" else "osnr"
    parts = [f"{q_label}={measured}{unit}"]
    threshold_labels = (("los_threshold", "LOS≤"), ("low_threshold", "低≤"),
                        ("high_threshold", "高≥"), ("hard_threshold", "硬≤"),
                        ("warn_threshold", "警≤"))
    thresholds = [f"{label}{evidence[k]}" for k, label in threshold_labels
                  if evidence.get(k) is not None]
    if thresholds:
        parts.append(" ".join(thresholds))
    return " | ".join(parts)


def _event_rows(events) -> List[Dict]:
    """Flatten EnhancedAlarmEvent list into table rows."""
    rows = []
    for e in events:
        rows.append({
            "事件ID": e.event_id,
            "类型": {"raise": "产生", "clear": "恢复", "duplicate": "重复"}.get(e.event_kind, e.event_kind),
            "节点": e.node_id,
            "告警名称": e.alarm_type.value,
            "级别": SEVERITY_ZH.get(e.severity.value, e.severity.value),
            "传播层级": e.propagation_level,
            "方向": _DIRECTION_ZH.get(e.fiber_direction, ""),
            "主告警": "是" if e.is_primary else "",
            "被抑制": "是" if e.suppressed_by else "",
            "传播链": e.chain_id or "",
            "父告警": e.parent_alarm_id or "",
            "业务": e.service_id or "",
            "时间偏移(分)": e.occur_offset_min,
            "判决依据": _format_evidence(e.evidence),
        })
    return rows


def _build_ui_plan(scenario_id, target_node, target_edge, intensity,
                   mode, mode_params, nodes, edges, seed):
    """Build an InterventionPlan from sidebar parameters.

    Extra interventions (multi_fault secondaries, masked partner) are sampled
    deterministically from the same seed so a run is reproducible.
    """
    from generator.intervention_sampler import Intervention, InterventionPlan
    from generator.scenario_sampler import ScenarioSampler

    sampler = ScenarioSampler(seed=seed)  # draws from its own seeded rng

    primary = Intervention(scenario_id=scenario_id, target_node=target_node,
                           target_edge=target_edge, intensity=intensity, role="primary")

    if mode == "multi_fault":
        interventions = [primary]
        for _ in range(mode_params["fault_count"] - 1):
            sid = sampler.sample_scenario()
            tn, te = sampler.sample_failure_location(nodes, edges)
            interventions.append(Intervention(scenario_id=sid, target_node=tn,
                                              target_edge=te, intensity=intensity,
                                              role="secondary"))
        return InterventionPlan(mode=mode, interventions=interventions)

    if mode == "masked":
        sid2 = sampler.sample_scenario()
        return InterventionPlan(mode=mode, interventions=[
            Intervention(scenario_id=scenario_id, target_node=target_node,
                         target_edge=target_edge, intensity=0.5, role="masked"),
            Intervention(scenario_id=sid2, target_node=target_node,
                         target_edge=target_edge, intensity=intensity, role="masking"),
        ])

    if mode == "intermittent":
        return InterventionPlan(mode=mode, interventions=[primary],
                                cycles=mode_params["cycles"])

    if mode == "recovery":
        return InterventionPlan(mode=mode, interventions=[primary], clear_at_end=True)

    return InterventionPlan(mode="normal", interventions=[primary])


def _render_topology_tab(state):
    """Topology graph colored by alarm/physical status, plus service table."""
    engine = state["engine"]
    G = engine.current_network

    # Node status from events: primary-alarm nodes red, other alarmed nodes orange
    alarmed = {}
    for e in state["events"]:
        if e.event_kind == "clear":
            continue
        if e.is_primary:
            alarmed[e.node_id] = "root"
        else:
            alarmed.setdefault(e.node_id, "alarmed")

    # Edge status from physical twin state
    edge_status = {}
    if state["physical_state"]:
        for link in state["physical_state"]["links"]:
            edge_status[(link["link_id"].split("-")[0], link["link_id"].split("-")[1])] = link["status"]

    pos = nx.spring_layout(G, seed=42)
    fig = go.Figure()

    for u, v in G.edges():
        status = edge_status.get((str(u), str(v))) or edge_status.get((str(v), str(u)), "UP")
        color = {"LOS": "red", "DEGRADED": "orange"}.get(status, "gray")
        width = 4 if status != "UP" else 2
        x0, y0 = pos[u]
        x1, y1 = pos[v]
        fig.add_trace(go.Scatter(x=[x0, x1, None], y=[y0, y1, None], mode="lines",
                                 line=dict(color=color, width=width),
                                 hoverinfo="none", showlegend=False))

    for node_id in G.nodes():
        x, y = pos[node_id]
        role = alarmed.get(str(node_id))
        color = {"root": "red", "alarmed": "orange"}.get(role, "lightgreen")
        node_type = G.nodes[node_id].get("node_type", "")
        fig.add_trace(go.Scatter(
            x=[x], y=[y], mode="markers+text",
            marker=dict(size=40, color=color, line=dict(width=2, color="black")),
            text=f"{node_id}<br>{node_type}", textposition="middle center",
            hovertext=f"{node_id} ({node_type})", hoverinfo="text", showlegend=False
        ))

    fig.update_layout(
        title=f"{state['topology_desc']}（{G.number_of_nodes()} 节点 / {G.number_of_edges()} 链路）",
        showlegend=False, hovermode="closest",
        margin=dict(b=0, l=0, r=0, t=40),
        xaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
        yaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
        height=450
    )
    st.plotly_chart(fig, use_container_width=True)

    if state["events"]:
        c1, c2, c3 = st.columns(3)
        c1.markdown("🔴 **根因节点** — 主告警")
        c2.markdown("🟠 **受影响节点/链路** — 衍生告警或劣化")
        c3.markdown("🟢 **正常**")

    # Services
    services = engine.service_manager.get_all_services()
    if services:
        st.markdown("**业务路径**")
        svc_rows = [{
            "业务ID": s.service_id,
            "路径长度": f"{len(s.path_sequence)} 节点",
            "路径": " → ".join(s.path_sequence),
            "状态": s.status,
        } for s in services]
        st.dataframe(pd.DataFrame(svc_rows), use_container_width=True)


def _render_alarm_tab(state):
    """Alarm event table with severity coloring."""
    events = state["events"]
    if not events:
        st.info("尚未执行故障注入。请在左侧选择故障对象、场景与模式后执行仿真。")
        return

    raise_n = sum(1 for e in events if e.event_kind == "raise")
    dup_n = sum(1 for e in events if e.event_kind == "duplicate")
    clear_n = sum(1 for e in events if e.event_kind == "clear")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("产生告警", raise_n)
    c2.metric("重复告警", dup_n)
    c3.metric("恢复事件", clear_n)
    c4.metric("根因数", len(state["roots"]))

    if state["pattern"] and state["pattern"].get("mode") != "normal":
        st.caption(f"干预模式: {state['pattern']['mode']}"
                   + (f"（{state['pattern']['cycles']} 个周期）"
                      if state["pattern"]["mode"] == "intermittent" else ""))

    df = pd.DataFrame(_event_rows(events))

    def _color(val):
        return {"紧急": "background-color: #ff4444; color: white",
                "重要": "background-color: #ff8800; color: white",
                "次要": "background-color: #ffbb33; color: black",
                "提示": "background-color: #00C851; color: white"}.get(val, "")

    styler = df.style
    color_fn = getattr(styler, "map", None) or getattr(styler, "applymap")
    st.dataframe(color_fn(_color, subset=["级别"]), use_container_width=True)


def _render_chain_tab(state):
    """Propagation chains grouped by chain_id, indented by level."""
    events = [e for e in state["events"] if e.event_kind != "clear"]
    if not events:
        st.info("暂无传播链数据。")
        return

    chains: Dict[str, list] = {}
    for e in events:
        chains.setdefault(e.chain_id or f"独立-{e.event_id}", []).append(e)

    st.caption(f"共 {len(chains)} 条传播链")
    for chain_id, members in sorted(chains.items()):
        members = sorted(members, key=lambda e: (e.propagation_level, e.event_id))
        root = members[0]
        with st.expander(f"{root.node_id} · {root.alarm_type.value}（{len(members)} 条告警）"):
            for e in members:
                indent = "　" * e.propagation_level
                kind_mark = {"duplicate": " ⟳重复"}.get(e.event_kind, "")
                primary_mark = " 🔴根因" if e.is_primary else ""
                suppressed = f"（被 {e.suppressed_by.value} 抑制）" if e.suppressed_by else ""
                st.markdown(
                    f"{indent}└ `{e.event_id}` **{e.alarm_type.value}** @ {e.node_id} "
                    f"[{SEVERITY_ZH.get(e.severity.value, e.severity.value)}]"
                    f"{primary_mark}{kind_mark}{suppressed}"
                )


def _render_physical_tab(state):
    """Physical twin state: summary, impairments, per-link table."""
    ps = state["physical_state"]
    if not ps:
        st.info("暂无物理状态。执行故障注入后此处显示链路功率 / OSNR 快照。")
        return

    summary = ps["summary"]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("最低 OSNR", f"{summary['min_osnr_db']} dB")
    c2.metric("最低接收功率", f"{summary['min_rx_power_dbm']} dBm")
    c3.metric("劣化/中断链路", summary["impaired_link_count"])
    c4.metric("LOS 链路", summary["los_link_count"])

    if ps["impairments"]:
        st.markdown("**故障→状态 损伤映射**")
        imp_rows = [{
            "场景": i["scenario_id"],
            "物理效应": i["physical_effect"],
            "变化量(dB)": i["delta_db"],
            "强度": i.get("intensity", 1.0),
        } for i in ps["impairments"]]
        st.dataframe(pd.DataFrame(imp_rows), use_container_width=True)
    else:
        st.caption("当前场景为非物理层故障，链路状态保持基线。")

    st.markdown("**逐链路状态（按方向）**")
    # Stage B: each link carries per-direction sub-states; impairments land on
    # one strand, so the two directions can differ (e.g. a single-fiber cut)
    link_rows = []
    for l in ps["links"]:
        dirs = l.get("directions")
        if dirs:
            src, dst = l["link_id"].split("-")
            for dname, endpoints in (("forward", f"{src} → {dst}"),
                                     ("backward", f"{dst} → {src}")):
                d = dirs[dname]
                link_rows.append({
                    "链路": l["link_id"],
                    "方向": endpoints,
                    "长度(km)": l["length_km"],
                    "跨段": l["spans"],
                    "放大器": l["amplifiers"],
                    "接收功率(dBm)": d["rx_power_dbm"],
                    "OSNR(dB)": d["osnr_db"],
                    "质量": d["quality_level"],
                    "状态": d["status"],
                })
        else:  # legacy snapshot without direction data
            link_rows.append({
                "链路": l["link_id"],
                "方向": "—",
                "长度(km)": l["length_km"],
                "跨段": l["spans"],
                "放大器": l["amplifiers"],
                "接收功率(dBm)": l["rx_power_dbm"],
                "OSNR(dB)": l["osnr_db"],
                "质量": l["quality_level"],
                "状态": l["status"],
            })
    st.dataframe(pd.DataFrame(link_rows), use_container_width=True)


def _render_export_tab(state, seed):
    """Download dossier JSON and legacy 5-column CSV."""
    if not state["dossier"]:
        st.info("执行故障注入后可导出本步的真值案卷与告警 CSV。")
        return

    col1, col2 = st.columns(2)
    with col1:
        st.markdown("**真值案卷（dossier JSON）**")
        st.caption("含根因/传播链/物理状态/评测标签，与批量生成器格式一致")
        st.download_button(
            "下载 dossier.json",
            data=json.dumps(state["dossier"], ensure_ascii=False, indent=2),
            file_name=f"dossier_ui_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json",
            mime="application/json",
        )
    with col2:
        st.markdown("**告警 CSV（5 列兼容视图）**")
        st.caption("与数据集 CSV 相同的列格式（仅非恢复事件）")
        # CSV rows are derived from the dossier alarm entries (single
        # serialization authority); clear events are filtered inside
        rows = build_csv_rows(state["dossier"]["alarms"], GeneratorConfig())
        csv_df = pd.DataFrame(rows, columns=CSV_FIELDNAMES)
        st.download_button(
            "下载告警 CSV",
            data=csv_df.to_csv(index=False, encoding="utf-8-sig"),
            file_name=f"alarms_ui_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
            mime="text/csv",
        )


def run_auto_mode():
    """Auto mode: core engine, intervention-plan injection, seeded & reproducible."""
    _init_auto_state()
    state = st.session_state.auto_state

    st.title("🔬 OTN 故障仿真系统")
    st.caption("干预计划注入 · 传播链真值 · 物理状态快照（与数据集生成器同一引擎）")

    # ================= Sidebar =================
    st.sidebar.header("仿真控制台")

    seed = st.sidebar.number_input("随机种子（同种子可复现）", 0, 999999, 42, key="auto_seed")

    # Progress
    p1 = "✅" if state["topology_ready"] else "⬜"
    p2 = "✅" if state["services_created"] else "⬜"
    p3 = "✅" if state["events"] else "⬜"
    st.sidebar.markdown(f"{p1} ① 网络拓扑　{p2} ② 业务配置　{p3} ③ 故障注入")
    st.sidebar.divider()

    # ---- Step 1: topology ----
    st.sidebar.subheader("① 网络拓扑")
    topo_label = st.sidebar.selectbox("拓扑类型", list(TOPOLOGY_OPTIONS), key="auto_topo")
    topo_type = TOPOLOGY_OPTIONS[topo_label]
    node_count = st.sidebar.slider("节点数量", 5, 20, 10, key="auto_nodes")
    connectivity = 0.4
    if topo_type == "MESH":
        connectivity = st.sidebar.slider("连接度因子", 0.2, 0.8, 0.4, 0.1, key="auto_conn")

    if state["topology_ready"]:
        st.sidebar.warning("重新生成将清空业务与告警")
        confirm = st.sidebar.checkbox("确认重新生成", key="auto_confirm_rebuild")
    else:
        confirm = True

    if st.sidebar.button("生成拓扑", type="primary", disabled=not confirm,
                         use_container_width=True):
        rng_topo = random.Random(seed)  # explicit instance, no global reseed
        ng, sm, graph = AutoTopologyBuilder.build(
            topo_type, node_count, connectivity, service_count=0, rng=rng_topo
        )
        engine = RealOTNSimulationEngine()
        engine.load_topology(ng, sm, graph)

        state["engine"] = engine
        state["twin"] = PhysicalTwin(graph, seed=seed)
        engine.set_physical_twin(state["twin"])
        state["topology_ready"] = True
        state["topology_desc"] = topo_label
        state["services_created"] = 0
        state["events"] = []
        state["roots"] = []
        state["pattern"] = None
        state["physical_state"] = None
        state["dossier"] = None
        st.sidebar.success(f"已生成 {topo_label}，{node_count} 个节点")
        st.rerun()

    # ---- Step 2: services ----
    if state["topology_ready"]:
        st.sidebar.subheader("② 业务配置")
        service_count = st.sidebar.slider("业务数量", 1, 10, 5, key="auto_svc_count")
        path_label = st.sidebar.radio("路径类型", ["长路径", "短路径"],
                                      horizontal=True, key="auto_path")
        if st.sidebar.button("创建业务", use_container_width=True):
            state["engine"].set_rng(random.Random(seed + 1))  # service-path draws
            created = state["engine"].create_services(
                service_count, path_type="long" if path_label == "长路径" else "short"
            )
            state["services_created"] = created
            state["events"] = []
            state["roots"] = []
            state["pattern"] = None
            state["physical_state"] = None
            state["dossier"] = None
            st.sidebar.success(f"已创建 {created} 条{path_label}业务")
            st.rerun()

    # ---- Step 3: fault injection ----
    if state["services_created"]:
        st.sidebar.subheader("③ 故障注入")
        engine = state["engine"]
        nodes = [str(n) for n in engine.current_network.nodes()]
        edges = [[str(u), str(v)] for u, v in engine.current_network.edges()]

        target_options = ([(f"节点: {n}", "node", n) for n in nodes]
                          + [(f"链路: {u}-{v}", "edge", (u, v)) for u, v in edges])
        target_idx = st.sidebar.selectbox(
            "故障对象", range(len(target_options)),
            format_func=lambda i: target_options[i][0], key="auto_target"
        )
        _, target_kind, target_value = target_options[target_idx]

        scenario_list = engine.list_all_scenarios()
        scenario_idx = st.sidebar.selectbox(
            "故障场景", range(len(scenario_list)),
            format_func=lambda i: f"{scenario_list[i]['id']} - {scenario_list[i]['name']}",
            key="auto_scenario"
        )
        scenario_id = scenario_list[scenario_idx]["id"]

        intensity = st.sidebar.slider("故障强度", 0.5, 2.0, 1.0, 0.1, key="auto_intensity")

        mode_label = st.sidebar.selectbox("干预模式", list(MODE_OPTIONS), key="auto_mode")
        mode = MODE_OPTIONS[mode_label]
        mode_params = {}
        if mode == "multi_fault":
            mode_params["fault_count"] = st.sidebar.slider("并发故障数", 2, 3, 2,
                                                           key="auto_mf_count")
        elif mode == "intermittent":
            mode_params["cycles"] = st.sidebar.slider("振荡周期数", 2, 3, 2,
                                                      key="auto_it_cycles")
        elif mode == "masked":
            st.sidebar.caption("同一对象叠加第二个更强故障（延迟 20 分钟，自动采样）")
        elif mode == "recovery":
            st.sidebar.caption("产生告警 30 分钟后自动补发恢复事件")

        if st.sidebar.button("执行仿真", type="primary", use_container_width=True):
            engine.propagator.reset_simulation()
            target_node = target_value if target_kind == "node" else None
            target_edge = list(target_value) if target_kind == "edge" else None
            plan = _build_ui_plan(scenario_id, target_node, target_edge, intensity,
                                  mode, mode_params, nodes, edges, seed)
            rng_run = random.Random(seed + 3)  # deterministic executor jitter + fallbacks
            engine.set_rng(rng_run)
            events, roots, pattern, physical_state = execute_intervention_plan(
                engine, plan, rng=rng_run
            )
            if events and roots:
                state["events"] = events
                state["roots"] = roots
                state["pattern"] = pattern
                state["physical_state"] = physical_state
                state["dossier"] = build_step_dossier(
                    events, roots, pattern=pattern,
                    episode_idx=1, step_idx=1, step_seed=int(seed),
                    topology_id=f"UI_Auto_{topo_type}{node_count}",
                    step_time=datetime.now().strftime("%Y/%m/%d %H:%M"),
                    total_services=state["services_created"],
                    physical_state=physical_state,
                    scenario_catalog=engine.propagator.active_scenarios,
                    config=GeneratorConfig(),
                )
                # Warn when the resolved injection point differs from what the
                # user picked (category mismatch is silently adjusted backend-side)
                expected = (target_node if target_node
                            else f"{target_edge[0]}-{target_edge[1]}")
                actual = roots[0].get("fault_object", "")
                if actual and actual != expected:
                    st.sidebar.warning(
                        f"故障对象与场景类别不匹配，已自动调整注入点："
                        f"{expected} → 实际生效 {actual}")
                st.sidebar.success(f"仿真完成：{len(events)} 条事件，模式 {pattern['mode']}")
            else:
                st.sidebar.error("仿真未产生告警，请更换故障对象或场景")
            st.rerun()

        if state["events"] and st.sidebar.button("清除结果", use_container_width=True):
            engine.propagator.reset_simulation()
            state["events"] = []
            state["roots"] = []
            state["pattern"] = None
            state["physical_state"] = None
            state["dossier"] = None
            st.rerun()

    # ================= Main area =================
    if not state["topology_ready"]:
        st.info("请在左侧控制台生成网络拓扑，开始仿真。")
        _render_scenario_catalog()
        return

    tab_topo, tab_alarm, tab_chain, tab_phys, tab_export = st.tabs(
        ["🕸️ 拓扑与业务", "🚨 告警事件", "🔗 传播链", "⚡ 物理状态", "💾 导出"]
    )
    with tab_topo:
        _render_topology_tab(state)
    with tab_alarm:
        _render_alarm_tab(state)
    with tab_chain:
        _render_chain_tab(state)
    with tab_phys:
        _render_physical_tab(state)
    with tab_export:
        _render_export_tab(state, seed)


def _render_scenario_catalog():
    """Scenario reference table shown before a topology exists."""
    with st.expander("📖 故障场景目录（S01–S20）"):
        engine = RealOTNSimulationEngine()
        rows = [{
            "场景ID": s["id"],
            "场景名称": s["name"],
            "根因": s["root_cause"],
            "主告警": ", ".join(s["primary_alarms"]),
            "衍生告警": ", ".join(s["derivative_alarms"]),
        } for s in engine.list_all_scenarios()]
        st.dataframe(pd.DataFrame(rows), use_container_width=True)

# ---------------------------------------------------------------------------
# Manual Configuration Mode (New)
# ---------------------------------------------------------------------------

def _init_manual_state():
    """Initialize session state for manual configuration mode."""
    if "manual_state" not in st.session_state:
        st.session_state.manual_state = {
            "nodes": {},
            "spans": [],
            "services": [],
            "wavelength_usage": {},
            "odu4_usage": {},
            "real_engine": None,
            "network_graph": None,
            "topology_ready": False,
            "alarms": [],
            "alarm_records": [],
        }


def run_manual_config_wizard():
    """Render the 4-phase manual configuration wizard."""
    _init_manual_state()
    state = st.session_state.manual_state

    st.title("🔧 人工网管配置模式")
    st.caption("分阶段完成站点、机框、光缆、波道的配置，并运行故障仿真")

    tabs = st.tabs(["阶段1: 站点创建", "阶段2: 机框配置", "阶段3: 光缆连接", "阶段4: 波长配置与仿真"])

    # ================= Phase 1: NE Creation =================
    with tabs[0]:
        st.subheader("阶段1：网元创建与类型指定")
        c1, c2 = st.columns([1, 2])
        with c1:
            with st.container(border=True):
                node_type = st.selectbox("网元类型", ["OADM", "OXC", "ROADM", "HUB"], key="mc_node_type")
                node_id = st.text_input("网元 ID", value=f"NE{len(state['nodes']) + 1}", key="mc_node_id")
                col_lat, col_lon = st.columns(2)
                with col_lat:
                    lat = st.number_input("纬度", value=37.77, format="%.4f", key="mc_lat")
                with col_lon:
                    lon = st.number_input("经度", value=-122.41, format="%.4f", key="mc_lon")
                shelf_count = st.slider("子架数量", 1, 16, 1, key="mc_shelf_count")

                if st.button("添加网元", key="mc_add_node"):
                    if node_id in state["nodes"]:
                        st.warning(f"网元 {node_id} 已存在")
                    else:
                        # Initialize default rack config for all 16 slots
                        default_rack = get_default_rack()
                        state["nodes"][node_id] = {
                            "node_type": node_type,
                            "lat": lat,
                            "lon": lon,
                            "capacity": 40,
                            "shelf_count": shelf_count,
                            "rack_config": default_rack,
                        }
                        st.success(f"已添加网元 {node_id}")
                        st.rerun()

        with c2:
            if state["nodes"]:
                node_df = []
                for nid, info in state["nodes"].items():
                    node_df.append({
                        "网元ID": nid,
                        "类型": info["node_type"],
                        "纬度": info["lat"],
                        "经度": info["lon"],
                        "子架数": info.get("shelf_count", 1)
                    })
                st.dataframe(node_df, use_container_width=True)

                remove_nid = st.selectbox("删除网元", [""] + list(state["nodes"].keys()), key="mc_remove_node")
                if remove_nid and st.button("确认删除", key="mc_confirm_del_node"):
                    state["nodes"].pop(remove_nid, None)
                    # Also remove related spans
                    state["spans"] = [s for s in state["spans"]
                                      if s["node1"] != remove_nid and s["node2"] != remove_nid]
                    # And related services
                    state["services"] = [svc for svc in state["services"]
                                         if remove_nid not in svc.get("path_sequence", [])]
                    st.rerun()
            else:
                st.info("尚未创建网元，请在左侧表单添加")

    # ================= Phase 2: Rack Config =================
    with tabs[1]:
        st.subheader("阶段2：机框展开图与板卡配置")
        if not state["nodes"]:
            st.info("请先完成阶段1的网元创建")
        else:
            from ui.rack_visualizer import render_rack_config
            node_ids = sorted(state["nodes"].keys())
            selected_node = st.selectbox("选择要配置的网元", node_ids, key="mc_rack_node")

            current_rack = state["nodes"][selected_node].get("rack_config", get_default_rack())
            updated_rack = render_rack_config(
                selected_node,
                current_rack,
                key_prefix="mc_rack"
            )
            state["nodes"][selected_node]["rack_config"] = updated_rack

    # ================= Phase 3: Cable Config =================
    with tabs[2]:
        st.subheader("阶段3：双纤光缆连接")
        if len(state["nodes"]) < 2:
            st.info("请至少创建两个网元")
        else:
            updated_spans = render_cable_config(
                state["nodes"],
                state["spans"],
                key_prefix="mc_span"
            )
            state["spans"] = updated_spans
            render_span_visualization(state["nodes"], state["spans"])

    # ================= Phase 4: Lambda + Simulation =================
    with tabs[3]:
        st.subheader("阶段4：业务波道分配与故障仿真")
        if len(state["nodes"]) < 2 or not state["spans"]:
            st.info("请完成阶段1和阶段3后再进行波长配置")
        else:
            services, w_usage, o_usage = render_lambda_assignment(
                state["nodes"],
                state["spans"],
                state["services"],
                state["wavelength_usage"],
                state["odu4_usage"],
                key_prefix="mc_lambda"
            )
            state["services"] = services
            state["wavelength_usage"] = w_usage
            state["odu4_usage"] = o_usage

            st.divider()

            # Build topology button
            col_build, col_export = st.columns(2)
            with col_build:
                if st.button("完成配置并生成拓扑", type="primary", key="mc_build"):
                    ng, sm = ManualTopologyBuilder.build(state)
                    engine = RealOTNSimulationEngine()
                    engine.load_topology(ng, sm)
                    state["network_graph"] = ng
                    state["real_engine"] = engine
                    state["topology_ready"] = True
                    state["alarms"] = []
                    state["alarm_records"] = []
                    st.success("拓扑生成完成！可以选择故障场景进行仿真")
                    st.rerun()

            with col_export:
                if st.button("导出拓扑 JSON", key="mc_export"):
                    topo_json = export_manual_topology(state)
                    filepath = save_topology_to_file(topo_json)
                    st.success(f"拓扑已导出: {filepath}")

            # Simulation controls
            if state.get("topology_ready") and state["real_engine"]:
                st.markdown("#### 故障注入与仿真")
                engine = state["real_engine"]

                # Target selection
                target_options = []
                target_options.extend([(f"节点: {nid}", "node", nid) for nid in state["nodes"]])
                target_options.extend([
                    (f"光缆: {s['span_id']} ({s['node1']}—{s['node2']})", "span", s["span_id"])
                    for s in state["spans"]
                ])

                target_labels = [t[0] for t in target_options]
                selected_target_idx = st.selectbox("选择故障对象", range(len(target_labels)),
                                                   format_func=lambda i: target_labels[i],
                                                   key="mc_target")
                _, target_kind, target_value = target_options[selected_target_idx]

                # Scenario selection
                scenario_list = engine.list_all_scenarios()
                scenario_options = [(f"{s['id']}: {s['name']}", s["id"]) for s in scenario_list]
                scenario_labels = [s[0] for s in scenario_options]
                scenario_ids = [s[1] for s in scenario_options]
                sel_scenario_idx = st.selectbox("选择故障场景", range(len(scenario_labels)),
                                                format_func=lambda i: scenario_labels[i],
                                                key="mc_scenario")
                scenario_id = scenario_ids[sel_scenario_idx]

                c_run, c_clear = st.columns(2)
                with c_run:
                    if st.button("运行仿真", type="primary", key="mc_run_sim"):
                        target_node = target_value if target_kind == "node" else None
                        target_edge = None
                        if target_kind == "span":
                            span = state["network_graph"].links.get(target_value)
                            if span:
                                target_edge = (span.node1, span.node2)

                        request = SimulationRequest(
                            scenario_id=scenario_id,
                            target_node=target_node,
                            target_edge=target_edge,
                            service_count=0
                        )
                        result = engine.execute_simulation(request)
                        if result.success:
                            state["alarms"] = result.generated_alarms
                            # Derive 5-column CSV rows from dossier-style
                            # alarm entries (same projection as the exporter)
                            step_time = datetime.now().strftime("%Y/%m/%d %H:%M")
                            entries = alarm_events_to_entries(
                                result.generated_alarms, step_time
                            )
                            state["alarm_records"] = build_csv_rows(
                                entries, GeneratorConfig()
                            )
                            st.success(f"仿真完成！生成 {len(result.generated_alarms)} 条告警")
                        else:
                            st.error(f"仿真失败: {result.error_message}")
                        st.rerun()

                with c_clear:
                    if st.button("清除告警", key="mc_clear_alarms"):
                        state["alarms"] = []
                        state["alarm_records"] = []
                        if engine:
                            engine.propagator.reset_simulation()
                        st.rerun()

                # Alarm display
                if state["alarm_records"]:
                    st.markdown("#### 告警结果")
                    alarm_df = pd.DataFrame(state["alarm_records"],
                                            columns=CSV_FIELDNAMES)
                    st.dataframe(alarm_df, use_container_width=True)

                    # Export CSV
                    csv = alarm_df.to_csv(index=False, encoding="utf-8-sig")
                    st.download_button(
                        label="导出告警 CSV",
                        data=csv,
                        file_name=f"manual_alarms_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
                        mime="text/csv"
                    )

                    with st.expander("查看详细告警信息"):
                        for rec in state["alarm_records"]:
                            st.markdown(f"""
                            **{rec['告警名称']}** | **{rec['告警级别']}** | 设备: `{rec['设备']}`

                            定位信息: `{rec['定位信息']}`

                            时间: {rec['最近发生时间']}
                            """)
                            st.divider()


# ---------------------------------------------------------------------------
# Main entry point with mode switch
# ---------------------------------------------------------------------------
def main():
    config_mode = st.radio(
        "配置模式",
        ["自动生成（原有）", "人工网管配置（新增）"],
        horizontal=True,
        key="global_config_mode"
    )
    if config_mode == "自动生成（原有）":
        run_auto_mode()
    else:
        run_manual_config_wizard()


if __name__ == "__main__":
    main()