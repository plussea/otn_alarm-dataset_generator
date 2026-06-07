"""
Frontend Integration Module for OTN Fault Simulation System
Integrates the enhanced simulation engine with Streamlit UI
"""

import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import time
import json
from datetime import datetime
from typing import Dict, List, Any, Optional

from .simulation_engine import OTNSimulationEngine, SimulationRequest
from .enhanced_propagator import EnhancedAlarmType, AlarmSeverity


class OTNSimulationFrontend:
    """Frontend integration class for OTN simulation"""

    def __init__(self):
        """Initialize frontend integration"""
        self.engine = OTNSimulationEngine()
        self.simulation_results = []
        self.current_scenario = None

    def render_scenario_selector(self) -> str:
        """Render scenario selection interface"""
        st.subheader("🎯 故障场景选择", anchor="scenario-selector")

        # Get all scenarios
        scenarios = self.engine.list_all_scenarios()

        # Group scenarios by category (updated for S01-S38)
        physical_scenarios = [s for s in scenarios if s["id"] in [
            "S01", "S02", "S03", "S04", "S05", "S06", "S07", "S08", "S09", "S10",
            "S21", "S22", "S23"  # New physical layer scenarios
        ]]
        electrical_scenarios = [s for s in scenarios if s["id"] in [
            "S11", "S12", "S13",  # Original electrical
            "S25", "S28", "S29", "S31", "S36"  # New equipment/system scenarios
        ]]
        protocol_scenarios = [s for s in scenarios if s["id"] in [
            "S14", "S15", "S16", "S17", "S18", "S19", "S20",  # Original protocol
            "S26", "S32", "S33", "S34", "S35", "S37", "S38"  # New protocol scenarios
        ]]

        col1, col2, col3 = st.columns(3)

        with col1:
            st.markdown("**📡 物理层/光层故障**")
            selected_scenario_physical = st.selectbox(
                "选择光层故障场景",
                options=physical_scenarios,
                format_func=lambda x: f"{x['id']} - {x['name']}",
                key="physical_scenario"
            )

        with col2:
            st.markdown("**⚡ 设备/系统故障**")
            selected_scenario_electrical = st.selectbox(
                "选择设备/系统故障场景",
                options=electrical_scenarios,
                format_func=lambda x: f"{x['id']} - {x['name']}",
                key="electrical_scenario"
            )

        with col3:
            st.markdown("**🔧 协议层/服务层故障**")
            selected_scenario_protocol = st.selectbox(
                "选择协议层故障场景",
                options=protocol_scenarios,
                format_func=lambda x: f"{x['id']} - {x['name']}",
                key="protocol_scenario"
            )

        # Determine which scenario is selected
        if st.session_state.get("scenario_category") == "physical":
            return selected_scenario_physical["id"] if selected_scenario_physical else None
        elif st.session_state.get("scenario_category") == "electrical":
            return selected_scenario_electrical["id"] if selected_scenario_electrical else None
        elif st.session_state.get("scenario_category") == "protocol":
            return selected_scenario_protocol["id"] if selected_scenario_protocol else None

        # Radio button for category selection
        st.radio(
            "故障类别",
            ["physical", "electrical", "protocol"],
            format_func=lambda x: {"physical": "📡 物理层/光层", "electrical": "⚡ 电层/系统", "protocol": "🔧 协议层"}[x],
            key="scenario_category",
            horizontal=True
        )

        # Return appropriate scenario
        category = st.session_state.get("scenario_category", "physical")
        if category == "physical":
            return selected_scenario_physical["id"] if selected_scenario_physical else None
        elif category == "electrical":
            return selected_scenario_electrical["id"] if selected_scenario_electrical else None
        elif category == "protocol":
            return selected_scenario_protocol["id"] if selected_scenario_protocol else None

        return selected_scenario_physical["id"] if selected_scenario_physical else None

    def render_network_config(self) -> Dict[str, Any]:
        """Render network configuration interface"""
        st.subheader("🌐 网络配置", anchor="network-config")

        col1, col2 = st.columns(2)

        with col1:
            topology_type = st.selectbox(
                "网络拓扑类型",
                ["MESH", "RING", "STAR"],
                format_func=lambda x: {
                    "MESH": "🕸️ 网状网络",
                    "RING": "⭕ 环形网络",
                    "STAR": "⭐ 星型网络"
                }[x],
                key="topology_type"
            )

            node_count = st.slider(
                "节点数量",
                min_value=5,
                max_value=20,
                value=8,
                step=1,
                key="node_count"
            )

        with col2:
            if topology_type == "MESH":
                connectivity_factor = st.slider(
                    "连接度因子",
                    min_value=0.1,
                    max_value=0.8,
                    value=0.4,
                    step=0.1,
                    key="connectivity_factor"
                )
            else:
                connectivity_factor = 0.4

            service_count = st.slider(
                "业务数量",
                min_value=1,
                max_value=10,
                value=3,
                step=1,
                key="service_count"
            )

            path_type = st.selectbox(
                "业务路径类型",
                ["long", "short"],
                format_func=lambda x: {"long": "长路径 (70-80%节点)", "short": "短路径 (随机)"}[x],
                key="path_type"
            )

        return {
            "topology_type": topology_type,
            "node_count": node_count,
            "connectivity_factor": connectivity_factor,
            "service_count": service_count,
            "path_type": path_type
        }

    def render_scenario_info(self, scenario_id: str):
        """Render detailed scenario information"""
        if not scenario_id:
            st.warning("请先选择一个故障场景")
            return

        scenario_info = self.engine.get_scenario_info(scenario_id)
        if not scenario_info:
            st.error("场景信息未找到")
            return

        st.subheader("📋 场景详细信息", anchor="scenario-info")

        # Display scenario details
        col1, col2 = st.columns(2)

        with col1:
            st.markdown(f"**场景ID:** {scenario_info['id']}")
            st.markdown(f"**场景名称:** {scenario_info['name']}")
            st.markdown("**根因:**")
            st.info(scenario_info['root_cause'])

        with col2:
            # Count alarms
            primary_count = len(scenario_info['primary_alarms'])
            derivative_count = len(scenario_info['derivative_alarms'])
            st.markdown(f"**主告警:** {primary_count} 种")
            for alarm in scenario_info['primary_alarms']:
                st.code(f"• {alarm}", language=None)

            st.markdown(f"**衍生告警:** {derivative_count} 种")
            # Show first 6 derivatives
            for alarm in scenario_info['derivative_alarms'][:6]:
                st.code(f"• {alarm}", language=None)
            if derivative_count > 6:
                st.caption(f"... 还有 {derivative_count - 6} 种衍生告警")

        # Show propagation chain visualization
        st.markdown("**🔗 告警传播链:**")
        if scenario_id == "S21":
            st.markdown("`RLOS → OTUk_LOF → ODU_LOF → PM_BDI → SM_BDI → SRV_INT`")
        elif scenario_id == "S22":
            st.markdown("`IOP_LOW → PM_BIP8_SD → PM_BEI_SD → SER_SLA_DEG` (降级)\n或 `IOP_LOW → OTUk_LOF → ODU_LOF → PM_BDI → SRV_INT` (中断)")
        elif scenario_id == "S26":
            st.markdown("`FEC_C_SD → PM_BIP8_SD → PM_BEI_SD → SER_SLA_DEG`")
        elif scenario_id == "S29":
            st.markdown("`FAIL/UNIT_FAIL → POWERALM → SPEED_FLUCT → LOC_FAULT → SRV_INT`")
        elif scenario_id == "S31":
            st.markdown("`RLOS → SRV_INT → RX_W_TO_P → RX_SWTR → RX_P_TO_W → 恢复`")
        elif scenario_id == "S36":
            st.markdown("`FAIL → SRV_INT → 自动恢复`")
        else:
            st.markdown("_传播链请参考场景逻辑规则_")

        st.markdown("**📝 传播逻辑:**")
        st.info(scenario_info['logic_rule'])

    def execute_simulation(self, scenario_id: str, network_config: Dict[str, Any]) -> Optional[Any]:
        """Execute simulation with selected scenario and configuration"""
        st.subheader("🚀 执行仿真", anchor="execute-simulation")

        # Execute button
        if st.button("🎯 开始故障仿真", type="primary", use_container_width=True):
            with st.spinner("正在执行故障仿真..."):
                try:
                    # Initialize network
                    success = self.engine.initialize_network(
                        network_config["topology_type"],
                        network_config["node_count"],
                        network_config["connectivity_factor"]
                    )

                    if not success:
                        st.error("网络初始化失败")
                        return None

                    # Create services
                    service_count = self.engine.create_services(
                        network_config["service_count"],
                        network_config["path_type"]
                    )

                    # Execute scenario
                    request = SimulationRequest(
                        scenario_id=scenario_id,
                        service_count=0  # Services already created
                    )

                    result = self.engine.execute_simulation(request)

                    if result.success:
                        self.simulation_results.append(result)
                        self.current_scenario = result
                        st.success(f"✅ 场景 {scenario_id} 执行成功!")

                        # Store result in session state
                        st.session_state["simulation_result"] = result
                        st.session_state["simulation_successful"] = True

                        return result
                    else:
                        st.error(f"❌ 场景执行失败: {result.error_message}")
                        return None

                except Exception as e:
                    st.error(f"仿真执行错误: {str(e)}")
                    return None

        # Check if we have a result from session state
        if "simulation_result" in st.session_state and st.session_state.get("simulation_successful"):
            return st.session_state["simulation_result"]

        return None

    def render_alarm_results(self, result):
        """Render simulation alarm results"""
        if not result:
            st.warning("请先执行仿真")
            return

        st.subheader("🚨 告警结果", anchor="alarm-results")

        # Summary statistics
        col1, col2, col3, col4 = st.columns(4)

        with col1:
            st.metric("总告警数", len(result.generated_alarms))
        with col2:
            st.metric("影响业务数", result.affected_services)
        with col3:
            st.metric("影响节点数", result.affected_nodes)
        with col4:
            st.metric("执行时间", f"{result.execution_time:.3f}s")

        # Alarm details table
        st.markdown("**告警详情:**")

        # Convert alarms to DataFrame for display
        alarm_data = []
        for alarm in result.generated_alarms:
            alarm_data.append({
                "时间": datetime.fromtimestamp(alarm.timestamp).strftime("%Y-%m-%d %H:%M:%S"),
                "节点": alarm.node_id,
                "告警类型": alarm.alarm_type.value,
                "告警代码": alarm.alarm_code,
                "严重级别": alarm.severity.value,
                "告警描述": alarm.cause,
                "是否主告警": "是" if alarm.is_primary else "否",
                "传播层级": alarm.propagation_level,
                "业务ID": alarm.service_id or "",
                "链路": f"{alarm.edge[0]}-{alarm.edge[1]}" if alarm.edge else ""
            })

        df_alarms = pd.DataFrame(alarm_data)

        # Color code by severity
        severity_colors = {
            "CRITICAL": "#FF4444",
            "MAJOR": "#FF8800",
            "MINOR": "#FFBB33",
            "WARNING": "#AAABB2"
        }

        st.dataframe(
            df_alarms,
            use_container_width=True,
            column_config={
                "严重级别": st.column_config.ColorColumn(
                    "严重级别",
                    help="告警严重级别",
                    format="🔴 %s"
                ),
                "是否主告警": st.column_config.CheckboxColumn(
                    "主告警",
                    help="是否为根因告警",
                    default=False
                )
            }
        )

    def render_alarm_visualization(self, result):
        """Render alarm visualization charts"""
        if not result or not result.generated_alarms:
            return

        st.subheader("📊 告警可视化", anchor="alarm-visualization")

        # Create charts
        col1, col2 = st.columns(2)

        with col1:
            # Severity distribution
            severity_counts = {}
            for alarm in result.generated_alarms:
                severity = alarm.severity.value
                severity_counts[severity] = severity_counts.get(severity, 0) + 1

            fig_severity = px.pie(
                values=list(severity_counts.values()),
                names=list(severity_counts.keys()),
                title="告警严重级别分布",
                color_discrete_map={
                    "CRITICAL": "#FF4444",
                    "MAJOR": "#FF8800",
                    "MINOR": "#FFBB33",
                    "WARNING": "#AAABB2"
                }
            )
            st.plotly_chart(fig_severity, use_container_width=True)

        with col2:
            # Node alarm distribution
            node_counts = {}
            for alarm in result.generated_alarms:
                node = alarm.node_id
                node_counts[node] = node_counts.get(node, 0) + 1

            fig_nodes = px.bar(
                x=list(node_counts.keys()),
                y=list(node_counts.values()),
                title="节点告警分布",
                labels={"x": "节点", "y": "告警数量"},
                color=list(node_counts.values()),
                color_continuous_scale="Reds"
            )
            fig_nodes.update_layout(showlegend=False)
            st.plotly_chart(fig_nodes, use_container_width=True)

        # Propagation level distribution
        col3, col4 = st.columns(2)

        with col3:
            prop_counts = {}
            for alarm in result.generated_alarms:
                level = alarm.propagation_level
                level_name = f"Level {level}" if level > 0 else "Root"
                prop_counts[level_name] = prop_counts.get(level_name, 0) + 1

            fig_prop = px.bar(
                x=list(prop_counts.keys()),
                y=list(prop_counts.values()),
                title="告警传播层级",
                labels={"x": "传播层级", "y": "告警数量"}
            )
            fig_prop.update_layout(showlegend=False)
            st.plotly_chart(fig_prop, use_container_width=True)

        with col4:
            # Primary vs Derivative
            primary_count = sum(1 for alarm in result.generated_alarms if alarm.is_primary)
            derivative_count = len(result.generated_alarms) - primary_count

            fig_primary = px.pie(
                values=[primary_count, derivative_count],
                names=["主告警", "衍生告警"],
                title="主告警 vs 衍生告警",
                color_discrete_map={
                    "主告警": "#FF4444",
                    "衍生告警": "#FFAA00"
                }
            )
            st.plotly_chart(fig_primary, use_container_width=True)

    def render_export_options(self, result):
        """Render data export options"""
        if not result:
            return

        st.subheader("💾 数据导出", anchor="data-export")

        col1, col2 = st.columns(2)

        with col1:
            if st.button("📄 导出告警数据 (CSV)", use_container_width=True):
                try:
                    # Generate CSV data
                    csv_data = self.engine.export_simulation_results([result], "csv")

                    # Prepare for download
                    st.download_button(
                        label="下载 CSV 文件",
                        data=csv_data,
                        file_name=f"otn_alarms_{result.scenario_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
                        mime="text/csv",
                        use_container_width=True
                    )
                except Exception as e:
                    st.error(f"CSV导出失败: {str(e)}")

        with col2:
            if st.button("📋 导出完整结果 (JSON)", use_container_width=True):
                try:
                    # Generate JSON data
                    json_data = self.engine.export_simulation_results([result], "json")

                    # Prepare for download
                    st.download_button(
                        label="下载 JSON 文件",
                        data=json_data,
                        file_name=f"otn_simulation_{result.scenario_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json",
                        mime="application/json",
                        use_container_width=True
                    )
                except Exception as e:
                    st.error(f"JSON导出失败: {str(e)}")

    def render_network_topology(self):
        """Render network topology visualization"""
        if not self.engine.current_network:
            return

        st.subheader("🕸️ 网络拓扑", anchor="network-topology")

        try:
            # Import graph_viz for network visualization
            from .ui.graph_viz import NetworkVisualizer

            visualizer = NetworkVisualizer()
            network_html = visualizer.create_interactive_graph(
                self.engine.current_network,
                title=f"OTN网络拓扑 - {st.session_state.get('topology_type', 'MESH')}",
                height=600
            )

            st.components.v1.html(network_html, height=600)

            # Show network statistics
            network_stats = self.engine.network_graph.get_network_statistics()
            st.markdown("**网络统计:**")

            col1, col2, col3 = st.columns(3)
            with col1:
                st.metric("节点数", network_stats["num_nodes"])
            with col2:
                st.metric("链路数", network_stats["num_edges"])
            with col3:
                st.metric("连通性", "✅" if network_stats["is_connected"] else "❌")

        except Exception as e:
            st.error(f"网络拓扑可视化失败: {str(e)}")

    def render_service_paths(self):
        """Render service path information"""
        if not self.engine.service_manager.get_all_services():
            return

        st.subheader("🛣️ 业务路径", anchor="service-paths")

        services = self.engine.get_service_paths()

        for i, service in enumerate(services):
            with st.expander(f"业务 {service['service_id']}: {service['source']} → {service['target']}"):
                col1, col2 = st.columns(2)

                with col1:
                    st.markdown(f"**路径长度:** {service['path_length']} 个节点")
                    st.markdown(f"**状态:** {service['status']}")
                    st.markdown("**路径序列:**")
                    st.code(" → ".join(service['path']), language=None)

                with col2:
                    # Simple path visualization
                    path_text = " → ".join(service['path'])
                    st.info(f"路由路径: {path_text}")

    def render_advanced_controls(self):
        """Render advanced simulation controls"""
        st.subheader("⚙️ 高级控制", anchor="advanced-controls")

        col1, col2 = st.columns(2)

        with col1:
            st.markdown("**批量场景执行:**")

            if st.button("🎯 执行所有场景", use_container_width=True):
                with st.spinner("正在执行所有故障场景..."):
                    try:
                        # Initialize network
                        network_config = {
                            "topology_type": st.session_state.get("topology_type", "MESH"),
                            "node_count": st.session_state.get("node_count", 8),
                            "connectivity_factor": st.session_state.get("connectivity_factor", 0.4),
                            "service_count": st.session_state.get("service_count", 3),
                            "path_type": st.session_state.get("path_type", "long")
                        }

                        success = self.engine.initialize_network(
                            network_config["topology_type"],
                            network_config["node_count"],
                            network_config["connectivity_factor"]
                        )

                        if success:
                            service_count = self.engine.create_services(
                                network_config["service_count"],
                                network_config["path_type"]
                            )

                            # Execute all scenarios (S01-S38, total 35)
                            results = self.engine.execute_all_scenarios(service_count=0)
                            self.simulation_results.extend(results)

                            st.success(f"✅ 成功执行 {len(results)}/35 个场景")

                            # Store results
                            st.session_state["batch_results"] = results

                            # Show summary
                            successful_count = sum(1 for r in results if r.success)
                            total_alarms = sum(len(r.generated_alarms) for r in results)

                            st.markdown(f"**批量执行结果:**")
                            st.markdown(f"- 成功场景: {successful_count}/{len(results)}")
                            st.markdown(f"- 总告警数: {total_alarms}")
                            st.markdown(f"- 平均告警/场景: {total_alarms/max(len(results), 1):.1f}")
                        else:
                            st.error("网络初始化失败，无法执行批量场景")

                    except Exception as e:
                        st.error(f"批量执行失败: {str(e)}")

        with col2:
            st.markdown("**仿真控制:**")

            if st.button("🔄 重置仿真", use_container_width=True):
                self.engine.reset_simulation()
                self.simulation_results.clear()
                self.current_scenario = None

                # Clear session state
                for key in ["simulation_result", "simulation_successful", "batch_results"]:
                    if key in st.session_state:
                        del st.session_state[key]

                st.success("✅ 仿真已重置")
                st.rerun()

            if st.button("📊 显示统计", use_container_width=True):
                if self.simulation_results:
                    stats = self._calculate_batch_statistics()
                    st.markdown("**仿真统计:**")
                    st.json(stats)

    def _calculate_batch_statistics(self) -> Dict[str, Any]:
        """Calculate batch execution statistics"""
        if not self.simulation_results:
            return {}

        successful_results = [r for r in self.simulation_results if r.success]

        # Group by scenario category
        scenario_categories = {
            "physical": ["S01", "S02", "S03", "S04", "S05", "S06", "S07", "S08", "S09", "S10", "S21", "S22", "S23"],
            "equipment": ["S11", "S12", "S13", "S25", "S28", "S29", "S31", "S36"],
            "protocol": ["S14", "S15", "S16", "S17", "S18", "S19", "S20", "S26", "S32", "S33", "S34", "S35", "S37", "S38"]
        }

        def get_category(scenario_id):
            for cat, ids in scenario_categories.items():
                if scenario_id in ids:
                    return cat
            return "other"

        # Calculate per-category stats
        category_stats = {cat: {"count": 0, "alarms": 0} for cat in ["physical", "equipment", "protocol", "other"]}
        for r in successful_results:
            cat = get_category(r.scenario_id)
            category_stats[cat]["count"] += 1
            category_stats[cat]["alarms"] += len(r.generated_alarms)

        return {
            "total_scenarios": len(self.simulation_results),
            "successful_scenarios": len(successful_results),
            "total_alarms": sum(len(r.generated_alarms) for r in successful_results),
            "total_execution_time": sum(r.execution_time for r in successful_results),
            "average_alarms_per_scenario": sum(len(r.generated_alarms) for r in successful_results) / len(successful_results) if successful_results else 0,
            "most_affected_services": max(r.affected_services for r in successful_results) if successful_results else 0,
            "most_affected_nodes": max(r.affected_nodes for r in successful_results) if successful_results else 0,
            "by_category": category_stats
        }

    def render_complete_interface(self):
        """Render the complete frontend interface"""
        st.title("🚨 OTN 故障仿真系统 v2.0")
        st.markdown("*基于真实数据的35个故障场景仿真和告警传播分析*")

        # Sidebar for navigation
        with st.sidebar:
            st.markdown("## 📍 导航")
            st.markdown(f"**总场景数:** 35个")
            st.markdown("- 物理层/光层: 13个 (S01-S10, S21-S23)")
            st.markdown("- 设备/系统: 8个 (S11-S13, S25, S28-S29, S31, S36)")
            st.markdown("- 协议/服务层: 14个 (S14-S20, S26, S32-S35, S37-S38)")

            page = st.selectbox(
                "选择页面",
                [
                    "🎯 场景选择",
                    "🌐 网络配置",
                    "🚀 仿真执行",
                    "🚨 告警结果",
                    "📊 可视化分析",
                    "💾 数据导出",
                    "⚙️ 高级控制"
                ],
                key="navigation"
            )

        # Main content area based on selection
        if page == "🎯 场景选择":
            scenario_id = self.render_scenario_selector()
            self.render_scenario_info(scenario_id)

            # Store selected scenario
            if scenario_id:
                st.session_state["selected_scenario"] = scenario_id

        elif page == "🌐 网络配置":
            network_config = self.render_network_config()
            st.session_state["network_config"] = network_config

        elif page == "🚀 仿真执行":
            # Get configuration and scenario
            scenario_id = st.session_state.get("selected_scenario")
            network_config = st.session_state.get("network_config", {
                "topology_type": "MESH",
                "node_count": 8,
                "connectivity_factor": 0.4,
                "service_count": 3,
                "path_type": "long"
            })

            if scenario_id:
                result = self.execute_simulation(scenario_id, network_config)
                if result:
                    st.session_state["current_result"] = result
            else:
                st.warning("请先在场景选择页面选择一个故障场景")

        elif page == "🚨 告警结果":
            result = st.session_state.get("current_result")
            self.render_alarm_results(result)

        elif page == "📊 可视化分析":
            result = st.session_state.get("current_result")
            self.render_alarm_visualization(result)
            self.render_network_topology()
            self.render_service_paths()

        elif page == "💾 数据导出":
            result = st.session_state.get("current_result")
            self.render_export_options(result)

        elif page == "⚙️ 高级控制":
            self.render_advanced_controls()


# Initialize frontend integration
def create_otn_simulation_frontend():
    """Create and return the OTN simulation frontend"""
    return OTNSimulationFrontend()