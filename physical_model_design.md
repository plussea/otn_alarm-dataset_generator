# 数字孪生物理模型设计说明书

- 文档版本：V1.0（设计稿）
- 日期：2026-09
- 关联文档：`twin_plan.md`（数字孪生总体方案）、`design_maunal.md`（系统设计说明书）

## 1. 编写目的与范围

数字孪生三要素为：**实时数据、物理模型、迭代进化**。本项目无法获得真实网管的实时遥测流，要素 1 暂不可行；要素 2（物理模型）与要素 3（迭代进化，依托已有真实故障告警数据做分布拟合与参数校准）是本轮要做好的部分。本文档定义故障仿真模型的物理模型设计，作为后续增量改造的依据。

### 1.1 逼真度目标（fidelity 定位）

本模型逼真的对象是**告警模式**，而非光学精度。评价标准是生成数据集在以下维度与真实告警数据分布一致：

- 告警共现结构（哪些告警一起出现）
- 严重度分布
- 传播链形态（AIS 向下游、BDI 向上游的覆盖范围与抑制关系）
- 时序形态（告警的拉起、抖动、恢复时间特征）

明确不做 GNPy 级别的非线性光学精确仿真（SRS/SPM/XPM 等），光学模型只保留足以支撑告警门限判决的链路预算与 OSNR 估算。

### 1.2 现状评估

当前代码已具备物理模型的骨架（P1–P8 改造后的状态）：

| 能力 | 位置 | 现状 |
|------|------|------|
| 链路预算与 OSNR | `core/physics.py` `OpticalPhysics.estimate_osnr_db` / `calculate_link_budget` | 每链路级功率/距离模型，OSNR = 58 + P_ch − NF − 10log₁₀N |
| 门限判决 | `config/config.py` `STATE_THRESHOLDS` + `get_thresholds()` | LOS −28 / 低功率 −25 / 高功率 −5 / OSNR hard 15 / warn 20，default 单档 |
| 状态计算 | `core/physical_twin.py` `PhysicalTwin.compute_state` | 扁平 dB delta 叠加（SCENARIO_IMPAIRMENTS → impairments → 链路状态），含 baseline 与跨门限劣化门控 |
| 告警推导 | `core/enhanced_propagator.py` `simulate_scenario` | 状态门控 + AIS/BDI 传播 + 抑制 |
| 校准雏形 | `generator/calibration.py` `fit_from_csv` | 从真实 CSV 拟合告警→场景分布，产出 CalibrationProfile |

当前模型与本文档目标的差距集中在五点：无通道级维度、无板卡级观测量、无方向感知、无时间维度、故障是扁平 delta 而非带级联的机制。第 3 章的五层设计即针对这五处差距。

## 2. 设计原则

1. **告警可观测对齐**：每一个状态变量都必须对应网管可上报的量（功率、OSNR、偏置电流、温度），不可观测的中间量不进入导出链路。
2. **告警从测量值涌现**：告警 = f（测量模型（真实状态（t)), 门限， 防抖），不允许 executor 按剧本直接拼告警序列。
3. **参数全部外置**：所有物理常数与机制参数集中于 config / 校准 profile，迭代进化回路只允许改参数、不改代码。
4. **增量落地**：在现有 `PhysicalTwin` 框架内逐层扩展，每层独立可用、独立可验证。

## 3. 五层设计

### 3.1 第 1 层：状态变量对标告警可观测量

**目标**：把状态空间从"每链路一个标量功率"扩展为与真实网管观测量同构的结构。

**(1) 通道级功率（per-channel）**

- 状态粒度从 per-link 扩展为 per-link × per-channel（40 波 DWDM，Ch1–Ch40，1528.77–1560.61 nm）。
- 通道功率 = 链路合波功率 + 确定性通道偏移：增益倾斜（gain tilt，随通道号线性/分段线性偏移）+ 每通道固定偏移（连接器/合分波器插损差异）。
- 价值：S07（泵浦失效/放大器增益跌落）在不同通道上表现不同——红蓝端通道跌落幅度不同，生成的告警集合呈现真实的通道选择性，而不是 40 个通道整齐划一。

