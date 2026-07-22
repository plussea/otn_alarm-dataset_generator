# 重构变更说明（Phase 1–3 + 前端统一）

> 日期：2026-07-21
> 范围：依据 `prd.md`（四层数据工厂方案）完成的三阶段重构，以及随后的 Web 前端统一改造。
> 前置备份：重构前状态已提交为 `06cec9f`。

## 总览

| 阶段 | 主题 | 状态 |
| --- | --- | --- |
| Phase 1 | 真值优先（dossier 案卷 + 传播/根因/评测真值字段） | ✅ 完成 |
| Phase 2 | 因果干预（声明式干预计划 + 四种长尾模式） | ✅ 完成 |
| Phase 3 | 物理孪生与真实校准（故障→状态→告警 + 分布拟合） | ✅ 完成 |
| 前端 | 统一引擎、干预计划注入、结果分 Tab 展示 | ✅ 完成 |

---

## Phase 1 — 真值优先

目标：保留 5 列 CSV 兼容入口，补齐可评测的真值数据对象。

**新增文件**

- `generator/truth_builder.py` — 组装五组真值字段（样本标识 / 根因 / 传播 / 业务影响 / 评测）
- `generator/dossier_exporter.py` — 每 Episode 导出 `dossier_ep{N}.json` 真值案卷
- `generator/benchmark_exporter.py` — 导出 `benchmark.parquet` 离线实验视图（每 Step 一行 + train/val/test 划分 + 难度分层）
- `generator/dataset_card.py` — 导出 `dataset_card.md` 数据治理报告（覆盖、分布、长尾比例、已知偏差）

**修改**

- `core/enhanced_propagator.py` / `core/service_manager.py`：事件增加 `event_id` / `chain_id` / `parent_alarm_id`；内置 `hash()` 换成 `zlib.crc32` 稳定哈希（修复跨进程不可复现）
- `core/simulation_engine.py`：`SimulationResult` 记录真实注入点 `target_node` / `target_edge`
- `generator/data_collector.py`：透传真值字段，CSV 仍保持 5 列不变
- `main_generator.py`：派生种子（episode_seed = seed + episode_idx，step_seed = episode_seed × 1000 + step_idx）
- `config/config.py`：新增 dossier/benchmark/dataset_card 文件名与评测阈值配置

**验证**：同种子连跑两次 dossier 逐字节一致；parquet 可读；core CLI 回归通过。

## Phase 2 — 因果干预

目标：类 Chaos Mesh 的声明式干预，系统化产出长尾样本。

**新增文件**

- `core/causal_graph.py` — device / link / service 因果 DAG 骨架
- `generator/intervention_sampler.py` — `Intervention` / `InterventionPlan` + 计划采样器
- `generator/intervention_executor.py` — 干预计划执行器，合成长尾事件流

**长尾模式**（按 `long_tail_ratio` 默认 0.2 注入）

- `multi_fault`：2–3 个并发故障（间隔 10 分钟），多根因（primary / secondary）
- `intermittent`：同一故障振荡 2–3 个周期（周期 30 分钟，15 分钟后 clear），产生 `duplicate` / `clear` 事件
- `masked`：同一注入点先后两个故障（后者延迟 20 分钟、强度更高，遮蔽前者）
- `recovery`：故障告警 30 分钟后补发 `clear` 恢复事件

**修改**

- `core/enhanced_propagator.py`：`EnhancedAlarmEvent` 增加 `event_kind`（raise / clear / duplicate）与 `occur_offset_min`
- `generator/truth_builder.py`：多根因 `root_causes`、事件级时间偏移（`shift_step_time`）、长尾模式提升难度
- `generator/benchmark_exporter.py`：新增 `pattern_mode` / `cycles` / `root_count` / `clear_count` / `secondary_truths` 列
- `generator/dataset_card.py`：长尾模式分布统计
- `main_generator.py`：step 循环改为干预计划驱动；CSV 仅写非 clear 事件
- `config/config.py`：`long_tail_ratio` / `long_tail_modes` / `max_concurrent_faults` / `intermittent_max_cycles`

## Phase 3 — 物理孪生与真实校准

目标：把"故障→告警"升级为"故障→状态→告警"，并对齐真实分布。

**新增文件**

