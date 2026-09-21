# 前端适配建议（对齐物理模型阶段 A–D 后端）

> 面向 `otn_advanced_sim.py`（Streamlit，818 行）+ `ui/` 四模块。
> 背景：后端已完成 twin_plan P1–P10 与物理模型阶段 A–D（见 `backend_changes.md`），但前端停留在改造前的形态——链路只有聚合值、告警没有方向和证据、人工模式没接物理层。以下按价值排序，每项标注改动点与工作量。

## 建议总览

| # | 建议 | 对应后端阶段 | 工作量 | 状态 |
|---|------|-------------|--------|------|
| 1 | 物理状态 Tab 展示双方向状态 | B | 小 | ✅ 已完成（2026-09-12） |
| 2 | 告警表补 fiber_direction + evidence | B / D | 小 | ✅ 已完成（2026-09-12） |
| 3 | 注入点静默替换补 warning | twin_plan 遗留 | 小 | ✅ 已完成（2026-09-12） |
| 4 | 传播链标注 BDI 方向 + emergent 标记 | B / C | 小 | 待实施 |
| 5 | 告警时间轴视图 | C | 中 | 待实施 |
| 6 | 人工网管模式接入物理后端 | A–D 全部 | 大 | 待定方向 |
| 7 | 通道级展开 | A | 小 | 待实施 |
| 8 | GeneratorConfig 模块级单例 | — | 极小 | 待实施 |

推荐批次：**第一批 1→2→3**（小改动，直接让 B/D 成果可见）；第二批 4、5；6 需先定方向；7、8 随手带上。

---

## 1. 物理状态 Tab：展示双方向状态

**问题**：`_render_physical_tab`（`otn_advanced_sim.py:305-316`）的逐链路表只显示聚合值（较差方向）。阶段 B 之后每条链路带 `directions: {forward, backward}` 各自的 rx_power_dbm / osnr_db / status / quality_level（`core/physical_twin.py:469`），断纤只断一根纤芯、损伤按方向落——这些在 UI 上完全不可见。

**方案**：逐链路表改为每链路两行（正向/反向），或保持单行 + expander 显示方向明细。列：方向、接收功率、OSNR、质量、状态。

## 2. 告警事件表：补 fiber_direction + evidence

**问题**：`_event_rows`（`otn_advanced_sim.py:77-95`）漏掉了事件上已有的两个字段：

- `fiber_direction`（`core/enhanced_propagator.py:41`）：OCH_BDI（上游回传）与 AIS（下游）在表里无法区分方向；
- `evidence`（`core/enhanced_propagator.py:569`）：结构化判决依据——"哪个测量值越过哪个门限"，`evidence.measured` 是网管可见读数，是阶段 D 测量模型最直接的展示窗口。

**方案**：表格加"方向"列；evidence 用 expander 或 hover 展示（测量值、门限、余量）。

## 3. 注入点静默替换补 warning（twin_plan 遗留 bug）

**问题**：故障注入向导（`otn_advanced_sim.py:467-496`）中，用户选的对象与场景 category 不匹配时，后端静默换成其他注入点，UI 无提示——用户会以为故障打在自己选的位置上。

**方案**：执行后对比 plan 目标与实际生效目标，不一致时 `st.warning("指定注入点与场景类别不匹配，已自动调整为 XXX")`。

## 4. 传播链 Tab：标注 BDI 方向 + emergent 标记

**问题**（`_render_chain_tab`，`otn_advanced_sim.py:251-276`）：

- BDI 逆着信号方向回传，链上应用 ←/→ 与下游 AIS 区分（数据已有 `fiber_direction`）；
- `pattern_meta.emergent` 布尔字段（阶段 C）未展示——intermittent/recovery 是"物理轨迹驱动涌现"还是"剧本式展开"，目前 caption（`:233-236`）只显示 mode。

**方案**：链条目按 `fiber_direction` 加方向符号；干预模式 caption 追加涌现/剧本标记。

## 5. 告警时间轴视图

**问题**：事件已有 `occur_offset_min`，但 intermittent 的振荡、recovery 的 raise→clear 时序只能靠表格脑补。另外 `_render_chain_tab` 过滤了 clear 事件（`:253`），恢复过程不可见。

**方案**：plotly 散点时间线——x = 时间偏移（分），y = 节点，颜色/符号 = raise / duplicate / clear，放在告警 Tab 或独立子区。中等工作量。

## 6. 人工网管模式接入物理后端（最大的坑，需先定方向）

**问题**：`run_manual_config_wizard`（`otn_advanced_sim.py:685-695`）走旧的 `engine.execute_simulation(SimulationRequest)` 路径：未构造 `PhysicalTwin`（`load_topology(ng, sm)` 未传 graph）、不走 `execute_intervention_plan`、无物理状态/传播链/dossier，只出 5 列 CSV。**A–D 全部成果在人工模式不可用。**

**两个方向**：

- **a) 全量对齐**：人工模式也构造 twin、走 intervention plan 路径，复用自动模式的展示组件。工作量大，但两模式能力一致。
- **b) 短期声明 + 排期**：UI 上注明"人工模式暂不含物理层仿真"，对齐作为单独任务。

## 7. 通道级展开（阶段 A 可见性，锦上添花）

**现状**：UI 持有 `state["twin"]`（`otn_advanced_sim.py:395`），可直接调 `twin.channel_states(link)` / `channel_classification(link)`。

**方案**：物理状态 Tab 的链路 expander 内展示 40 通道功率分布（plotly 条形图）与分类统计（los / low / high / osnr_hard / osnr_warn）。数据现成，纯展示工作。

## 8. GeneratorConfig 模块级单例

**问题**：`GeneratorConfig()` 在 `otn_advanced_sim.py:340`、`:491`、`:758` 多处临时构造。

**方案**：模块级 `CONFIG = GeneratorConfig()` 复用。顺手项。

---

## 暂不暴露给 UI 的后端参数

以下保持代码默认值即可，不进侧边栏，避免控制台膨胀：

- 测量模型参数（噪声 std / 量化步进 / 缺测率）
- 告警处理参数（soak / 迟滞）
- 轨迹参数（采样间隔 / 游走 std）
- 通道参数（通道数 / 增益倾斜 / 插损抖动）

如后续需要调参实验，再加"高级物理参数"expander 统一收纳。
