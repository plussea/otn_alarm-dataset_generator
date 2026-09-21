# 后端变更总结（twin_plan P1–P10 + 物理模型阶段 A–D）

> 记录 2026-09 完成的两阶段后端改造。详细设计见 `twin_plan.md` 与 `physical_model_design.md`（第 6 节为分阶段实施状态）。
> 验证基线：**59 个 pytest 全过，demo（`uv run python main_generator.py --demo`）退出码 0**。

## 第一阶段：twin_plan —— fault → state → alarm 因果链（P1–P10）

核心目标：让物理孪生进入因果路径，告警由"状态越限"推导，而非剧本直出。

- **阈值表**：`config/config.py` 新增 `STATE_THRESHOLDS`，状态→告警的门限单一事实源。
- **场景注册表**：`core/scenario_registry.py` 成为场景元数据（category、主/衍生告警、根因）的唯一权威，propagator / sampler / UI 共用。
- **状态驱动推导**：`core/enhanced_propagator.py` 新增状态门控入口，S01–S10 光层告警由链路/节点状态越限触发。
- **流程重排**：`generator/intervention_executor.py` 按 干预→物理状态→状态驱动告警→传播 的顺序执行。
- **rng 注入**：全链路显式传入 seeded rng，同种子可复现；消除全局 reseed。
- **CSV 单一序列化来源**：5 列 CSV 从 dossier 告警条目派生（`generator/alarm_exporter.build_csv_rows`），UI 与批量生成器共用。
- **死代码清理**：`core/physics.py` 坏模型清理，未用路径删除。
- **已知遗留**：用户指定的注入点与场景 category 不匹配时被静默替换，无任何提示（待前端补 warning）。

## 第二阶段：物理模型五层之 A–D（阶段 E 未做）

### 阶段 A：通道级模型 + S07 级联跌落

- 每链路 40 通道，确定性通道偏移：增益倾斜 ±1 dB + seeded 插损抖动 ±0.5 dB。
- `PhysicalTwin.channel_states()` / `channel_classification()`（`core/physical_twin.py:141` / `:168`）提供 per-channel 视图；链路聚合状态与 dossier 快照不变。
- S07 改 `gain_cascade` 机制：hop-1 关联链路功率+OSNR 双降；hop-2..max_depth 只降 OSNR（下游放大器能恢复功率、恢复不了 OSNR），按 `cascade_osnr_decay` 0.6 逐跳衰减。
- 告警层通道选择性：S05/S07 按服务承载通道是否"新越限"逐服务门控（propagator `_service_hit_by_channel`）。
- 配置项：`twin_channel_count` / `gain_tilt_db` / `channel_variation_db` / `cascade_*`。
- 已知边界：默认强度下通道偏移不足以推过门限，通道选择性在靠近门限的基线或高强度下才显形。

### 阶段 B：双方向建模 + AIS/BDI 涌现

- 链路状态拆为 per-direction：`directions: {forward, backward}`，各含 rx_power_dbm / osnr_db / status / quality_level（`core/physical_twin.py:469`）；聚合字段取较差方向（方向无关监控视角）。
- 损伤按方向落：断纤/衰减只作用 `target_edge` 方向的一根纤芯；node_tx 只作用"离开节点"的方向；级联惩罚只作用指向下游的方向。
- 告警涌现：主告警只落在接收端；对齐服务向下游 AIS、向上游回传 **OCH_BDI**（新告警类型，code 5917，次要级，已入 scenario_registry）；反向服务走完好纤芯零告警。
- S06（ALS 激光关断）category 由 link 改 node（发射机故障物理上属节点），纳入节点侧状态门控（S04–S07）。
- 告警事件新增 `fiber_direction` 字段（`core/enhanced_propagator.py:41`）。
- 已知边界：基线两方向对称；模板重放路径（无 twin）保持旧行为不产生 BDI。

### 阶段 C：时间维度 + 告警处理模型

- **轨迹基元**（`PhysicalTwin.compute_state_series`，返回 `(states, effective_series)`）：step（onset/clear_min）、ramp（线性斜坡）、random_walk（均值回归抖动，intermittent 用）；轨迹缩放有效强度并叠加对称抖动 `extra_db`。
- **告警处理模型**（`core/alarm_processing.py`，`apply_alarm_processing`）：margin × 迟滞（clear 需 margin > `alarm_hysteresis_db`）× 防抖（`alarm_raise_soak_min` / `alarm_clear_soak_min`），输出 raise/clear 事件；事件时间回溯到越限/恢复起点（网管定龄惯例）。
- **涌现式生命周期**（executor `_emergent_lifecycle`）：intermittent = 随机游走轨迹；recovery = 带修复时刻的阶跃轨迹；告警集合在首次 raise 时刻的状态上重新推导；无可观测量时（S08/S09/S11–S20）回退剧本式。`pattern_meta` 新增 `emergent` 布尔字段。
- 配置项：`trajectory_sample_interval_min` / `intermittent_walk_std_db` 等。
- 已知边界：抖动为均值回归白噪声；传播树不随时间重算（每周期取首次 raise 时刻快照）。

### 阶段 D：测量模型

- **测量函数**（`PhysicalTwin._measure_value`，`core/physical_twin.py:116`）：真值 + 高斯读出噪声（std 0.3 dB）+ 量化（0.1 dB 步进），独立 seeded 流（`seed*7919+13`）保证可复现。
- **判决点全部切到测量值**：`extract_context` 门限 checks（context link 带 `rx_power_meas_dbm` / `osnr_meas_dbm`）、per-channel 分类、`representative_margin_db`、propagator 的 evidence（`evidence.measured` 即网管可见读数）。
- **缺测**：阶段 C 序列按 `measurement_missing_prob`（2%）丢采样点。
- **真值保留**：dossier `physical_state` 快照仍存真值（训练标注），测量值只出现在判决链路与 evidence。
- 配置项：`measurement_noise_std_db` / `measurement_quantum_db` / `measurement_missing_prob`。
- 已知边界：单发路径不模拟缺测；同一状态两次轮询读数不同（符合真实语义）。

## 测试结构

- `tests/test_channel_cascade.py`（11 个，阶段 A）
- `tests/test_directional_bdi.py`（8 个，阶段 B）
- `tests/test_time_trajectory.py`（12 个，阶段 C）
- `tests/test_measurement_model.py`（7 个，阶段 D）
- 加上 twin_plan 阶段的首批测试，合计 59 个。

## 未做事项

- **阶段 E（迭代进化回路）**：拟合→调参→重生成→对比，用真实故障告警数据验证分布改善。依赖真实数据可用性，尚未启动。
- **前端适配**：后端新字段（directions / fiber_direction / evidence / emergent 等）在 UI 上大多不可见，见 `frontend_adaptation_proposals.md`。
- 注入点静默替换缺提示（twin_plan 遗留）。
