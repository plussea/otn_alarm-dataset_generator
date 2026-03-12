# OTN 光传送网故障仿真系统

## 项目简介

OTN（Optical Transport Network）光传送网故障仿真系统是一个基于 Python 的网络故障分析工具，实现了20种预定义的故障场景模拟，支持告警生成与传播分析。系统提供了自动化告警样本生成功能，用于构建机器学习模型训练数据集。

## 功能特点

### 1. 网络拓扑管理
- 支持三种拓扑类型：MESH（网格）、RING（环形）、STAR（星型）
- 节点数：10-20个可配置
- 拓扑参数可自定义：连接性、节点类型、链路距离等

### 2. 故障场景仿真
- 20种预定义故障场景
- 物理层故障（S01-S10）：光纤切断、光功率过低、放大器故障等
- 电气/协议层故障（S11-S20）：数据库错误、时钟同步失败、软件升级失败等
- 完整的告警传播与抑制规则

### 3. 告警样本生成
- **Episode + Step 架构**：每个 Episode 包含唯一拓扑，多个 Step 复用同一拓扑
- 自动化数据收集：业务配置 → 故障注入 → 告警收集 → CSV导出
- 输出格式：6列固定字段（告警级别、告警名称、设备、定位信息、发生时间、拓扑ID）

## 文件结构

```
otn_sim_pro/
├── core/                     # 核心仿真模块
│   ├── __init__.py
│   ├── network_graph.py      # 网络拓扑管理
│   ├── service_manager.py    # 业务路径管理
│   ├── enhanced_propagator.py # 告警传播与故障场景
│   └── simulation_engine.py  # 仿真引擎
├── config/                   # 配置模块
│   ├── __init__.py
│   └── config.py             # 集中配置管理
├── generator/                # 数据生成模块
│   ├── __init__.py
│   ├── topology_generator.py  # 拓扑生成
│   ├── time_generator.py     # 时间生成
│   ├── location_generator.py # 定位信息生成
│   ├── scenario_sampler.py   # 故障场景采样
│   ├── data_collector.py     # 数据收集
│   └── alarm_exporter.py     # 告警导出
├── main_generator.py         # 主入口程序
├── merge_alarm_datasets.py   # 数据集合并脚本
├── GENERATOR_README.md       # 生成器使用说明
└── data/                     # 输出目录
    ├── topology/             # 拓扑JSON文件
    ├── alarm_datasets/       # 分步骤告警CSV文件
    └── sim_alarm_datasets.csv # 合并后的完整数据集
```

## 使用方法

### 1. 环境准备

确保安装了所需的依赖：

```bash
# 安装依赖包（推荐使用虚拟环境）
pip install networkx pandas numpy
```

### 2. 运行生成器

#### Demo 模式（快速测试）

生成 2 个 Episode，每个 Episode 10 个 Step（共20个CSV文件）：

```bash
python main_generator.py --demo
```

#### 完整模式

生成 50 个 Episode，每个 Episode 100 个 Step：

```bash
python main_generator.py
```

#### 自定义参数

```bash
python main_generator.py --episodes 10 --steps 20 --seed 42
```

### 3. 合并已生成的数据

如果已经有生成好的数据，可以直接合并：

```bash
python merge_alarm_datasets.py
```

## 输出说明

### 拓扑文件

位置：`data/topology/`

格式：`Topology_mesh<num_nodes>_<seq>.json`

内容示例：
```json
{
  "topology_id": "Topology_mesh10_1",
  "type": "MESH",
  "node_num": 10,
  "nodes": ["N1", "N2", ..., "N10"],
  "edges": [["N1", "N2"], ["N2", "N3"], ...]
}
```

### 告警数据集

位置：`data/alarm_datasets/`

格式：`alarm_ep<episode>_step<step>.csv`

字段：
- **告警级别**：紧急/重要/次要/提示
- **告警名称**：OTS_LOS/OCh_LOS_P 等（80+种类型）
- **设备**：N1/N2/N3 等节点ID
- **定位信息**：子架-槽位-板卡-端口-层/通道（模拟真实格式）
- **最近发生时间**：YYYY/MM/DD HH:MM
- **拓扑 id**：关联对应的拓扑文件

### 合并后的数据集

位置：`data/sim_alarm_datasets.csv`

包含所有 Episode × Step 的完整数据。

## 配置说明

主要配置文件：`config/config.py`

```python
# 生成参数
episode_count = 50          # Episode 数量（完整模式）
steps_per_episode = 100    # 每个 Episode 的 Step 数量

# 拓扑参数
mesh_probability = 0.9      # Mesh 拓扑占比（RING = 0.1）
node_count_range = (10, 20) # 节点数范围

# 业务参数
service_coverage_range = (0.6, 0.9) # 长路径服务覆盖节点比例
service_count = 8           # 业务数量

# 时间参数
start_time_str = "2025/3/5 10:15" # 起始时间
step_intervals = [6, 12, 72]      # Step 间隔（小时）
```

## 开发说明

### 核心模块关系

1. `NetworkGraph` → 拓扑创建
2. `ServiceManager` → 业务路径创建（长路径/短路径）
3. `EnhancedAlarmPropagator` → 故障场景与告警传播
4. `OTNSimulationEngine` → 仿真引擎（协调各模块）
5. `AlarmSampleGenerator` → 自动化生成器（main_generator.py）

### 扩展开发

#### 添加新故障场景

修改 `core/enhanced_propagator.py` 中的 `_init_scenarios()` 方法。

#### 修改拓扑生成

修改 `core/network_graph.py` 中的拓扑创建方法。

#### 修改告警字段

修改 `generator/data_collector.py` 中的字段映射关系。

## 运行示例

### 数据生成过程

```
python main_generator.py --demo
Output directories prepared:
- Topology: data/topology
- Alarm datasets: data/alarm_datasets
Generating demo dataset...
Configuration: 2 Episodes × 10 Steps
==================================================

Episode 1/2:
------------------------------
Creating random mesh topology with 10 nodes...
Topology saved: data/topology\Topology_mesh10_1.json
  Topology: Topology_mesh10_1 (10 nodes)
Network initialized: MESH with 10 nodes
Created 8 long-path services
  Step 1/10
    Scenario: S20, Target: N7 → ['N3', 'N7']
Exported alarm data to: data/alarm_datasets\alarm_ep1_step1.csv (8 records)
  Step 2/10
    Scenario: S14, Target: N9 → ['N7', 'N9']
Exported alarm data to: data/alarm_datasets\alarm_ep1_step2.csv (6 records)
...
```

### 合并数据集

```
python merge_alarm_datasets.py
Found 20 alarm CSV files
  Reading alarm_ep1_step1.csv...
    + 8 records
  Reading alarm_ep1_step2.csv...
    + 6 records
...
Writing merged dataset to e:\opti-imitate-sys-gemini\otn_sim_pro\data\sim_alarm_datasets.csv...
Merge complete!
Total records written: 166
```

## 依赖库

- `networkx`: 网络拓扑管理
- `pandas`: 数据分析
- `numpy`: 数值计算
- `random`: 随机数生成
- `csv`: CSV文件操作
- `os`: 文件系统操作

## 版权声明

本项目采用 MIT 许可证，详情请见 LICENSE 文件。
