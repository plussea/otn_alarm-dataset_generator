"""
Rack Visualizer for manual NE configuration.
Renders a 4x4 slot grid with board selection and port/layer configuration.
Compatible with core.network_graph.NetworkElement shelf structure.
"""

import streamlit as st
from typing import Dict, List, Optional, Any
from core.network_graph import NetworkElement, BOARD_TYPES, DevicePort


# Port type options mapped to typical sub_ports
PORT_TYPE_OPTIONS = {
    "OUT": {"sub_ports": ["OUT1/OUT2", "OUT11/OUT12"], "default_layer": "OCh"},
    "IN": {"sub_ports": ["IN1/IN2"], "default_layer": "OCh"},
    "LINE": {"sub_ports": ["LINE1/LINE2"], "default_layer": "OCh"},
    "CLIENT": {"sub_ports": ["CLIENT1/CLIENT2"], "default_layer": "ODU2e:1"},
}

ALL_SUB_PORTS = ["OUT1/OUT2", "OUT11/OUT12", "IN1/IN2", "LINE1/LINE2", "CLIENT1/CLIENT2"]

ALL_LAYERS = [
    "OCh", "OTU1", "OTU2", "OTU3", "OTU4",
    "ODU0", "ODU1", "ODU2", "ODU2e", "ODU3", "ODU4"
]


def get_default_rack(slot_count: int = 16) -> Dict[int, Dict[str, Any]]:
    """
    Return a default rack configuration with all slots initialized.
    Default board is TNK3SLO1 (a common line/packet board).
    """
    return {
        i: {
            "board_type": "TNK3SLO1",
            "ports": []
        }
        for i in range(1, slot_count + 1)
    }


def _slot_color(board_type: str, has_ports: bool) -> str:
    """Return a CSS color hint for slot state."""
    if board_type == "TNK3SLO1" and not has_ports:
        return "#9E9E9E"  # Gray - default uninitialized
    if has_ports:
        return "#4CAF50"  # Green - configured
    return "#FFC107"  # Yellow/Amber - board selected but no ports


def format_location_preview(shelf: int, slot: int, board: str,
                            port: str, sub_port: Optional[str] = None,
                            layer: Optional[str] = None) -> str:
    """Return a human-readable location string for preview."""
    return NetworkElement.format_location(shelf, slot, board, port, sub_port, layer)


