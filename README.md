# OTN 数字孪生告警数据集生成器

## 项目简介

OTN 数字孪生告警数据集生成器是一个基于 Python 的光传送网故障仿真与告警数据集生产工具，实现了 20 种预定义故障场景模拟，支持告警生成、传播分析与可视化。系统采用图论与 OTN 分层架构，物理层故障遵循 **fault → state → alarm** 因果路径：故障先改变物理孪生的链路/节点状态（收光功率、OSNR），告警再由状态越限推导，而非直接按模板重放。支持批量告警样本生成与交互式 Web 仿真两种使用方式。

**最新特性**：系统已重构支持**双纤双向波分链路**（`GYTA53-24B1.3` 光缆 + `G.652.D` 纤芯）和**6 级设备层次结构**（Rack → Subrack → Slot → Board → Port → Layer/Channel），输出 CSV 严格遵循 5 列标准格式。

## 功能特点

### 1. 网络拓扑管理
- 支持三种拓扑类型：**MESH（网格）、RING（环形）、STAR（星型）**
- 节点数：5–20 个可配置，使用美国大陆经纬度范围模拟真实地理分布
- 基于 Haversine 公式计算链路距离（地球半径 6371 km）
- 节点类型：OADM、OXC、ROADM、HUB
- **双纤双向波分链路建模**：
  - 每条链路使用 `OpticalSpan` 封装，包含独立的 `tx_fiber`（TX）与 `rx_fiber`（RX）
  - 光缆型号：`GYTA53-24B1.3`，纤芯类型：`G.652.D`
  - 支持 40 波 DWDM 通道（Ch1–Ch40），波长范围 1528.77 nm ~ 1560.61 nm
  - TX/RX 使用不同纤芯 ID（1–12 / 13–24），模拟真实光纤对

### 2. 6 级设备层次结构
每个网元内部具备完整的设备树结构：
- **Rack（机柜）**：固定为 `0`
- **Subrack/Shelf（子架）**：1–16 号槽位
- **Slot（槽位）**：标准 16 槽位机框
- **Board（板卡）**：16 种真实 OTN 板卡类型
  - `K1UNQ2`、`K1QN2`、`K1SL16`、`K1SL64`、`K1EL4`、`K1EL16`
  - `TNG1SL16`、`TNG1SL64`、`TNG2SLO1`、`TNG3SLO1`、`TNK2SLO1`、`TNK3SLO1`
  - `K1OB1`、`K1OB2`、`K1OP1`、`K1OP2`
- **Port（端口）**：支持子端口对，如 `1(OUT11/OUT12)`
- **Layer/Channel（层/通道）**：`OCh:5`、`ODU2e:14`、`ODU4:3` 等

定位信息标准格式示例：
```
0-subrack-8-TNK3SLO1-1(OUT11/OUT12)-ODU2e:14
```
含义：机柜 0 → 子架 8 → TNK3SLO1 板卡 → 端口 1（子端口 OUT11/OUT12）→ ODU2e 层时隙 14。

### 3. 交互式 Web 仿真界面（Streamlit）
- 主入口：[otn_advanced_sim.py](otn_advanced_sim.py)，两种模式均运行在 core 仿真引擎之上
- **自动生成模式**：侧栏三步向导（拓扑 → 业务 → 故障注入），种子可复现；故障注入采用声明式干预计划（场景 + 注入点 + 强度 + 模式），支持 normal / multi_fault / intermittent / masked / recovery 五种干预模式
- **人工网管配置模式**：四阶段向导（网元创建 → 机框板卡 → 光缆连接 → 波道分配与仿真）
- 主区 Tab：拓扑与业务 / 告警事件 / 传播链（chain_id 树）/ 物理状态（链路功率、OSNR）/ 导出（dossier JSON 与 5 列 CSV）
- 支持 CSV / JSON 数据导出（含中文字符 UTF-8 编码）

