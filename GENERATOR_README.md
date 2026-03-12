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
│   ├── data_collector.py      # 数据收集器
│   └── alarm_exporter.py      # 告警数据导出器
├── main_generator.py           # 主入口程序
├── data/                       # 输出目录
│   ├── topology/               # 拓扑 JSON 文件
│   └── alarm_datasets/         # 告警 CSV 文件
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

### 告警 CSV 格式

包含 6 个固定列：

| 字段 | 示例 |
|------|------|
| 告警级别 | 紧急 / 次要 / 重要 / 提示 |
| 告警名称 | OTS_LOS / ODU_SNCP_STA_INDI 等 |
| 设备 | NE3 / OA1 |
| 定位信息 | 0-subrack-12-K1UNQ2-1(IN1/OUT1)-OCh:1-ODU2:1 |
| 最近发生时间 | 2025/03/05 16:15 |
| 拓扑 id | Topology_mesh15_1 |

## 生成的示例文件

Demo 模式运行后将生成：

- `data/topology/Topology_mesh10_1.json` - 第 1 个 Episode 的拓扑
- `data/topology/Topology_mesh13_1.json` - 第 2 个 Episode 的拓扑
- `data/alarm_datasets/alarm_ep1_step1.csv` - 第 1 个 Episode 第 1 个 Step 的告警
- `data/alarm_datasets/alarm_ep1_step10.csv` - 第 1 个 Episode 第 10 个 Step 的告警
- `data/alarm_datasets/alarm_ep2_step1.csv` - 第 2 个 Episode 第 1 个 Step 的告警
- ... 共 20 个 CSV 文件
- `data/alarm_datasets/summary_statistics.csv` - 统计摘要

## 核心模块说明

1. **[main_generator.py](main_generator.py)**: 主入口程序，协调所有生成器
2. **[generator/topology_generator.py](generator/topology_generator.py)**: 创建并保存拓扑
3. **[generator/time_generator.py](generator/time_generator.py)**: 生成时间序列
4. **[generator/location_generator.py](generator/location_generator.py)**: 生成设备定位信息
5. **[generator/scenario_sampler.py](generator/scenario_sampler.py)**: 采样故障场景和注入位置
6. **[generator/data_collector.py](generator/data_collector.py)**: 收集和转换告警事件
7. **[generator/alarm_exporter.py](generator/alarm_exporter.py)**: 导出 CSV 格式告警数据