def render_rack_config(node_id: str,
                       rack_state: Optional[Dict[int, Dict[str, Any]]],
                       key_prefix: str = "rack") -> Dict[int, Dict[str, Any]]:
    """
    Render the 16-slot rack configuration UI for a single NE.

    Args:
        node_id: The NE identifier being configured.
        rack_state: Existing rack configuration for this node, or None.
        key_prefix: Prefix for Streamlit widget keys to avoid collisions.

    Returns:
        Updated rack configuration dict.
        Format: {slot_num: {"board_type": str, "ports": [dict, ...]}}
    """
    if rack_state is None:
        rack_state = get_default_rack()

    # Ensure all 16 slots exist
    for i in range(1, 17):
        if i not in rack_state:
            rack_state[i] = {"board_type": "TNK3SLO1", "ports": []}

    st.markdown(f"#### 机框配置：{node_id}")

    # Shelf selector (currently only shelf 0 is supported by core models)
    shelf = st.selectbox(
        "选择子架",
        options=list(range(1, 17)),
        index=0,
        key=f"{key_prefix}_{node_id}_shelf"
    )

    st.caption(f"当前展示子架 {shelf}（机柜 0）")

    updated_state = {k: dict(v) for k, v in rack_state.items()}

    # Render 4x4 slot grid
    rows = 4
    cols = 4
    slot_idx = 1
    for row in range(rows):
        columns = st.columns(cols)
        for col in range(cols):
            with columns[col]:
                slot_num = slot_idx
                slot_data = updated_state.get(slot_num, {"board_type": "TNK3SLO1", "ports": []})
                board_type = slot_data.get("board_type", "TNK3SLO1")
                ports = list(slot_data.get("ports", []))
                has_ports = len(ports) > 0
                color = _slot_color(board_type, has_ports)

                # Compact slot card using a container with a border
                with st.container(border=True):
                    st.markdown(
                        f"<div style='text-align:center; font-weight:bold;'>槽位 {slot_num}</div>",
                        unsafe_allow_html=True
                    )

                    # Board type dropdown
                    selected_board = st.selectbox(
                        "板卡",
                        options=BOARD_TYPES,
                        index=BOARD_TYPES.index(board_type) if board_type in BOARD_TYPES else 0,
                        key=f"{key_prefix}_{node_id}_slot_{slot_num}_board",
                        label_visibility="collapsed"
                    )

                    # Tiny color indicator
                    st.markdown(
                        f"<div style='height:4px; background-color:{color}; border-radius:2px; margin:4px 0;'></div>",
                        unsafe_allow_html=True
                    )

                    # Update board in state
                    updated_state[slot_num]["board_type"] = selected_board

                    # Port configuration expander
                    with st.expander("端口配置", expanded=False):
                        # Show existing ports
                        new_ports = []
                        for pidx, port in enumerate(ports):
                            port_id = port.get("port_id", "1")
                            port_type = port.get("port_type", "OUT")
                            sub_port = port.get("sub_port", "OUT1/OUT2")
                            layer = port.get("layer", "OCh")

                            st.markdown(f"**端口 {pidx + 1}**")
                            c1, c2 = st.columns(2)
                            with c1:
                                pt = st.selectbox(
                                    "类型",
                                    options=list(PORT_TYPE_OPTIONS.keys()),
                                    index=list(PORT_TYPE_OPTIONS.keys()).index(port_type) if port_type in PORT_TYPE_OPTIONS else 0,
                                    key=f"{key_prefix}_{node_id}_{slot_num}_port_{pidx}_type"
                                )
                            with c2:
                                available_sub_ports = PORT_TYPE_OPTIONS.get(pt, {}).get("sub_ports", ["OUT1/OUT2"])
                                if sub_port not in available_sub_ports:
                                    sub_port = available_sub_ports[0]
                                sp = st.selectbox(
                                    "子端口",
                                    options=available_sub_ports,
                                    index=available_sub_ports.index(sub_port) if sub_port in available_sub_ports else 0,
                                    key=f"{key_prefix}_{node_id}_{slot_num}_port_{pidx}_sub"
                                )

                            # Layer with channel/index selection
                            default_layer = PORT_TYPE_OPTIONS.get(pt, {}).get("default_layer", "OCh")
                            lyr_options = ALL_LAYERS + [f"{lyr}:{i}" for lyr in ALL_LAYERS for i in range(1, 41)]
                            # Deduplicate while preserving order roughly
                            lyr_options = list(dict.fromkeys(lyr_options))
                            if layer not in lyr_options:
                                layer = default_layer
                            lyr = st.selectbox(
                                "层/通道",
                                options=lyr_options,
                                index=lyr_options.index(layer) if layer in lyr_options else 0,
                                key=f"{key_prefix}_{node_id}_{slot_num}_port_{pidx}_layer"
                            )

                            new_ports.append({
                                "port_id": port_id,
                                "port_type": pt,
                                "sub_port": sp,
                                "layer": lyr
                            })

                            st.divider()

                        # Add / remove port buttons
                        bc1, bc2 = st.columns(2)
                        with bc1:
                            if st.button("➕ 添加端口", key=f"{key_prefix}_{node_id}_{slot_num}_add_port"):
                                default_pt = "OUT"
                                new_ports.append({
                                    "port_id": str(len(new_ports) + 1),
                                    "port_type": default_pt,
                                    "sub_port": "OUT1/OUT2",
                                    "layer": "OCh"
                                })
                                # We need to trigger a rerun so the new port widget appears
                                st.rerun()
                        with bc2:
                            if new_ports and st.button("➖ 删除最后一个端口", key=f"{key_prefix}_{node_id}_{slot_num}_del_port"):
                                new_ports.pop()
                                st.rerun()

                        updated_state[slot_num]["ports"] = new_ports

                        # Live preview for first port (or generic preview)
                        if new_ports:
                            preview_port = new_ports[0]
                            preview = format_location_preview(
                                shelf=0,  # Rack is fixed to 0
                                slot=slot_num,
                                board=selected_board,
                                port=preview_port["port_id"],
                                sub_port=preview_port["sub_port"],
                                layer=preview_port["layer"]
                            )
                        else:
                            preview = format_location_preview(
                                shelf=0,
                                slot=slot_num,
                                board=selected_board,
                                port="1"
                            )
                        st.caption(f"预览: `{preview}`")

            slot_idx += 1

    return updated_state


def render_node_rack_selector(nodes_dict: Dict[str, Dict[str, Any]],
                               key_prefix: str = "manual_rack") -> Dict[str, Dict[int, Dict[str, Any]]]:
    """
    Render a node selector + rack config combo for multiple nodes.
    Returns a dict mapping node_id -> rack_state.
    """
    if not nodes_dict:
        st.info("请先创建网元（阶段1）")
        return {}

    node_ids = sorted(nodes_dict.keys())
    selected_node = st.selectbox("选择要配置的网元", node_ids, key=f"{key_prefix}_node_select")

    # Ensure each node has a rack_config in session state
    all_racks = {}
    for nid in node_ids:
        default_rc = nodes_dict[nid].get("rack_config", get_default_rack())
        all_racks[nid] = default_rc

    updated_rack = render_rack_config(
        node_id=selected_node,
        rack_state=all_racks.get(selected_node),
        key_prefix=key_prefix
    )
    all_racks[selected_node] = updated_rack
    return all_racks


if __name__ == "__main__":
    st.set_page_config(page_title="Rack Visualizer Test", layout="wide")
    st.title("机框可视化测试")

    test_state = {
        1: {"board_type": "TNK3SLO1", "ports": [{"port_id": "1", "port_type": "OUT", "sub_port": "OUT11/OUT12", "layer": "ODU2e:14"}]},
        2: {"board_type": "K1OB1", "ports": [{"port_id": "1", "port_type": "LINE", "sub_port": "LINE1/LINE2", "layer": "OCh"}]},
    }

    result = render_rack_config("NE1", test_state, key_prefix="test")
    st.divider()
    st.json(result)
