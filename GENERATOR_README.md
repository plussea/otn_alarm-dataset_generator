# OTN 告警样本自动化生成模块

基于现有 OTN 故障仿真系统的告警样本自动化生成器，用于生成模型训练所需的告警数据集。

## 文件结构

```
otn_sim_pro/
├── config/
│   ├── __init__.py
│   └── config.py              # 配置文件
├── generator/
│   ├── __init__.py
│   ├── topology_generator.py  # 拓扑生成器
│   ├── time_generator.py      # 时间生成器
│   ├── location_generator.py  # 定位信息生成器
│   ├── scenario_sampler.py    # 故障场景采样器
│   ├── intervention_sampler.py  # 声明式干预计划采样器（Phase 2）
│   ├── intervention_executor.py # 干预计划执行器（长尾模式，Phase 2）
│   ├── calibration.py         # 真实数据校准（分布拟合，Phase 3）
│   ├── data_collector.py      # 数据收集器
│   ├── alarm_exporter.py      # 告警数据导出器
│   ├── truth_builder.py       # 真值字段组装（五组字段）
│   ├── dossier_exporter.py    # 事件案卷导出器（dossier.json）
│   ├── benchmark_exporter.py  # 离线实验视图导出器（benchmark.parquet）
│   └── dataset_card.py        # 数据治理报告生成器（dataset_card.md）
├── main_generator.py           # 主入口程序
├── data/                       # 输出目录
│   ├── topology/               # 拓扑 JSON 文件
│   └── alarm_datasets/         # 告警 CSV / 案卷 / benchmark / 数据卡
└── GENERATOR_README.md         # 本文件
```

## 使用方法

### Demo 模式（快速测试）

生成 2 个 Episode，每个 Episode 包含 10 个 Step（共 20 个 CSV 文件）：

```bash
python main_generator.py --demo
```

### 完整模式

生成 50 个 Episode，每个 Episode 包含 100 个 Step：

```bash
python main_generator.py
```

### 自定义参数

```bash
python main_generator.py --episodes 10 --steps 20 --seed 42
```

## 配置说明

修改 [config/config.py](config/config.py) 可调整以下配置：

- `episode_count`: Episode 数量（默认 50）
- `steps_per_episode`: 每个 Episode 的 Step 数（默认 100）
- `mesh_probability`: Mesh 拓扑概率（默认 0.9，即 90% Mesh，10% Ring）
- `node_count_range`: 节点数范围（默认 (10, 20)）
- `start_time_str`: 起始时间（默认 "2025/3/5 10:15"）
- `step_intervals`: Step 间隔选项（默认 [6, 12, 72] 小时）
- `long_tail_ratio`: 长尾干预模式比例（默认 0.2）
- `long_tail_modes`: 启用的长尾模式（默认 multi_fault / intermittent / masked / recovery）
- `max_concurrent_faults`: multi_fault 最大并发故障数（默认 3）
- `intermittent_max_cycles`: intermittent 最大振荡周期数（默认 3）
- `physical_twin_enabled`: 是否启用物理孪生（默认 True）
- `twin_link_length_range_km`: 链路光纤长度范围（默认 (40, 120) km）
- `twin_span_length_km`: 放大器跨段长度（默认 80 km）
- `calibration_enabled`: 是否启用真实校准（默认 True）
- `real_alarm_csv_path`: 历史告警日志路径（默认 true_data/查询告警日志.csv，缺失时回退默认画像）
- `default_time_jitter_min` / `default_clear_delay_min`: 无真实数据时的抖动/清除时延默认值

## 长尾干预模式（Phase 2）

每个 Step 由 `intervention_sampler.py` 采样一份声明式干预计划（类 Chaos Mesh），再由 `intervention_executor.py` 执行。除单故障 normal 模式外，按 `long_tail_ratio` 注入四种长尾模式：

- **multi_fault**：2–N 个并发故障，间隔 10 分钟，多根因（`root_causes` 含 primary/secondary 角色）
- **intermittent**：同一故障振荡 2–N 个周期（周期 30 分钟，15 分钟后 clear），产生 `duplicate` / `clear` 事件
- **masked**：同一注入点先后两个故障（后者延迟 20 分钟、强度更高，遮蔽前者）
- **recovery**：故障告警后 30 分钟补发 `clear` 恢复事件

事件级时间以 Step 内分钟偏移（`occur_offset_min`）建模。CSV 仅写入非 clear 事件（5 列格式不变）；`clear` / `duplicate` 与多根因只进 dossier 与 benchmark.parquet。因果图骨架见 `core/causal_graph.py`（device/link/service 节点 + 传播边）。

## 物理孪生与真实校准（Phase 3）

**物理孪生**（`core/physical_twin.py`）：把"故障→告警"升级为"故障→状态→告警"。每条链路按确定性种子分配光纤长度与跨段/放大器布局，基于 `core/physics.py` 计算基线状态（接收功率、OSNR、链路质量）；物理层场景（S01 断纤 / S02 高衰耗 / S03 功率过载 / S05 激光器老化 / S06 ALS / S07 泵浦离线）映射为链路损耗、链路中断或节点发光功率偏移，重算受损状态。OSNR 采用标准经验公式（单放大器 58 + P_ch − NF，N 级按 10·log10(N) 劣化）。每个 Step 的 dossier 含 `physical_state` 快照（逐链路状态 + 损伤记录 + 汇总），benchmark.parquet 增加 `min_osnr_db` / `min_rx_power_dbm` / `impaired_link_count` / `los_link_count` 特征列。