### 4. 物理层仿真
- **OSNR（光信噪比）估算**：经验公式 `58 + P_ch − NF − 10·log10(N)`（`physics.py` 中唯一权威模型）
- **链路预算分析**：光纤衰减、放大器增益、色散（CD）与 PMD
- **功率水平检查**与链路质量评分（0–100）
- **fault → state → alarm**：物理层场景（S01–S10）的损伤映射集中在场景注册表 `core/scenario_registry.py`，其中 8 个状态门控场景（S01–S07、S10）的告警由物理孪生的实测状态（rx 功率 / OSNR / LOS 门限）推导——低强度故障可能不产生告警，高强度衰减会升级为 OTS_LOS；S08/S09 为逻辑检测类场景，保持模板重放
- **通道级建模（阶段 A）**：每链路 40 个 DWDM 通道带确定性偏移（EDFA 增益倾斜 + 每通道插损抖动），告警按服务承载通道选择性触发——同一故障下部分通道越限告警、其余通道不受影响
- **泵浦失效级联（S07 gain_cascade）**：放大器增益跌落使 hop-1 链路功率与 OSNR 双降，并向 hop-2..3 下游链路传播"只降 OSNR"的级联惩罚（下游放大器恢复功率但恢复不了 OSNR），逐跳衰减
- **时间维度与告警处理（阶段 C）**：故障机制带时间轨迹（阶跃/斜坡/均值回归抖动），告警经"margin × 迟滞 × 防抖（raise/clear soak）"处理模型产生拉起/清除事件——intermittent 抖动与 recovery 恢复从物理涌现，不再按剧本拼接（非物理场景保留剧本回退）
- **测量模型（阶段 D）**：遥测值 ≠ 真值——门限判决、通道分类、evidence 全部基于"真值 + 高斯噪声 + 0.1 dB 量化"的测量读数，序列轮询按概率缺测；dossier 快照保留真值作为训练标注

### 5. 故障场景仿真
- **20 种预定义故障场景（S01–S20）**
  - **物理层故障（S01–S10）**：光纤切断、光功率过低、放大器故障、激光器问题等
  - **电气/协议层故障（S11–S20）**：数据库错误、时钟同步失败、软件升级失败、DCN/APS/PTP 故障等
- **双向传播模型**（方向感知，阶段 B）：
  - 链路状态按纤芯分方向：断纤/衰减只断一根纤芯（`target_edge` 方向），只有接收端看到 LOS
  - **下游 AIS（Alarm Indication Signal）**：沿业务流向向目的节点传播
  - **上游 BDI（Backward Defect Indication）**：从故障点沿完好反向纤芯回传至源节点（`OCH_BDI`），反向流经的业务不受影响
- **告警抑制规则**：高优先级告警抑制低优先级告警（如 OTS_LOS 抑制 OMS_LOS_P）
- **OTN 分层结构**：Physical → OTS → OMS → OTU → ODU → OCH

### 6. 业务路径管理
- 支持长路径服务（覆盖 60%–90% 网络节点）与短路径服务
- **波长分配（RWA）**：为业务自动分配 DWDM 通道（Ch1–Ch40）
- **ODUk 时隙映射**：为业务分配 ODU4 时隙（1–4）
- 实时追踪业务状态：ACTIVE、FAILED、DEGRADED

### 7. 批量告警样本生成（Episode + Step）
- 主入口：[main_generator.py](main_generator.py)
- 每个 Episode 包含唯一拓扑，多个 Step 复用同一拓扑
- 自动化流程：业务配置 → 故障注入 → 告警收集 → CSV 导出
- **输出格式：严格 5 列固定字段**（告警级别、告警名称、设备、定位信息、最近发生时间）
- 支持数据集合并为单一文件 `data/sim_alarm_datasets.csv`

## 文件结构

