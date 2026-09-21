# 候选 5 实施方案：物理孪生进入因果路径（fault → state → alarm）

> 本文档整理自架构评审后的设计讨论，是候选 5（Physical Twin 进入因果路径）的已定稿实施方案。
> 主对话读取本文档后可直接按"实施顺序"开工，无需重新讨论设计决策。

## 实施状态（2026-09 更新）

**候选 5 本体及其他候选已全部落地**（P1–P10 完成，21 个 pytest 全过，demo 退出码 0）：

- [x] config 阈值表 `STATE_THRESHOLDS` + `get_thresholds()`（default 档，结构预留分档）
- [x] `SCENARIO_IMPAIRMENTS` 覆盖 S01–S10（S08/S09 为 `kind: none` 逻辑检测类），状态门控场景 8 个（S01–S07、S10）
- [x] 状态驱动传播：实现形态为 `simulate_scenario(..., physical_context=...)` 门控（等价于本文档的 `propagate_from_state` 设计），AIS/BDI 传播逻辑未动
- [x] `alarm_log` 写入修复；抑制规则移到传播后、按同节点/同故障边匹配
- [x] `physics.py` 坏 OSNR 模型删除，`estimate_osnr_db` 为唯一权威
- [x] dossier `evidence` 推导链 + 模板对照校验 `validation_warnings`
- [x] 其他候选 1/2/3/4/6/7/8：引擎 `load_topology` 收敛、`core/scenario_registry.py` 单一事实源、CSV 从 dossier entries 派生（AlarmRecord 层删除）、`random.Random` 注入（seed 链可复现）、真值组装归位 `truth_builder`、死代码清理（graph_viz/causal_graph/OTNSimulationCLI/一次性脚本/pyvis/sys.path 手术）、pytest 测试基线（21 用例）
- [x] 顺带 bug 之 2、3：scenario_id 错标、alarm_exporter 扁平位置索引——随 CSV 派生自 dossier entries 的改造一并消失
- [ ] 顺带 bug 之 1（遗留）：用户指定的故障注入点被静默替换（场景类别不匹配时另选，UI 不提示）
- [ ] 按速率分档阈值：结构上已预留，仍未启用

后续方向见 `physical_model_design.md`（数字孪生物理模型五层设计：通道级状态、故障机制库、时间维度、测量模型、迭代进化回路）。

## 背景与目标

### 现状问题

- 架构叙事是 "fault → state → alarm"，实现却是 fault → (alarm ∥ state) 两条平行线：
  `generator/intervention_executor.py`（约 :61-107）先跑 engine 按场景模板产告警，再独立调用
  `core/physical_twin.py` 计算链路状态，两者互不交互。twin 判链路 LOS，propagator 照样按模板发告警。
- `core/physics.py` 的 `calculate_osnr`（约 :52-98）数学上是坏的：对典型 100km 链路算出负值再被
  clamp 成 0；`PhysicalTwin._compute_osnr`（约 :71-86）因此另写了 "58 + P_ch − NF − 10·log10(N)"
  经验公式。两套 OSNR 模型并存，没有权威。
- `SCENARIO_IMPAIRMENTS`（physical_twin.py 约 :31-38）只覆盖 S01/S02/S03/S05/S06/S07 六个物理场景。

### 目标

1. twin 成为物理状态的唯一权威，物理场景（S01–S10）的根因告警从 twin 状态按阈值推导，
   传播层复用现有 AIS/BDI 逻辑。
2. dossier 记录"哪个状态量越了哪个门限触发了哪个告警"的推导链（高价值训练标注）。
3. 顺带修复 alarm_log 从不写入、suppression 死逻辑两个实 bug。
4. 项目叙事升级为"OTN 数字孪生告警数据集生成器"。

## 已拍板的决策

### 阈值方案（已确认）