**真实校准**（`generator/calibration.py`，类 CausalTime 半合成）：从历史告警 CSV 拟合告警名频率、严重度分布、到达间隔抖动、清除时延与共现对，生成校准画像；有真实数据时，事件时间偏移叠加拟合抖动、恢复清除时延取拟合均值、场景按频率加权采样。无真实数据时回退默认画像（抖动 2 分钟、清除 30 分钟），并在 dataset_card 的"真实校准"章节与已知偏差中如实记录。

## 输出格式

### 拓扑 JSON 格式

```json
{
  "topology_id": "Topology_mesh15_1",
  "type": "MESH",
  "node_num": 15,
  "nodes": ["NE1", "NE2", ...],
  "edges": [["NE1","NE2"], ["NE2","NE3"], ...]
}
```

### 告警 CSV 格式（模型输入视图，兼容入口）

包含 5 个固定列：

| 字段 | 示例 |
|------|------|
| 告警级别 | 紧急 / 次要 / 重要 / 提示 |
| 告警名称 | OTS_LOS / ODU_SNCP_STA_INDI 等 |
| 设备 | NE3 / OA1 |
| 定位信息 | 0-subrack-12-K1UNQ2-1(IN1/OUT1)-OCh:1-ODU2:1 |
| 最近发生时间 | 2025/03/05 16:15 |

> CSV 仅为模型输入视图；根因、传播链等真值请使用 dossier.json 与 benchmark.parquet。

### 真值案卷 dossier_ep{N}.json（GROUND TRUTH 主对象）

每个 Episode 一个案卷文件，包含拓扑引用、业务快照与每个 Step 的五组真值字段：

- **样本标识**：`episode_id` / `trace_id` / `random_seed`（同种子可完整复现）
- **根因标签**：`root_cause_id` / `root_causes`（多根因，含角色）/ `fault_object` / `fault_intensity` / `pattern`（干预模式）
- **传播标签**：每条告警的 `chain_id` / `parent_alarm_id` / `is_suppressed` / `propagation_level`
- **业务影响**：`affected_service_ids` / `protection_switch` / `impact_level`
- **评测标签**：`top1_truth` / `false_root_candidates` / `difficulty_level`

### 离线实验视图 benchmark.parquet

每个 Step 一行：五组真值字段平铺 + 特征列（alarm_count、clear_count、严重度计数、max_propagation_level、suppressed_count、chain_count 等）+ 干预模式列（pattern_mode、cycles、root_count、secondary_truths）+ `split`（train/val/test ≈ 8:1:1）+ `difficulty_level`。读取需要 pyarrow。

### 数据治理报告 dataset_card.md

每次生成自动输出：场景覆盖（S01–S20）、严重度分布、传播链长度分布、长尾比例、难度分层与已知偏差记录。

## 生成的示例文件

Demo 模式运行后将生成：

- `data/topology/Topology_mesh10_1.json` - 第 1 个 Episode 的拓扑
- `data/topology/Topology_mesh13_1.json` - 第 2 个 Episode 的拓扑
- `data/alarm_datasets/alarm_ep1_step1.csv` - 第 1 个 Episode 第 1 个 Step 的告警
- `data/alarm_datasets/alarm_ep1_step10.csv` - 第 1 个 Episode 第 10 个 Step 的告警
- `data/alarm_datasets/alarm_ep2_step1.csv` - 第 2 个 Episode 第 1 个 Step 的告警
- ... 共 20 个 CSV 文件
- `data/alarm_datasets/dossier_ep1.json` / `dossier_ep2.json` - 每个 Episode 的真值案卷
- `data/alarm_datasets/benchmark.parquet` - 离线实验视图（20 行）
- `data/alarm_datasets/dataset_card.md` - 数据治理报告
- `data/alarm_datasets/summary_statistics.csv` - 统计摘要

## 核心模块说明

1. **[main_generator.py](main_generator.py)**: 主入口程序，协调所有生成器
2. **[generator/topology_generator.py](generator/topology_generator.py)**: 创建并保存拓扑
3. **[generator/time_generator.py](generator/time_generator.py)**: 生成时间序列
4. **[generator/location_generator.py](generator/location_generator.py)**: 生成设备定位信息
5. **[generator/scenario_sampler.py](generator/scenario_sampler.py)**: 采样故障场景和注入位置
6. **[generator/intervention_sampler.py](generator/intervention_sampler.py)**: 采样声明式干预计划（normal + 四种长尾模式）
7. **[generator/intervention_executor.py](generator/intervention_executor.py)**: 执行干预计划，合成长尾事件流（multi_fault / intermittent / masked / recovery）
8. **[generator/data_collector.py](generator/data_collector.py)**: 收集和转换告警事件（透传真值字段与事件级时间偏移）
9. **[generator/alarm_exporter.py](generator/alarm_exporter.py)**: 导出 CSV 格式告警数据
10. **[generator/truth_builder.py](generator/truth_builder.py)**: 组装五组真值字段（样本标识/根因/传播/业务影响/评测），支持多根因
11. **[generator/dossier_exporter.py](generator/dossier_exporter.py)**: 导出每 Episode 的真值案卷 JSON
12. **[generator/benchmark_exporter.py](generator/benchmark_exporter.py)**: 导出 benchmark.parquet 离线实验视图
13. **[generator/dataset_card.py](generator/dataset_card.py)**: 生成 dataset_card.md 数据治理报告
14. **[generator/calibration.py](generator/calibration.py)**: 真实数据校准（分布拟合/默认回退，Phase 3）