- `core/physical_twin.py` — `PhysicalTwin`：确定性链路长度 / 跨段 / 放大器布局（episode 种子），基线功率走 `physics.py` 链路预算，OSNR 用标准经验公式（单放大器 58 + P_ch − NF，N 级按 10·log10(N) 劣化；原 `physics.py` 的 OSNR 公式量纲错误，已绕开未改旧代码）；物理层场景（S01 断纤 / S02 高衰耗 / S03 过载 / S05 老化 / S06 ALS / S07 泵浦）映射为链路损耗 / 中断或节点发光偏移并重算状态
- `generator/calibration.py` — 类 CausalTime 校准：从历史告警 CSV 拟合告警名频率、严重度分布、到达间隔抖动、清除时延、共现对与场景权重；无真实数据时回退默认画像并标记 `fitted=False`

**修改**

- `generator/intervention_executor.py`：叠加校准抖动、恢复清除时延取拟合值，返回 `physical_state`
- `generator/intervention_sampler.py`：支持校准加权场景采样
- `generator/truth_builder.py`：dossier 含 `physical_state` 快照
- `generator/benchmark_exporter.py`：新增 `min_osnr_db` / `min_rx_power_dbm` / `impaired_link_count` / `los_link_count`；修复 `_assign_split` 用进程随机 `hash()` 导致划分不可复现的 bug（改 `zlib.crc32`）
- `generator/dataset_card.py`：新增"物理孪生状态""真实校准"章节，更新已知偏差
- `main_generator.py` / `config/config.py`：接线与 Phase 3 配置项

**验证**：20/20 步含物理状态快照，S01/S06 正确产生 LOS；拟合路径用 500 条合成历史告警验证（清除时延拟合 45.2 ≈ 真值 45）；同种子 dossier 与 parquet 均逐字节一致。

## 前端统一改造

目标：Web 界面与数据集生成器共用同一引擎，界面暴露 Phase 2/3 能力。

**删除**

- `otn_advanced_sim.py` 内约 890 行 legacy 引擎（文件内自带的 Node / Link / Alarm / FaultScenario / OTNSimulationEngine）
- `core/frontend_integration.py`（死代码，`main()` 从不调用）
- `core/alarm_adapter.py`（legacy 告警过渡层，不再需要）

**重写 `run_auto_mode()`**（`otn_advanced_sim.py` 1649 → 844 行）

- 侧栏三步向导（① 拓扑 ② 业务 ③ 故障注入）+ 步骤进度（⬜/✅）+ 种子输入（拓扑 / 业务 / 执行分别派生种子，同种子可复现）；已有拓扑时"生成拓扑"需勾选确认才清空业务告警
- 故障注入为干预计划式：故障对象（节点 / 链路分组）、场景、强度（0.5–2.0）、干预模式（normal / multi_fault / intermittent / masked / recovery），附加干预按种子确定性采样，复用 `execute_intervention_plan`
- 主区五个 Tab：拓扑与业务（根因 / 受影响节点与 LOS 链路上色）/ 告警事件（event_id、kind、传播层级）/ 传播链（chain_id 缩进树，标注根因 / 抑制 / 重复）/ 物理状态（最低 OSNR、接收功率、损伤映射、逐链路表）/ 导出（dossier JSON + 5 列 CSV）
- 全中文化，去掉"（原有）/（新增）"命名

**验证**：`py_compile` 通过；无头脚本走通"建拓扑→建业务→multi_fault 计划→执行→物理状态→dossier"全链路；`main_generator.py --demo` 回归 exit 0；Streamlit 启动无报错；pandas 2.0.3 下 Styler 自动回退 `applymap`。

## 产出物一览（`data/alarm_datasets/`）

| 文件 | 说明 |
| --- | --- |
| `alarm_ep{N}_step{M}.csv` | 模型输入视图，固定 5 列（仅非 clear 事件），格式与重构前兼容 |
| `dossier_ep{N}.json` | 真值案卷：根因（多根因）、传播链、业务影响、评测标签、物理状态快照 |
| `benchmark.parquet` | 离线实验视图：真值平铺 + 特征列 + 干预模式列 + 物理特征列 + 划分 + 难度 |
| `dataset_card.md` | 数据治理报告：覆盖、分布、长尾模式、物理状态、真实校准、已知偏差 |

## 遗留事项

- 接入真实 GNPy 库替换经验 OSNR 公式（当前为简化跨段级模型，已在 dataset_card 记录偏差）
- 保护倒换（protection_switch）仿真，当前恒为 false
- 拿到真实历史告警数据后执行完整分布校准（当前回退默认画像）
- 界面内数据集批量生成入口（当前生成能力仍为 CLI：`main_generator.py`）
