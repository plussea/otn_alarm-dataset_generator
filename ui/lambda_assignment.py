"""
Wavelength and ODUk assignment UI for manual service creation.
Provides 40-channel matrix visualization and service path configuration.
"""

import streamlit as st
import networkx as nx
from typing import Dict, List, Optional, Tuple, Any


def _check_wavelength_available(path_sequence: List[str],
                                 wavelength: str,
                                 wavelength_usage: Dict[Tuple[str, str, str], str]) -> bool:
    """Check if a wavelength is available on all edges of a path."""
    edges = [(path_sequence[i], path_sequence[i + 1]) for i in range(len(path_sequence) - 1)]
    for u, v in edges:
        if wavelength_usage.get((u, v, wavelength)) is not None:
            return False
        if wavelength_usage.get((v, u, wavelength)) is not None:
            return False
    return True


def _check_odu4_available(path_sequence: List[str],
                           odu_index: int,
                           odu4_usage: Dict[Tuple[str, str, int], int]) -> bool:
    """Check if an ODU4 container index is available on all edges of a path."""
    edges = [(path_sequence[i], path_sequence[i + 1]) for i in range(len(path_sequence) - 1)]
    for u, v in edges:
        if odu4_usage.get((u, v, odu_index)) is not None:
            return False
        if odu4_usage.get((v, u, odu_index)) is not None:
            return False
    return True


def _allocate_wavelength(path_sequence: List[str],
                         wavelength: str,
                         wavelength_usage: Dict[Tuple[str, str, str], str],
                         service_id: str) -> None:
    """Allocate wavelength on all edges of a path."""
    edges = [(path_sequence[i], path_sequence[i + 1]) for i in range(len(path_sequence) - 1)]
    for u, v in edges:
        wavelength_usage[(u, v, wavelength)] = service_id


def _allocate_odu4(path_sequence: List[str],
                    odu_index: int,
                    odu4_usage: Dict[Tuple[str, str, int], int],
                    service_id: str) -> None:
    """Allocate ODU4 container on all edges of a path."""
    edges = [(path_sequence[i], path_sequence[i + 1]) for i in range(len(path_sequence) - 1)]
    for u, v in edges:
        odu4_usage[(u, v, odu_index)] = service_id


def _release_wavelength(path_sequence: List[str],
                        wavelength: str,
                        wavelength_usage: Dict[Tuple[str, str, str], str]) -> None:
    edges = [(path_sequence[i], path_sequence[i + 1]) for i in range(len(path_sequence) - 1)]
    for u, v in edges:
        wavelength_usage.pop((u, v, wavelength), None)
        wavelength_usage.pop((v, u, wavelength), None)


def _release_odu4(path_sequence: List[str],
                   odu_index: int,
                   odu4_usage: Dict[Tuple[str, str, int], int]) -> None:
    edges = [(path_sequence[i], path_sequence[i + 1]) for i in range(len(path_sequence) - 1)]
    for u, v in edges:
        odu4_usage.pop((u, v, odu_index), None)
        odu4_usage.pop((v, u, odu_index), None)


def _generate_service_id(existing_services: List[Dict[str, Any]]) -> str:
    nums = []
    for svc in existing_services:
        sid = svc.get("service_id", "SVC_0000")
        try:
            nums.append(int(sid.split("_")[1]))
        except (IndexError, ValueError):
            pass
    next_num = max(nums, default=0) + 1
    return f"SVC_{next_num:04d}"


