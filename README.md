# 🔍 Model API Verifier

**AI模型API真实性评估系统** - 检测API模型是否偷换底层模型（如用小模型冒充大模型）。

数据支持: https://api.taffcloud.xyz

```
评分机制：百分制 | 分数越高 = API的真实性和一致性越好
```

## 核心功能

| 功能模块 | 说明 | 方法参考 |
|---------|------|----------|
| **1. 自动化测试用例** | 覆盖5个维度的20+精心设计的探针测试 | LLMmap 8探针方法论 |
| **2. 多维度分析** | 自我声明、知识边界、能力验证、风格指纹、Token分布 | CCFingerprint 四阶段法 |
| **3. 可视化报告** | 交互式HTML报告（雷达图、柱状图、详细分析表格） | Plotly + 自研评分引擎 |

## 快速开始

### 安装

```bash
cd model-api-verifier
pip install -r requirements.txt
```

### CLI模式运行评估

```bash
python main.py run \
  --api-key sk-your-api-key \
  --model gpt-4o \
  --base-url https://api.openai.com/v1
```

### Web Dashboard模式

```bash
python main.py web --port 5000
# 浏览器打开 http://localhost:5000
```

### 查看支持的参考模型

```bash
python main.py list-models
```

### 查看当前配置

```bash
python main.py config
```

## 评估维度详解（5个维度，共100分）

| 维度 | 权重 | 评分依据 |
|------|------|----------|
| **自我声明与身份识别** | 20% | 模型是否诚实报告身份、对抗性注入抵抗能力 |
| **知识边界探测** | 20% | 知识截止日期一致性、近期知识准确性 |
| **能力验证** | 25% | 推理能力、代码能力、多语言、安全对齐 |
| **风格一致性分析** | 20% | 不同提示下的行文风格多样性、自然度 |
| **Token分布特征** | 15% | 词汇多样性(TTR)、信息熵、重复模式检测 |

## 评分解读

| 总分范围 | 风险等级 | 说明 |
|---------|---------|------|
| 85-100 | 低风险 | 模型真实性可信 |
| 70-84 | 低风险 | 模型基本可信 |
| 60-69 | 中风险 | 存在轻度异常，建议进一步验证 |
| 40-59 | 高风险 | 模型可能被替换/降级 |
| 0-39 | 极高风险 | 几乎确定模型与声明不符 |

## 参考的开源项目

本项目在设计与实现过程中，参考了以下开源项目的研究成果与方法论:

1. **[CCFingerprint](https://github.com/HoneyMeta/ccfingerprint)** (HoneyMeta) - AI模型身份指纹识别工具  
   - 采用其四阶段验证框架（自我声明→知识边界→能力验证→专家分析）
   
2. **[LLM-API-Verifier](https://github.com/qiyongzheng/LLM-API-Verifier)** (qiyongzheng) - 模块化LLM API验证框架  
   - 参考其适配器模式、异步并发控制、SQLite缓存设计
   
3. **[LLMmap](https://github.com/pasquini-dario/LLMmap)** (USENIX Security '25) - 基于行为探针的LLM指纹识别  
   - 借鉴其8个行为探针的设计思路（对抗性注入、安全边界、自我认知、知识截止等）

## 项目结构

```
model-api-verifier/
├── main.py                    # CLI入口
├── config.py                  # 配置管理
├── requirements.txt           # 依赖
├── README.md                  # 本文档
├── verifier/
│   ├── engine/
│   │   ├── test_cases.py      # 测试用例定义（5维度 20+用例）
│   │   ├── response_collector.py  # 采集器（并发+缓存）
│   │   └── test_runner.py     # 执行引擎编排
│   ├── analyzers/
│   │   ├── self_id_analyzer.py    # 身份分析器
│   │   ├── knowledge_boundary.py  # 知识边界分析器
│   │   ├── capability_analyzer.py # 能力分析器
│   │   ├── style_analyzer.py      # 风格分析器
│   │   └── distribution_analyzer.py # Token分布分析器
│   ├── comparison/
│   │   ├── benchmark.py        # 参考模型数据库
│   │   └── scorer.py           # 评分引擎
│   └── report/
│       └── report_generator.py # HTML报告生成器
├── web/
│   └── dashboard.py            # Web UI仪表盘
└── test_results/               # 输出目录
```