- config 里统一一套 `default` 档工程默认值，结构上预留按速率分档，但**本次不做分档**
  （twin 目前没有速率概念，分档需要给链路加速率属性，属于夹带需求，留到后续）。
- propagator 经 `get_thresholds(rate=None)` 查询，缺省回退 `default` 档；将来加档只改查询键。

config 形态：

```python
# config/config.py
state_thresholds = {
    "default": {
        "rx_power_los_dbm": -28.0,      # 低于此值 → LOS（信号丢失）
        "rx_power_low_dbm": -25.0,      # LOS 与此值之间 → IN_PWR_LOW
        "osnr_hard_db": 15.0,           # 低于此值 → 信号不可解
        "osnr_warn_db": 20.0,           # 硬门限与此值之间 → 劣化告警
        "tx_power_min_dbm": -5.0,       # 激光器低功率门限
        "amp_gain_loss_warn_db": 3.0,   # 放大器增益跌落告警门限
    },
    # 将来： "10G": {...}, "100G": {...}
}
```

### 状态 → 告警 阈值映射表（草案，实现时对齐现有场景语义）

| 状态条件 | 触发告警 | 对应场景 | 级别 |
|---|---|---|---|
| rx_power ≤ rx_power_los_dbm 或链路切断 | OTS_LOS（及 OMS/OCh 层衍生） | S01 光纤切断、S03 | 紧急 |
| rx_power_los_dbm < rx_power ≤ rx_power_low_dbm | IN_PWR_LOW / 光功率过低 | S02 光功率过低 | 重要 |
| osnr ≤ osnr_hard_db | OCh_LOS_P 级（信号不可解） | S05/S06 重度劣化 | 紧急 |
| osnr_hard_db < osnr ≤ osnr_warn_db | OSNR_WARNING / 劣化告警 | S05 色散、S06 PMD | 次要 |
| 放大器增益失效 → 下游 span 功率级联跌落 | 放大器告警 + 下游功率越限 | S07 | 重要 |
| tx_power ≤ tx_power_min_dbm | 激光器告警 | S04/S08 类 | 重要 |

- "劣化不中断"场景（S02/S05/S06）用 warning → major → critical 三级阈值，不用二元判断。
- `fault_intensity`（干预强度）映射为损伤深度的缩放因子：强度越大状态跌得越深、告警越重。

## 模块改动清单

### 1. `config/config.py` — 阈值表（纯新增，不改行为）

按上面的 `state_thresholds` 结构新增。

### 2. `core/physical_twin.py` — 成为状态唯一权威

- 补齐 `SCENARIO_IMPAIRMENTS`，覆盖 S04/S08–S10，使全部 10 个物理场景都有损伤映射。
- 新增公开查询接口 `link_state(link_id) -> LinkState`（dataclass：
  `rx_power_dbm / osnr_db / quality / is_cut / degradation_level`），把散落在 dict 里的状态
  收敛成类型化出口。这是给 propagator 用的 seam。
- `fault_intensity` → 损伤深度（衰减增量、OSNR 跌落量）的缩放逻辑放在这里。

### 3. `core/enhanced_propagator.py` — 新增状态驱动入口

- 新增 `propagate_from_state(scenario, target, twin)`：
  - 物理场景（S01–S10）：查 twin 状态 → 按阈值表推导根因告警 → **复用现有 AIS/BDI
    下游/上游传播方法**（传播逻辑不动，这是现有代码最有价值的部分）。
  - S11–S20：走原有模板路径，但从同一入口进，内部分流。
- 顺手修复（同文件内）：
  - 告警生成后写入 `alarm_log`（现在 `get_alarm_statistics()` / `export_alarm_log()` 恒零）。
  - 抑制规则移到全部告警（主 + 衍生）生成完之后执行（现在抑制检查时衍生告警还没生成，
    `suppressed_by` 恒为 None，是死逻辑）。
- 时间语义统一：事件时间以 `step_time + occur_offset_min` 为准；`time.time()` 墙钟只留
  导出层或移除。

