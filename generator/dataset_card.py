"""
Dataset Card Generator - Renders the data-governance report (dataset_card.md).
Aggregates coverage, distribution, long-tail ratio and known biases
for one dataset generation run.
"""

import os
from collections import Counter
from typing import List, Dict, Any

from config.config import GeneratorConfig
from core.scenario_registry import ALL_SCENARIOS

# Re-exported from the scenario registry (single source of truth)
ALL_SCENARIO_IDS = ALL_SCENARIOS

KNOWN_BIASES = [
    "场景采样采用欠采样均衡策略，近似均匀分布，非真实网络告警分布",
    "故障注入位置按节点/边 50/50 硬编码选择，未按场景类型区分适用性",
    "保护倒换（protection_switch）未仿真，恒为 false",
    "当前引擎未实现上游 BDI 传播，仅有下游 AIS",
    "物理孪生为简化跨段级模型（跨段损耗 + 放大器增益近似），非 GNPy 级全链路仿真",
    "真实校准依赖历史告警 CSV 的可获得性；无真实数据时抖动/清除时延为规则默认值",
    "系统级（S09/S10）与管理面（S13）场景无单一故障注入点，fault_object 为 system-wide",
    "部分场景的衍生告警无父子链（parent_alarm_id 为 null），归属独立 chain",
    "长尾模式（多故障/间歇/遮蔽/恢复）的时间模型为参数化合成，非真实时序拟合",
    "模型输入视图 CSV 不含 clear 恢复事件（clear/duplicate 仅存在于 dossier 与 benchmark）"
]


