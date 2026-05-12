# AI 旅游规划助手

本项目是一款基于 **LangGraph** 架构与 **Qwen2.5-7B** 本地大模型构建的智能旅游规划系统。
不同于传统的“纯对话式”旅游助手，本项目深入业务底层，通过 Python 强规则拦截、LBS 算法约束与 API 数据清洗，解决了大语言模型在长线行程规划中的“跨城路线折返”、“虚假店铺推荐”以及“时态错位”等极问题。

---

## 核心工程亮点 

本项目重点探讨了 **Agent 幻觉的物理级抑制** 与 **外部非结构化数据的精排清洗**：

1. **地理拓扑排期算法**：针对省内长线游，设计地理连线算法。按“1.5天/城”的体力阈值限制城市数量，并硬控相邻城市转移距离（<300km），强制生成单向不折返的路线，
2. **高并发与数据清洗漏斗**：利用 Python 线程池实现高德天气、交通、门店接口的并发拉取（耗时从 30s 压缩至 5s 内）。针对高德 API 分类模糊的脏数据，**手写 30+ 关键词的黑名单漏斗与“品牌基因去重”逻辑**，彻底解决“咖啡馆当正餐”、“连锁品牌反复推荐（如连吃三天某网红店）”等痛点，确保注入大模型的数据 100% 准确纯净。
3. **时空对齐与物理护栏**：在骨架渲染层，硬编码大交通阈值（如距离过长强制推飞机）与绝对时间轴。从代码链路上直接阻断大模型“日行500公里拉练”、“瞎编超期气象台天气”等事实类幻觉，使两千字长篇攻略的可用率达 95% 以上。
4. **双轨制稳态记忆库**：构建基于 ChromaDB 与 JSON 的双轨长短记忆模型。针对原生 Python 哈希机制导致向量库重启后数据重复的底层 Bug，**重写 MD5 稳态哈希并注入 Timestamp 元数据**，实现 100% 绝对去重。

---

## 🛠️ 技术栈

- **底层大模型**: Qwen2.5-7B-Instruct (依托 SGLang 部署，开启分块预填充优化长文本吞吐)
- **Agent 框架**: LangGraph (状态机流转管理)
- **数据存储**: ChromaDB (本地向量库)
- **前端交互**: Streamlit (响应式流式输出)
- **外部 API**: 高德地图 Web 服务 API (天气、交通、POI)

---

## 📂 文件目录结构

```text
/rivermind-data/travel_agent
├── core/
│   ├── state.py       # 全局 TypedDict 状态机数据结构定义
│   ├── agent.py       # LangGraph 节点逻辑、路由与图编排
│   ├── skills.py      # 高德 API 工具函数（含脏数据过滤与品牌去重逻辑）
│   └── memory.py      # 双轨记忆管理类（MD5 稳态哈希与语义检索）
├── memory_data/       # ChromaDB 向量库与 JSON 实体记忆本地持久化目录（自动生成）
├── web_ui.py          # Streamlit 前端页面与交互入口
└── README.md          # 项目说明文档

复现指南：

1. 环境安装
建议使用 Conda 创建干净的虚拟环境：
conda create -n travel_agent python=3.11.14 -y
conda activate travel_agent
pip install -r requirements.txt

2. 启动模型推理服务 (基于 SGLang)
新开一个终端启动 Qwen2.5-7B。开启 --chunked-prefill 以优化长文本吞吐性能：
sglang serve \
  --model-path ~/rivermind-data/models/Qwen2.5-7B-Instruct \
  --port 8000 \
  --api-key sk-travel-agent-2024 \
  --host 0.0.0.0 \
  --chunked-prefill \
  --mem-fraction-static 0.8

3. 运行 Web UI
Bash
streamlit run web_ui.py