**(2) 节点板卡级观测量**

- 在 `core/network_graph.py` 的 Board 对象上挂物理属性：激光器偏置电流、激光器温度、输出功率（发端板卡）；OA 增益、泵浦电流、泵浦温度（放大器板卡）。
- 使 6 级设备层次（Rack-Subrack-Slot-Board-Port-Layer/Channel）不再只是定位字符串，而是告警推导的物理锚点：板卡级故障（S02 激光器老化、S07 泵浦失效）作用在 Board 的属性上，告警从该 Board 的观测量越限推导。

**(3) 双方向建模**

- 链路拆分为 tx_fiber / rx_fiber 两个方向，方向状态独立（现实中断纤常只断单向）。
- AIS/BDI 从方向感知状态涌现：下行方向 LOS → 下游各节点 AIS，同时向上游回传 BDI——取代当前传播器里按"下游/上游集合"的近似规则。

### 3.2 第 2 层：故障→物理机制库

**目标**：用带参机制 + 时间轨迹取代扁平 dB delta（`SCENARIO_IMPAIRMENTS` 的当前形态）。

每个故障场景 = 一个机制 + 参数 + 时间轨迹。机制的关键是**级联**：

- **S07 泵浦失效（级联范例）**：某 OA 增益跌落 ΔG → 该 span 出纤功率降 ΔG → 下游 span 入纤功率逐级降低 → 各下游放大器输入功率下降 → 各段 OSNR 逐级恶化（OSNR 级联公式逐段计算，而非单段估算）。级联深度由拓扑与放大器间距自然决定，告警规模随拓扑变化——这正是真实故障的形态。
- **S02 激光器老化**：漂移轨迹（输出功率随时间缓慢下降，速率参数化），不是阶跃。告警在漂移越过门限时拉起，时间由漂移速率与初始裕量决定。
- **S01 光纤劣化**：衰减系数变化 + 可选插损事件（弯折/污损连接器），作用于指定 span 的指定方向。

机制库落地形态：`SCENARIO_IMPAIRMENTS` 中每个场景的 `kind` 从 `"delta"` 扩展为机制类型（`gain_cascade` / `drift` / `attenuation` / `none`），带机制参数；`PhysicalTwin.compute_state` 按机制类型分发计算，向后兼容现有 `delta` 类型。

### 3.3 第 3 层：时间维度 + 告警处理模型

**目标**：状态成为时间函数 state(t)，告警引入真实网管的防抖行为。

- 每个机制带时间轨迹：阶跃（断纤）、斜坡（老化漂移）、随机游走（缓慢温度漂移）三类基元。
- 告警处理模型：测量值 × 门限 × 迟滞（raise/clear 门限分离）× 防抖（soak time，持续越限 N 秒才拉起/清除）。
- 效果：intermittent（间歇性告警）与 recovery（告警恢复）从物理 + 处理模型自然涌现——功率在门限附近抖动即产生 intermittent 序列，取代 `generator/intervention_executor.py` 当前的剧本式拼接。

### 3.4 第 4 层：测量模型

**目标**：遥测值 ≠ 真实值，告警从测量值推导。

- 测量值 = 真实值 + 噪声（高斯，std 参数化）+ 量化（0.1 dB 步进）+ 缺测（按概率丢采样点）。
- 告警判决、门限比较、防抖全部作用在测量序列上。
- 价值：数据集出现真实网管的遥测毛刺与门限附近的判决抖动，且噪声 std 是迭代进化的可调参数。

### 3.5 第 5 层：迭代进化接口

**目标**：物理参数集中外置，进化回路闭环。

- 所有物理参数集中管理：衰减系数、放大器增益、NF、各级门限（`STATE_THRESHOLDS` 扩展为多档/多速率）、噪声 std、机制参数（ΔG、漂移速率、soak time）——全部进 `GeneratorConfig` 或校准 profile，代码内不留魔法数。
- 进化回路（依托已有真实告警数据）：