```
otn_alarm_dataset_generator/
├── otn_advanced_sim.py          # 主入口：Streamlit 交互式 Web 界面
├── main_generator.py            # 主入口：批量告警样本生成器（Episode + Step）
├── merge_alarm_datasets.py      # 数据集合并脚本
├── GENERATOR_README.md          # 生成器使用说明（详细版）
├── LICENSE                      # 许可证
├── README.md                    # 本文件
├── core/                        # 核心仿真模块
│   ├── __init__.py
│   ├── network_graph.py         # 网络拓扑与双纤双向链路建模（NetworkX）
│   ├── service_manager.py       # 业务路径管理、波长与时隙分配
│   ├── enhanced_propagator.py   # 20 种故障场景与告警传播规则
│   ├── simulation_engine.py     # 仿真引擎主 orchestrator
│   ├── physics.py               # 光学物理层计算（OSNR、链路预算等）
│   └── physical_twin.py         # 物理孪生：故障→状态（功率/OSNR/链路质量）
├── ui/                          # 可视化模块
│   ├── rack_visualizer.py       # 机框/槽位配置界面
│   ├── cable_config_dialog.py   # 光缆与跨段配置对话框
│   ├── lambda_assignment.py     # 波长分配界面
│   └── topology_io.py           # 手工拓扑导入导出
├── config/                      # 配置模块
│   ├── __init__.py
│   └── config.py                # 生成器与仿真参数集中配置
├── generator/                   # 批量数据生成模块
│   ├── __init__.py
│   ├── topology_generator.py    # 拓扑生成
│   ├── time_generator.py        # 时间序列生成
│   ├── location_generator.py    # 定位信息生成（6 级设备层次）
│   ├── scenario_sampler.py      # 故障场景与位置采样
│   ├── data_collector.py        # 告警数据收集与转换
│   └── alarm_exporter.py        # CSV 导出与统计摘要
└── data/                        # 输出目录
    ├── topology/                # 拓扑 JSON 文件
    ├── alarm_datasets/          # 分步骤告警 CSV 文件
    └── sim_alarm_datasets.csv   # 合并后的完整数据集
```

## 使用方法

### 方式一：交互式 Web 界面（推荐）

启动 Streamlit 应用：

```bash
streamlit run otn_advanced_sim.py
```

打开浏览器后，您可以：
1. 在侧边栏选择拓扑类型与节点数量
2. 点击「生成拓扑」创建网络
3. 查看 PyVis 交互式网络图
4. 选择故障场景并注入到指定节点/链路
5. 查看实时告警列表、统计图表与传播路径
6. 导出结果到 CSV 或 JSON

### 方式二：批量告警样本生成

#### Demo 模式（快速测试）

生成 2 个 Episode，每个 Episode 10 个 Step（共 20 个 CSV 文件）：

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

### 合并已生成的数据

```bash
python merge_alarm_datasets.py
```

合并后的数据集将保存为 `data/sim_alarm_datasets.csv`。

## 输出说明

### 拓扑文件

位置：`data/topology/`

格式：`Topology_mesh<num_nodes>_<seq>.json`

示例：
```json
{
  "topology_id": "Topology_mesh10_1",
  "type": "MESH",
  "node_num": 10,
  "nodes": ["N1", "N2", "N3", "N4", "N5", "N6", "N7", "N8", "N9", "N10"],
  "edges": [["N1", "N2"], ["N2", "N3"], ["N3", "N4"], ["N4", "N5"]]
}
```

### 告警数据集

位置：`data/alarm_datasets/`

格式：`alarm_ep<episode>_step<step>.csv`

字段说明（**严格 5 列**）：
- **告警级别**：紧急 / 重要 / 次要 / 提示
- **告警名称**：OTS_LOS、OCh_LOS_P 等（80+ 种类型）
- **设备**：网元 ID（如 `N1`、`NE1`）
- **定位信息**：从子架开始的完整设备路径，含 `subrack` 关键字
  - 示例：`0-subrack-8-TNK3SLO1-1(OUT11/OUT12)-ODU2e:14`
- **最近发生时间**：`YYYY/MM/DD HH:MM`

### 合并后的数据集

位置：`data/sim_alarm_datasets.csv`

包含所有 Episode × Step 的完整数据，同样为 5 列格式。

## 配置说明

主要配置位置：`config/config.py`