class DatasetCardGenerator:
    """
    Renders dataset_card.md from the step dossiers of one generation run.
    """

    def __init__(self, config: GeneratorConfig = None):
        """
        Initialize the dataset card generator.

        Args:
            config: Configuration instance
        """
        self.config = config or GeneratorConfig()

    def render_card(self, step_dossiers: List[Dict[str, Any]],
                    episode_count: int, steps_per_episode: int,
                    calibration_profile=None) -> str:
        """
        Render and write dataset_card.md.

        Args:
            step_dossiers: Flat list of per-step dossiers from all episodes
            episode_count: Number of episodes in this run
            steps_per_episode: Steps per episode in this run
            calibration_profile: CalibrationProfile used for this run (Phase 3)

        Returns:
            Path to the written Markdown file
        """
        stats = self._aggregate(step_dossiers)
        content = self._render_markdown(stats, episode_count, steps_per_episode,
                                        calibration_profile)

        filepath = os.path.join(self.config.alarm_dataset_dir,
                                self.config.dataset_card_filename)
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(content)

        print(f"Exported dataset card to: {filepath}")
        return filepath

    def _aggregate(self, step_dossiers: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Aggregate governance statistics from step dossiers."""
        scenario_counts = Counter(d["root_cause_id"] for d in step_dossiers)
        mode_counts = Counter(d.get("pattern", {}).get("mode", "normal")
                              for d in step_dossiers)
        severity_counts = Counter()
        chain_lengths = Counter()
        suppressed = 0
        total_alarms = 0
        clear_alarms = 0
        difficulty_counts = Counter(d["evaluation"]["difficulty_level"]
                                    for d in step_dossiers)

        for dossier in step_dossiers:
            for alarm in dossier["alarms"]:
                severity_counts[alarm["severity"]] += 1
                total_alarms += 1
                if alarm["is_suppressed"]:
                    suppressed += 1
                if alarm.get("event_kind") == "clear":
                    clear_alarms += 1
            for chain_id in {a["chain_id"] for a in dossier["alarms"] if a["chain_id"]}:
                chain_len = sum(1 for a in dossier["alarms"] if a["chain_id"] == chain_id)
                chain_lengths[chain_len] += 1

        mean_per_scenario = (sum(scenario_counts.values()) / len(ALL_SCENARIO_IDS)
                             if step_dossiers else 0)
        long_tail = [sid for sid in ALL_SCENARIO_IDS
                     if scenario_counts.get(sid, 0) < mean_per_scenario]

        # Physical twin aggregation (Phase 3)
        physical_steps = 0
        impaired_steps = 0
        los_links = 0
        min_osnr_values = []
        for dossier in step_dossiers:
            summary = (dossier.get("physical_state") or {}).get("summary")
            if not summary:
                continue
            physical_steps += 1
            impaired_steps += 1 if summary.get("impaired_link_count", 0) > 0 else 0
            los_links += summary.get("los_link_count", 0)
            if summary.get("min_osnr_db") is not None:
                min_osnr_values.append(summary["min_osnr_db"])

        return {
            "total_samples": len(step_dossiers),
            "total_alarms": total_alarms,
            "clear_alarms": clear_alarms,
            "scenario_counts": scenario_counts,
            "mode_counts": mode_counts,
            "severity_counts": severity_counts,
            "chain_lengths": chain_lengths,
            "suppressed": suppressed,
            "difficulty_counts": difficulty_counts,
            "long_tail_scenarios": long_tail,
            "long_tail_ratio": (len(long_tail) / len(ALL_SCENARIO_IDS)
                                if step_dossiers else 0),
            "long_tail_sample_ratio": (
                sum(v for k, v in mode_counts.items() if k != "normal")
                / len(step_dossiers) if step_dossiers else 0),
            "physical_steps": physical_steps,
            "impaired_steps": impaired_steps,
            "los_links": los_links,
            "min_osnr_db": round(min(min_osnr_values), 2) if min_osnr_values else None,
            "mean_min_osnr_db": (round(sum(min_osnr_values) / len(min_osnr_values), 2)
                                 if min_osnr_values else None)
        }

    def _render_markdown(self, stats: Dict[str, Any],
                         episode_count: int, steps_per_episode: int,
                         calibration_profile=None) -> str:
        """Render the dataset card Markdown content."""
        lines = [
            "# Dataset Card — OTN Alarm Dataset",
            "",
            "## 概览",
            "",
            f"- 样本数（step 级）: {stats['total_samples']}",
            f"- 结构: {episode_count} episodes × {steps_per_episode} steps",
            f"- 告警总数: {stats['total_alarms']}",
            f"- 被抑制告警: {stats['suppressed']} "
            f"({self._pct(stats['suppressed'], stats['total_alarms'])})",
            f"- clear 恢复事件: {stats['clear_alarms']}",
            "",
            "## 长尾干预模式分布",
            "",
            "| 干预模式 | 样本数 | 占比 |",
            "| --- | --- | --- |"
        ]
        for mode in ("normal", "multi_fault", "intermittent", "masked", "recovery"):
            count = stats["mode_counts"].get(mode, 0)
            lines.append(f"| {mode} | {count} | {self._pct(count, stats['total_samples'])} |")

        lines += [
            "",
            "## 场景覆盖（S01–S20）",
            "",
            "| 场景 | 样本数 |",
            "| --- | --- |"
        ]
        for sid in ALL_SCENARIO_IDS:
            lines.append(f"| {sid} | {stats['scenario_counts'].get(sid, 0)} |")

        lines += [
            "",
            "## 严重度分布",
            "",
            "| 严重度 | 告警数 | 占比 |",
            "| --- | --- | --- |"
        ]
        for sev in ("CRITICAL", "MAJOR", "MINOR", "WARNING"):
            count = stats["severity_counts"].get(sev, 0)
            lines.append(f"| {sev} | {count} | {self._pct(count, stats['total_alarms'])} |")

        lines += [
            "",
            "## 传播链长度分布",
            "",
            "| 链长度（告警数） | 链数量 |",
            "| --- | --- |"
        ]
        for length in sorted(stats["chain_lengths"]):
            lines.append(f"| {length} | {stats['chain_lengths'][length]} |")

        lines += [
            "",
            "## 难度分层",
            "",
            "| 难度 | 样本数 | 占比 |",
            "| --- | --- | --- |"
        ]
        for level in ("easy", "medium", "hard"):
            count = stats["difficulty_counts"].get(level, 0)
            lines.append(f"| {level} | {count} | {self._pct(count, stats['total_samples'])} |")

        lines += [
            "",
            "## 长尾分析",
            "",
            f"- 长尾场景（样本数低于均值）: {', '.join(stats['long_tail_scenarios']) or '无'}",
            f"- 长尾场景比例: {stats['long_tail_ratio']:.0%}",
            f"- 长尾干预样本比例（非 normal 模式）: {stats['long_tail_sample_ratio']:.0%}",
            "",
            "## 物理孪生状态（Phase 3）",
            "",
            f"- 含物理状态快照的样本: {stats['physical_steps']}/{stats['total_samples']}",
            f"- 存在劣化/中断链路的样本: {stats['impaired_steps']}",
            f"- LOS 链路总数: {stats['los_links']}",
            f"- 全样本最低 OSNR: {stats['min_osnr_db']} dB"
            f"（均值 {stats['mean_min_osnr_db']} dB）",
            "",
            "## 真实校准（Phase 3）",
            ""
        ]
        if calibration_profile is not None:
            cal = calibration_profile.summary()
            if cal["fitted"]:
                lines += [
                    f"- 状态: 已从真实告警日志拟合（{cal['source_path']}，{cal['record_count']} 条）",
                    f"- 事件时间抖动 std: {cal['time_jitter_min']} 分钟",
                    f"- 平均清除时延: {cal['clear_delay_min']} 分钟",
                    f"- 加权场景数: {cal['weighted_scenarios']}",
                    f"- Top 真实告警: "
                    f"{', '.join(f'{n}({c})' for n, c in cal['top_alarms']) or '无'}",
                ]
            else:
                lines += [
                    "- 状态: 无真实数据，使用默认规则画像（已知偏差）",
                    f"- 事件时间抖动 std: {cal['time_jitter_min']} 分钟（默认）",
                    f"- 清除时延: {cal['clear_delay_min']} 分钟（默认）",
                ]
        else:
            lines.append("- 状态: 校准未启用")

        lines += [
            "",
            "## 已知偏差",
            ""
        ]
        lines += [f"- {bias}" for bias in KNOWN_BIASES]
        lines.append("")

        return "\n".join(lines)

    @staticmethod
    def _pct(part: int, total: int) -> str:
        """Format a percentage string."""
        return f"{(part / total * 100):.1f}%" if total else "0.0%"