```
真实告警 CSV
  → generator/calibration.py 拟合分布（共现/严重度/链长/时序特征）
  → 调整校准 profile 中的物理参数
  → 重生成数据集
  → generator/dataset_card.py 分布对比（生成 vs 真实）
  → 再调参
```

- `calibration.py` 已有拟合雏形，本轮补齐"参数回注"与"对比报告"两端，使回路可实际运转。

## 4. 参数清单（外置项）

| 参数 | 现位置/去向 | 说明 |
|------|------------|------|
| 衰减系数 α、典型跨段长 | `FiberParameters` / config | 链路预算基础 |
| 放大器增益、噪声系数 NF | `AmplifierParameters` / config | OSNR 模型 |
| 告警门限组 | `config/config.py` `STATE_THRESHOLDS` | 扩展多速率档 |
| 通道偏移表（40 波） | 新增 config | 增益倾斜 + 每通道插损 |
| 板卡观测量额定值与告警限 | 新增 config | 偏置电流、温度、泵浦电流上下限 |
| 机制参数（ΔG、漂移速率等） | `SCENARIO_IMPAIRMENTS` 扩展 | 每场景一组 |
| 测量噪声 std、量化步进、缺测率 | 新增 config | 第 4 层 |
| 防抖 soak time、迟滞宽度 | 新增 config | 第 3 层 |

## 5. 与现有代码的映射

| 设计层 | 主要改动文件 | 改动性质 |
|--------|-------------|---------|
| 第 1 层 per-channel | `core/physical_twin.py`、`core/physics.py` | 状态结构扩展，向后兼容 |
| 第 1 层板卡量 | `core/network_graph.py`（Board 属性）、`physical_twin.py` | 新增字段 |
| 第 1 层双方向 | `physical_twin.py`（tx/rx 拆向）、`enhanced_propagator.py` | AIS/BDI 推导改写 |
| 第 2 层机制库 | `core/scenario_registry.py`、`physical_twin.py` | kind 分发，delta 兼容 |
| 第 3 层时间 | `physical_twin.py`（state(t)）、新增告警处理模块 | 新增 |
| 第 4 层测量 | `physical_twin.py` 输出端 | 新增 |
| 第 5 层进化 | `generator/calibration.py`、`dataset_card.py`、`config/config.py` | 补回路两端 |

## 6. 分阶段落地路线

1. **阶段 A（已实现，2026-09）**：per-channel 功率/OSNR + S07 级联跌落。已在现有 `PhysicalTwin` 框架内增量落地：
   - 通道模型：每链路 40 通道，确定性通道偏移（增益倾斜 + seeded 插损抖动），`channel_states()` / `channel_classification()` 提供 per-channel 视图；链路聚合状态不变，dossier 快照不膨胀
   - S07 改为 `gain_cascade` 机制：hop-1 关联链路功率+OSNR 双降（同 node_tx），hop-2..max_depth 链路 OSNR 单调递减（下游放大器恢复功率但恢复不了 OSNR），按 `cascade_osnr_decay` 逐跳衰减
   - 告警层通道选择性：S05/S07 的业务传播按服务所承载通道是否"新越限"逐服务门控（`_service_hit_by_channel`）
   - 验证：32 个 pytest 全过（新增 11 个 `tests/test_channel_cascade.py`），demo 退出码 0
   - 已知边界：demo 默认强度（intensity≈1）下通道偏移（±1.5 dB）不足以把基线推过门限，分布与阶段 A 前一致——通道选择性在靠近门限的基线/更高强度下才显形
