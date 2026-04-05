"""
Cable Configuration Dialog for manual fiber span creation.
Supports dual-fiber GYTA53-24B1.3 cable with TX/RX core selection.
"""

import streamlit as st
import math
import plotly.graph_objects as go
import networkx as nx
from typing import List, Dict, Optional, Any, Tuple


def _haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate distance between two geographic coordinates."""
    lat1, lon1, lat2, lon2 = map(math.radians, [lat1, lon1, lat2, lon2])
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    c = 2 * math.asin(math.sqrt(a))
    return round(c * 6371, 2)


def _next_span_id(existing_spans: List[Dict[str, Any]]) -> str:
    """Generate the next span ID (L001, L002, ...)."""
    if not existing_spans:
        return "L001"
    nums = []
    for s in existing_spans:
        sid = s.get("span_id", "L000")
        try:
            nums.append(int(sid[1:]))
        except ValueError:
            pass
    return f"L{max(nums) + 1:03d}"


def render_cable_config(nodes: Dict[str, Dict[str, Any]],
                        existing_spans: List[Dict[str, Any]],
                        key_prefix: str = "cable") -> List[Dict[str, Any]]:
    """
    Render the cable configuration UI and return the updated span list.

    Args:
        nodes: Dict of node_id -> {lat, lon, ...}
        existing_spans: Current list of configured spans.
        key_prefix: Prefix for Streamlit widget keys.

    Returns:
        Updated list of span configuration dicts.
    """
    st.markdown("#### 双纤光缆连接配置")

    spans = list(existing_spans)
    node_ids = sorted(nodes.keys())

    if len(node_ids) < 2:
        st.info("请先在阶段1创建至少两个网元")
        return spans

    # --- Add new span form ---
    with st.container(border=True):
        c1, c2 = st.columns(2)
        with c1:
            src = st.selectbox("源网元", node_ids, key=f"{key_prefix}_src")
        with c2:
            dst_options = [n for n in node_ids if n != src]
            dst = st.selectbox("宿网元", dst_options, key=f"{key_prefix}_dst")

        # Auto-calculate distance
        src_loc = nodes.get(src, {})
        dst_loc = nodes.get(dst, {})
        default_distance = 100.0
        if "lat" in src_loc and "lon" in src_loc and "lat" in dst_loc and "lon" in dst_loc:
            default_distance = _haversine(src_loc["lat"], src_loc["lon"], dst_loc["lat"], dst_loc["lon"])

        dist = st.number_input("距离 (km)", min_value=0.1, value=float(default_distance), step=1.0, key=f"{key_prefix}_dist")

        # Custom state keys for programmatic TX/RX control (avoids Streamlit widget key assignment issues)
        tx_state_key = f"{key_prefix}_tx_value"
        rx_state_key = f"{key_prefix}_rx_value"
        if tx_state_key not in st.session_state:
            st.session_state[tx_state_key] = 1
        if rx_state_key not in st.session_state:
            st.session_state[rx_state_key] = 13

        c3, c4 = st.columns(2)
        with c3:
            tx_options = list(range(1, 13))
            tx_index = tx_options.index(st.session_state[tx_state_key]) if st.session_state[tx_state_key] in tx_options else 0
            tx_core = st.selectbox("TX 纤芯 (1-12)", tx_options, index=tx_index, key=f"{key_prefix}_tx")
            st.session_state[tx_state_key] = tx_core
        with c4:
            rx_options = list(range(13, 25))
            rx_index = rx_options.index(st.session_state[rx_state_key]) if st.session_state[rx_state_key] in rx_options else 0
            rx_core = st.selectbox("RX 纤芯 (13-24)", rx_options, index=rx_index, key=f"{key_prefix}_rx")
            st.session_state[rx_state_key] = rx_core

        # Auto-pair recommend
        auto_rx = st.session_state[tx_state_key] + 12
        if st.button("自动配对 RX", key=f"{key_prefix}_auto_pair"):
            if 13 <= auto_rx <= 24:
                st.session_state[rx_state_key] = auto_rx
                st.rerun()

        preassigned = st.multiselect(
            "预分配波道 (可选)",
            options=[f"Ch{i}" for i in range(1, 41)],
            key=f"{key_prefix}_channels"
        )

        if st.button("添加连接", key=f"{key_prefix}_add"):
            # Prevent duplicate undirected spans
            duplicate = any(
                (s["node1"] == src and s["node2"] == dst) or
                (s["node1"] == dst and s["node2"] == src)
                for s in spans
            )
            if duplicate:
                st.warning("该连接已存在，请勿重复添加")
            else:
                spans.append({
                    "span_id": _next_span_id(spans),
                    "node1": src,
                    "node2": dst,
                    "distance": round(dist, 2),
                    "capacity": 2,
                    "fiber_type": "G.652.D",
                    "cable_type": "GYTA53-24B1.3",
                    "tx_core": tx_core,
                    "rx_core": rx_core,
                    "attenuation": 0.22,
                    "dispersion": 17.0,
                    "preassigned_channels": preassigned or []
                })
                st.success(f"已添加连接 {src} ↔ {dst}")
                # Clear selection to prevent accidental re-add
                st.session_state[tx_state_key] = 1
                st.session_state[rx_state_key] = 13
                # Note: do NOT st.rerun() here – caller needs the updated spans list

    # --- Existing spans table ---
    if spans:
        st.markdown("##### 已配置光缆")
        span_df_data = []
        for idx, s in enumerate(spans):
            span_df_data.append({
                "Span ID": s["span_id"],
                "源": s["node1"],
                "宿": s["node2"],
                "距离(km)": s["distance"],
                "TX芯": s["tx_core"],
                "RX芯": s["rx_core"],
                "预分配波道": ", ".join(s.get("preassigned_channels", [])) or "-"
            })

        st.dataframe(span_df_data, use_container_width=True)

        # Parameter summary
        total_distance = sum(s["distance"] for s in spans)
        st.caption(f"总光缆长度: {total_distance:.2f} km | 连接数: {len(spans)}")

        # Remove span
        remove_options = [f"{s['span_id']}: {s['node1']}—{s['node2']}" for s in spans]
        to_remove = st.selectbox("删除连接", [""] + remove_options, key=f"{key_prefix}_remove")
        if to_remove and st.button("确认删除", key=f"{key_prefix}_confirm_remove"):
            target_sid = to_remove.split(":")[0]
            spans = [s for s in spans if s["span_id"] != target_sid]
            st.success(f"已删除 {target_sid}")
            # Note: do NOT st.rerun() here – caller needs the updated spans list
    else:
        st.info("尚未配置任何光缆连接")

    return spans


def render_span_visualization(nodes: Dict[str, Dict[str, Any]],
                              spans: List[Dict[str, Any]]) -> None:
    """
    Render a Plotly network visualization showing dual-fiber spans.
    TX shown as solid red, RX as dashed blue (simplified as single edge
    with metadata in hover since undirected graph drawing two edges
    directly on top of each other is visually confusing).
    """
    if not nodes:
        return

    G = nx.Graph()
    for nid, info in nodes.items():
        G.add_node(nid, lat=info.get("lat", 0), lon=info.get("lon", 0), node_type=info.get("node_type", "OADM"))

    for s in spans:
        G.add_edge(
            s["node1"], s["node2"],
            distance=s["distance"],
            tx_core=s["tx_core"],
            rx_core=s["rx_core"],
            cable=s["cable_type"]
        )

    fig = go.Figure()

    # Use geographic positions if available, else spring layout
    pos = {}
    has_geo = all("lat" in info and "lon" in info for info in nodes.values())
    if has_geo:
        for nid in G.nodes():
            pos[nid] = (G.nodes[nid]["lon"], G.nodes[nid]["lat"])
    else:
        pos = nx.spring_layout(G, seed=42)

    # Edges
    for u, v, data in G.edges(data=True):
        x0, y0 = pos[u]
        x1, y1 = pos[v]
        hover = (f"Link: {u} — {v}<br>"
                 f"Distance: {data.get('distance')} km<br>"
                 f"TX Core: {data.get('tx_core')} | RX Core: {data.get('rx_core')}<br>"
                 f"Cable: {data.get('cable')}")
        fig.add_trace(go.Scatter(
            x=[x0, x1, None],
            y=[y0, y1, None],
            mode='lines',
            line=dict(color='#F44336', width=3),
            hoverinfo='text',
            text=hover,
            showlegend=False
        ))

    # Nodes
    for nid in G.nodes():
        x, y = pos[nid]
        node_type = G.nodes[nid].get("node_type", "OADM")
        hover = f"Node: {nid}<br>Type: {node_type}"
        if has_geo:
            hover += f"<br>Lat: {G.nodes[nid]['lat']:.2f}, Lon: {G.nodes[nid]['lon']:.2f}"
        fig.add_trace(go.Scatter(
            x=[x],
            y=[y],
            mode='markers+text',
            marker=dict(size=35, color='#2196F3', line=dict(width=2, color='black')),
            text=nid,
            textposition='middle center',
            hoverinfo='text',
            hovertext=hover,
            showlegend=False
        ))

    fig.update_layout(
        title="光缆连接预览（红色：双向纤芯对，悬停查看 TX/RX 纤芯号）",
        showlegend=False,
        hovermode='closest',
        margin=dict(b=0, l=0, r=0, t=40),
        xaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
        yaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
        height=400
    )
    st.plotly_chart(fig, use_container_width=True)


def build_optical_span(span_config: Dict[str, Any]) -> Dict[str, Any]:
    """Validate and normalize a span configuration dict."""
    tx = int(span_config.get("tx_core", 1))
    rx = int(span_config.get("rx_core", 13))
    if not (1 <= tx <= 12):
        raise ValueError(f"TX core must be 1-12, got {tx}")
    if not (13 <= rx <= 24):
        raise ValueError(f"RX core must be 13-24, got {rx}")
    span_config["tx_core"] = tx
    span_config["rx_core"] = rx
    return span_config


if __name__ == "__main__":
    st.set_page_config(page_title="Cable Config Test", layout="wide")
    st.title("双纤光缆配置测试")

    test_nodes = {
        "NE1": {"lat": 37.77, "lon": -122.41, "node_type": "OADM"},
        "NE2": {"lat": 34.05, "lon": -118.24, "node_type": "OADM"},
        "NE3": {"lat": 40.71, "lon": -74.00, "node_type": "OXC"},
    }

    if "test_spans" not in st.session_state:
        st.session_state.test_spans = []

    updated_spans = render_cable_config(test_nodes, st.session_state.test_spans, key_prefix="test")
    st.session_state.test_spans = updated_spans

    render_span_visualization(test_nodes, updated_spans)