def render_lambda_assignment(
    nodes: Dict[str, Dict[str, Any]],
    spans: List[Dict[str, Any]],
    existing_services: List[Dict[str, Any]],
    wavelength_usage: Dict[Tuple[str, str, str], str],
    odu4_usage: Dict[Tuple[str, str, int], int],
    key_prefix: str = "lambda"
) -> Tuple[List[Dict[str, Any]], Dict[Tuple[str, str, str], str], Dict[Tuple[str, str, int], int]]:
    """
    Render the wavelength/ODU assignment UI and return updated state.
    """
    st.markdown("#### 业务与波道分配（RWA）")

    services = list(existing_services)
    w_usage = dict(wavelength_usage)
    o_usage = dict(odu4_usage)

    node_ids = sorted(nodes.keys())
    if len(node_ids) < 2:
        st.info("请先在阶段1创建至少两个网元")
        return services, w_usage, o_usage

    # Build graph from spans
    G = nx.Graph()
    for nid in node_ids:
        G.add_node(nid)
    for s in spans:
        G.add_edge(s["node1"], s["node2"])

    if G.number_of_edges() == 0:
        st.info("请先在阶段3配置光缆连接")
        return services, w_usage, o_usage

    # --- Service creation panel ---
    with st.container(border=True):
        c1, c2 = st.columns(2)
        with c1:
            src = st.selectbox("源网元", node_ids, key=f"{key_prefix}_src")
        with c2:
            dst_options = [n for n in node_ids if n != src]
            dst = st.selectbox("宿网元", dst_options, key=f"{key_prefix}_dst")

        path_mode = st.radio("路径模式", ["自动最短路径", "手动逐跳"], horizontal=True, key=f"{key_prefix}_path_mode")

        computed_path = []
        if path_mode == "自动最短路径":
            try:
                computed_path = nx.shortest_path(G, src, dst)
            except nx.NetworkXNoPath:
                st.warning("源宿网元之间无可用路径，请检查光缆连接")
        else:
            # Manual path: user selects intermediate nodes in order
            manual_path = st.multiselect(
                "途经节点（按顺序）",
                options=[n for n in node_ids if n not in (src, dst)],
                key=f"{key_prefix}_manual_nodes"
            )
            candidate_path = [src] + list(manual_path) + [dst]
            # Validate connectivity
            valid = True
            for i in range(len(candidate_path) - 1):
                if not G.has_edge(candidate_path[i], candidate_path[i + 1]):
                    valid = False
                    break
            if valid and len(candidate_path) >= 2:
                computed_path = candidate_path
            else:
                st.warning("手动路径存在不连续的跳，请修正")

        if computed_path:
            st.success(f"路径: {' → '.join(computed_path)}")

        c3, c4 = st.columns(2)
        with c3:
            wavelength = st.selectbox("波道", [f"Ch{i}" for i in range(1, 41)], index=4, key=f"{key_prefix}_ch")
        with c4:
            odu_label = st.selectbox("ODUk 时隙", [f"ODU4:{i}" for i in range(1, 5)], index=0, key=f"{key_prefix}_odu")
        odu_index = int(odu_label.split(":")[1])

        if computed_path and st.button("分配业务", key=f"{key_prefix}_add_svc"):
            # Validate wavelength
            if not _check_wavelength_available(computed_path, wavelength, w_usage):
                st.error(f"波道 {wavelength} 在路径某段上已被占用")
            elif not _check_odu4_available(computed_path, odu_index, o_usage):
                st.error(f"ODU4 时隙 {odu_index} 在路径某段上已被占用")
            else:
                sid = _generate_service_id(services)
                _allocate_wavelength(computed_path, wavelength, w_usage, sid)
                _allocate_odu4(computed_path, odu_index, o_usage, sid)
                services.append({
                    "service_id": sid,
                    "source": src,
                    "target": dst,
                    "path_sequence": list(computed_path),
                    "assigned_wavelength": wavelength,
                    "odu4_container_index": odu_index
                })
                st.success(f"业务 {sid} 分配成功（{wavelength}, ODU4:{odu_index}）")
                st.rerun()

    # --- Wavelength occupancy matrix (per edge) ---
    st.markdown("##### 波道占用矩阵（按链路查看）")
    edge_options = [f"{s['node1']} — {s['node2']}" for s in spans]
    selected_edge_str = st.selectbox("查看链路", edge_options, key=f"{key_prefix}_edge_view")
    if selected_edge_str:
        u_str, v_str = selected_edge_str.split(" — ")
        u, v = u_str.strip(), v_str.strip()

        st.caption(f"红色=已占用 | 绿色=可用 | 黄色=当前选中冲突")
        ch_buttons_per_row = 8
        rows_count = 5  # 40 channels / 8 = 5 rows
        for row in range(rows_count):
            cols = st.columns(ch_buttons_per_row)
            for col_idx in range(ch_buttons_per_row):
                ch_num = row * ch_buttons_per_row + col_idx + 1
                ch = f"Ch{ch_num}"
                occupied_by = w_usage.get((u, v, ch)) or w_usage.get((v, u, ch))
                if occupied_by:
                    bg = "#F44336"  # Red
                    text_color = "white"
                    label = f"{ch}\n{occupied_by}"
                else:
                    bg = "#4CAF50"  # Green
                    text_color = "white"
                    label = ch
                with cols[col_idx]:
                    st.markdown(
                        f"""
                        <div style='
                            background-color:{bg}; color:{text_color}; text-align:center;
                            padding:6px; border-radius:4px; font-size:12px; font-weight:bold;
                            margin-bottom:4px;
                        '>
                            {label}
                        </div>
                        """,
                        unsafe_allow_html=True
                    )

    # --- Service summary ---
    if services:
        st.markdown("##### 已配置业务汇总")
        svc_data = []
        for svc in services:
            svc_data.append({
                "业务ID": svc["service_id"],
                "源": svc["source"],
                "宿": svc["target"],
                "路径": " → ".join(svc["path_sequence"]),
                "波道": svc["assigned_wavelength"],
                "ODU": f"ODU4:{svc['odu4_container_index']}"
            })
        st.dataframe(svc_data, use_container_width=True)

        # Remove service
        remove_options = [f"{s['service_id']} ({s['assigned_wavelength']}, ODU4:{s['odu4_container_index']})" for s in services]
        to_remove = st.selectbox("删除业务", [""] + remove_options, key=f"{key_prefix}_remove_svc")
        if to_remove and st.button("确认删除业务", key=f"{key_prefix}_confirm_remove_svc"):
            target_sid = to_remove.split(" ")[0]
            svc = next((s for s in services if s["service_id"] == target_sid), None)
            if svc:
                _release_wavelength(svc["path_sequence"], svc["assigned_wavelength"], w_usage)
                _release_odu4(svc["path_sequence"], svc["odu4_container_index"], o_usage)
                services = [s for s in services if s["service_id"] != target_sid]
                st.success(f"已删除业务 {target_sid}")
                st.rerun()
    else:
        st.info("尚未分配任何业务")

    return services, w_usage, o_usage


if __name__ == "__main__":
    st.set_page_config(page_title="Lambda Assignment Test", layout="wide")
    st.title("波长与ODU分配测试")

    test_nodes = {"NE1": {}, "NE2": {}, "NE3": {}}
    test_spans = [
        {"node1": "NE1", "node2": "NE2"},
        {"node1": "NE2", "node2": "NE3"},
    ]

    if "test_svcs" not in st.session_state:
        st.session_state.test_svcs = []
    if "test_wu" not in st.session_state:
        st.session_state.test_wu = {}
    if "test_ou" not in st.session_state:
        st.session_state.test_ou = {}

    svcs, wu, ou = render_lambda_assignment(
        test_nodes, test_spans,
        st.session_state.test_svcs,
        st.session_state.test_wu,
        st.session_state.test_ou,
        key_prefix="test"
    )
    st.session_state.test_svcs = svcs
    st.session_state.test_wu = wu
    st.session_state.test_ou = ou