2. **阶段 B（已实现，2026-09）**：双方向建模 + AIS/BDI 涌现式推导。
   - 链路状态拆为 per-direction（`directions: {forward, backward}`，各自 rx 功率/OSNR/status），聚合字段取较差方向（方向无关监控视角）；基线对称，损伤按方向落：断纤/衰减只作用 `target_edge` 方向的一根纤芯，node_tx 只作用"离开节点"的方向，级联惩罚只作用指向下游的方向
   - 告警涌现：主告警只落在接收端；对齐服务（流向与断纤方向一致）向下游 AIS、向上游回传 OCH_BDI（新告警类型，次要级）；反向服务走完好纤芯不受影响——反向服务零告警
   - S06（ALS 激光关断）category 由 link 改为 node（发射机故障物理上属节点），并纳入节点侧状态门控（S04/S05/S06/S07）
   - 验证：40 个 pytest 全过（新增 8 个 `tests/test_directional_bdi.py`），demo 新鲜产物中 OCH_BDI 52 条、AIS/BDI 比例合理
   - 已知边界：基线两方向对称（未加 per-strand 插损差异）；模板重放路径（无 twin）保持旧行为不产生 BDI
3. **阶段 C（已实现，2026-09）**：时间维度 + 告警处理模型（soak/迟滞），intermittent/recovery 涌现。
   - 轨迹基元（`PhysicalTwin.compute_state_series`）：step（onset/clear_min）、ramp（线性斜坡）、random_walk（均值回归抖动，intermittent 用）三种；轨迹缩放有效强度并叠加对称抖动（`extra_db`）
   - 告警处理模型（`core/alarm_processing.py`）：margin（rx/OSNR 距门限的最小余量）× 迟滞（clear 需 margin > hysteresis_db）× 防抖（raise/clear soak time），输出 raise/clear 事件；事件时间回溯到越限/恢复起点（符合网管定龄惯例）
   - executor 涌现式生命周期：intermittent = 随机游走轨迹，recovery = 带修复时刻的阶跃轨迹；告警集合在**首次 raise 时刻的状态**上重新推导（均值状态可能无症状而抖动下越过门限）；无非物理可观测量时（S08/S09/S11–S20）回退剧本式展开
   - 验证：52 个 pytest 全过（新增 12 个 `tests/test_time_trajectory.py`）；demo 中物理 recovery 步骤 clear 时间 = 修复时刻 + 防抖确认（2.02 raise → 32.02 clear），非物理 S12 保持剧本 fallback
   - 已知边界：抖动为均值回归白噪声（非真随机游走）；传播树不随时间重算（每个周期的告警集合取首次 raise 时刻的快照）
4. **阶段 D（已实现，2026-09）**：测量模型。
   - 测量函数（`PhysicalTwin._measure_value`）：真值 + 高斯读出噪声（std 0.3 dB）+ 量化（0.1 dB 步进），独立 seeded 流（`seed*7919+13`）保证可复现
   - 判决点全部切到测量值：`extract_context` 的门限 checks、per-channel 分类、`representative_margin_db`（阶段 C 序列）、propagator 的 evidence（`measured` 字段即网管可见读数）
   - 缺测：阶段 C 序列按 `measurement_missing_prob`（2%）丢采样点，丢点期间的状态变化不可见
   - 真值保留：dossier `physical_state` 快照仍存真值（高价值训练标注），测量值只出现在判决链路与 evidence 中
   - 验证：59 个 pytest 全过（新增 7 个 `tests/test_measurement_model.py`）；std=0 时退化为纯量化，向后兼容
   - 已知边界：单发路径不模拟缺测（单次轮询总有读数）；缺测只作用序列路径；噪声逐次抽取，同一状态的两次轮询读数不同（符合真实语义）
5. **阶段 E（贯穿，下一步）**：迭代进化回路运转——每完成一个阶段，跑一次"拟合→调参→重生成→对比"，用真实数据验证该阶段的分布改善。

每阶段独立可验证：21 项现有测试全过 + demo 退出码 0 + 该阶段对应的分布指标改善。

## 7. 明确不做

- GNPy 级非线性光学仿真（SRS/SPM/XPM 精确求解）。
- 实时数据接入（要素 1）：无真实遥测流，不在本期范围。
- 电控层/协议层故障（S11–S20）的物理机制深化：本期聚焦光层（S01–S10），协议层维持现有规则式传播。