```python
# 生成参数
episode_count = 50          # Episode 数量（完整模式）
steps_per_episode = 100     # 每个 Episode 的 Step 数量

# 拓扑参数
mesh_probability = 0.9      # Mesh 拓扑占比
node_count_range = (10, 20) # 节点数范围
mesh_connectivity = 0.4     # Mesh 连接性因子（0.1–0.8）

# 业务参数
service_coverage_range = (0.6, 0.9) # 长路径服务覆盖节点比例
service_count = 8           # 业务数量

# 时间参数
start_time_str = "2025/3/5 10:15" # 起始时间
step_intervals = [6, 12, 72]      # Step 间隔（小时）
```

## 核心模块关系

1. **`NetworkGraph`** / **`OpticalSpan`** / **`OpticalFiber`** → 拓扑创建、双纤双向链路建模与路径查找
2. **`NetworkElement`** / **`DevicePort`** → 6 级设备层次结构管理与定位信息格式化
3. **`ServiceManager`** / **`ServicePath`** → 业务路径创建、波长分配（RWA）与 ODUk 时隙分配
4. **`OpticalPhysics`** / **`PhysicalTwin`** → 物理层信号质量计算与故障→状态映射
5. **`EnhancedAlarmPropagator`** → 故障场景定义与告警传播规则
6. **`OTNSimulationEngine`** → 仿真引擎（协调各模块执行，Web 界面与批量生成器共用）
7. **`InterventionSampler`** / **`execute_intervention_plan`** → 声明式干预计划（长尾模式）注入
8. **`NetworkVisualizer`** → PyVis 网络可视化
9. **`AlarmSampleGenerator`** → `main_generator.py` 中的批量生成 orchestrator

## 扩展开发

### 添加新故障场景

修改 `core/enhanced_propagator.py` 中的 `_init_scenarios()` 方法，定义 `primary_alarms`（根因告警）和 `derivative_alarms`（衍生告警）。如需特殊处理逻辑，在 `simulate_scenario()` 中添加对应分支。

### 修改拓扑生成

修改 `core/network_graph.py` 中的 `create_*_topology()` 方法，并在 `otn_advanced_sim.py` 的 UI 中暴露新拓扑选项。

### 修改板卡类型

编辑 `core/network_graph.py` 顶部的 `BOARD_TYPES` 列表。

### 修改告警字段

修改 `generator/alarm_exporter.py` 中的 `fieldnames`，以调整导出的 CSV 列。当前严格限定为 5 列。

### 扩展物理层计算

修改 `core/physics.py` 中的 `OpticalSignal`、`FiberParameters` 或 `AmplifierParameters` 数据类与计算方法。

## 运行示例

### Streamlit Web 界面

```bash
$ streamlit run otn_advanced_sim.py

  You can now view your Streamlit app in your browser.
  Local URL: http://localhost:8501
```

### 数据生成过程

```bash
$ python main_generator.py --demo
Generating demo dataset...
Configuration: 2 Episodes x 10 Steps
==================================================

Episode 1/2:
------------------------------
Topology saved: data/topology/Topology_mesh10_1.json
  Topology: Topology_mesh10_1 (10 nodes)
Created 8 long-path services
  Step 1/10
    Scenario: S20, Target: N7 -> ['N3', 'N7']
Exported alarm data to: data/alarm_datasets/alarm_ep1_step1.csv (8 records)
...
```

### 合并数据集

```bash
$ python merge_alarm_datasets.py
Found 20 alarm CSV files
  Reading alarm_ep1_step1.csv...
    + 8 records
...
Merge complete!
Total records written: 166
```

## 依赖库

主要依赖包括：

- `streamlit`：Web 交互界面
- `plotly`：统计图表与 Sankey 传播图
- `networkx`：网络拓扑管理与路径计算
- `pandas`：数据分析与 CSV 处理
- `numpy`：数值计算

安装建议：

```bash
pip install -r requirements.txt
```

## 版权声明

本项目采用 MIT 许可证，详情请见 [LICENSE](LICENSE) 文件。