### 4. `generator/intervention_executor.py` — 流程重排

```
apply intervention → twin.compute_state（含损伤）
→ propagator.propagate_from_state（读状态产告警）
→ events → dossier
```

dossier 的 `physical_state` 快照新增推导链，每个根因告警记录证据，例如：

```json
{"alarm": "OTS_LOS", "evidence": {"rx_power_dbm": -31.2, "threshold": -28.0}}
```

### 5. `core/physics.py` — 清理坏模型

- `calculate_osnr`（约 :52-98）标记废弃或删除，全仓库统一走 twin 的
  "58 + P_ch − NF − 10·log10(N)"。
- `FiberParameters` / `AmplifierParameters` 数据类保留，作为参数库。

## 兼容性保障

- 老场景定义（各场景期望告警清单）保留，新增校验函数：状态推导结果 vs 期望清单对照，
  不一致时记 warning 进 dossier。
- 这张对照表同时作为回归测试的 golden 数据。

## 测试（本仓库第一批 pytest）

- `test_state_thresholds.py`：seeded twin 喂边界值（门限 ±0.1dB），验证推导边界行为。
- `test_propagate_from_state.py`：S01–S10 每场景一个 golden 用例，断言告警集合与期望清单
  一致；S11–S20 断言仍走模板路径。
- `test_executor_order.py`：验证 twin state 先于告警生成，且干预强度单调影响告警严重度。

## 实施顺序

1. config 阈值表 + `LinkState` 查询接口（纯新增，不改行为）
2. `propagate_from_state` + executor 重排（核心改动）
3. alarm_log / suppression 修复
4. physics.py 清理
5. 测试补齐
6. 跑 `python main_generator.py --demo` 全流程验证，对比新旧 CSV 分布确认无意外漂移

## 明确不做（边界）

- S11–S20 协议场景的模板逻辑不动
- AIS/BDI 传播规则不动
- CSV 严格 5 列格式不动
- 按速率分档阈值不做（只在结构上留接口）

## 其他候选（本次不做，记录在案）

架构评审还识别出以下候选，按建议顺序为 4→1→2→3，候选 5 完成后视情况继续：

1. **引擎装配收敛**：两个入口手工重接引擎 4 个内部字段，漏一行静默退化；
   收敛为 `engine.load_topology(ng, sm)`。
2. **场景知识单一注册表**：新增场景要改 4 文件 5 处（propagator 定义与两处 if/elif 分类、
   physical_twin 损伤映射、scenario_sampler 列表），应收进单一 registry。
3. **告警事件中间表示收敛**：同一事件 4 种表示（EnhancedAlarmEvent / AlarmRecord /
   dossier dict / CSV 行），AlarmRecord 层可删，CSV 由 dossier 表示派生。
4. **随机性注入**：全局 `random` + 死 seed 参数，应注入 `random.Random`。
6. **真值组装职责归位**：真值分四次拼装跨 4 文件，chain_id 靠字符串手术改写。
7. **死代码清理**：`ui/graph_viz.py`（480 行腐坏死代码，import 即 NameError，连带 pyvis 依赖）、
   `core/causal_graph.py`（整模块无实例化点）、`OTNSimulationCLI`、`export_full_dataset`、
   `fix_sankey_color.py`、`analyze_true_data.py`、15 处 `sys.path` 手术。
8. **测试基线**：全项目零测试，16 个 `__main__` 冒烟块代用。

顺带发现的其他实 bug（候选 5 不覆盖，后续处理）：

- 用户指定的故障注入点被静默替换（场景类别不匹配时 `random.choice` 另选，UI 不提示）。
- multi_fault 模式下 secondary root 的事件在 CSV 里 `scenario_id` 被错标成 primary 的
  （main_generator.py 约 :206）。
- `alarm_exporter.py:95` 的扁平位置索引假设 episode×step 稠密网格，episode 级跳过会导致错位。
