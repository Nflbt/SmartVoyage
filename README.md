# SmartVoyage 旅游智能体

基于 LangChain ReAct + A2A FastMCP + FastAPI 的中文旅游智能体 MVP。智能体通过 ReAct 模式调度 3 个 MCP 服务（天气 / 票务 / 旅游），提供查询与预订能力，并通过 FastAPI + SSE 提供流式聊天的 Web 前端。

## 功能特性

- **3 个独立 MCP 服务**（基于 `python_a2a.mcp.FastMCP`），共 13 个工具
- **LangChain ReAct 调度**：`ChatDeepSeek` + `create_react_agent` + 自定义宽松解析器与重复调用拦截
- **真实数据源**：和风天气 API（天气）、MySQL（机票 / 火车票 / 演唱会 / 租车 / 保险）、Milvus 向量检索（旅游团）
- **会话记忆**：基于 MySQL 保存会话、对话历史与查询意图，多轮对话自动携带上下文
- **流式 Web 前端**：SSE 流式输出、Markdown 渲染、思考 / 工具调用过程实时折叠显示、历史会话列表
- **禁用 DeepSeek 思考模式**：通过 `thinking: {"type": "disabled"}` 降低首 token 延迟

## 技术栈

- Python 3.12（conda 环境 `smart_voyage`）
- langchain / langchain-deepseek（0.3.x）
- python-a2a（A2A FastMCP）
- FastAPI + uvicorn + SSE
- MySQL（pymysql）+ Milvus（pymilvus）+ DashScope Embedding
- 和风天气 API（QWeather）

## 目录结构

```text
SmartVoyage/
├── config.py               # 唯一配置源：模型、MCP 端口、数据库、Milvus、天气、思考模式
├── agent.py                # Agent 服务：ReAct 智能体、工具加载、流式回调
├── mcp_tools.py            # MCP 工具桥接：to_langchain_tool / load_all_mcp_tools
├── web.py                  # Web 服务：FastAPI + SSE + 会话 API，自动拉起 MCP 服务
├── memory.py               # 会话与记忆模块（MySQL）
├── weather_mcp.py          # 天气 MCP（和风天气 API，端口 5001）
├── ticket_mcp.py           # 票务 MCP（MySQL，端口 5002）
├── travel_mcp.py           # 旅游 MCP（MySQL + Milvus，端口 5003）
├── check_env.py            # 环境连通性检查（Milvus 19530 / MySQL 3306）
├── static/
│   └── index.html          # 单文件前端（HTML + CSS + JS）
└── sql/
    ├── init_mysql.sql          # MySQL 建表脚本
    ├── insert_01data.sql       # 基础模拟数据
    ├── insert_02data_aug.sql   # 上海 / 南京 2026 年 8 月扩充模拟数据
    ├── init_session_tables.sql # 会话表（sessions + short_term_messages.session_id）
    └── init_tour_group_rag.py  # 旅游团 Milvus 向量库初始化
```

## 环境准备

1. 创建并激活 conda 环境：

   ```bash
   conda activate smart_voyage
   ```

2. 配置环境变量：复制 `.env.example` 为 `.env` 并填入真实 Key
   （`.env` 已被 `.gitignore` 忽略，不会提交到 git）：

   ```bash
   cp .env.example .env
   # 然后编辑 .env，至少填写：
   # DEEPSEEK_API_KEY=sk-xxxx      （DeepSeek 大模型，必填）
   # DASHSCOPE_API_KEY=sk-xxxx     （DashScope Embedding，旅游团向量检索用）
   # WEATHER_API_KEY=xxxx          （和风天气）
   ```

   `config.py` 启动时会自动加载项目根目录 `.env`；也可以直接导出环境变量
   （已存在的环境变量优先级更高）。

3. 启动依赖服务并检查连通性：

   - MySQL：`127.0.0.1:3306`，账号 `root` / 密码 `root`，数据库 `travel_rag`
   - Milvus：`127.0.0.1:19530`（Docker 启动），Collection `tour_groups`（1024 维）

   ```bash
   python check_env.py
   ```

## 数据库初始化

按顺序执行（均在 `sql/` 目录下）：

1. **MySQL 建表**：

   ```bash
   mysql -uroot -proot < sql/init_mysql.sql
   ```

2. **插入模拟数据**：

   ```bash
   mysql -uroot -proot travel_rag < sql/insert_01data.sql
   mysql -uroot -proot travel_rag < sql/insert_02data_aug.sql
   ```

3. **会话表**：

   ```bash
   mysql -uroot -proot < sql/init_session_tables.sql
   ```

4. **旅游团 Milvus 向量库**（需已设置 `DASHSCOPE_API_KEY`）：

   ```bash
   python sql/init_tour_group_rag.py
   ```

## 配置说明

所有配置集中在 `config.py` 的 `Config` 类中：

| 配置项 | 说明 | 默认值 |
| --- | --- | --- |
| `base_url` / `api_key` / `model_name` | DeepSeek 大模型 | `https://api.deepseek.com` / 环境变量 / `deepseek-v4-flash` |
| `llm_extra_body` | 思考模式开关 | `{"thinking": {"type": "disabled"}}` |
| `host` / `user` / `password` / `database` | MySQL | `localhost` / `root` / `root` / `travel_rag` |
| `mcp_servers` | 三个 MCP 服务的 URL、文件、端口 | 5001 / 5002 / 5003 |
| `web_host` / `web_port` | Web 服务 | `127.0.0.1` / `8000` |
| `weather_api_key` / `weather_base_url` | 和风天气 | 见文件内配置 |
| `milvus_host` / `milvus_port` / `tour_group_collection` | Milvus | `localhost` / `19530` / `tour_groups` |
| `embedding_url` / `embedding_model` / `embedding_dim` | DashScope Embedding | `qwen3.7-text-embedding` / 1024 |

> 思考模式如需重新开启，将 `llm_extra_body` 改为 `{"thinking": {"type": "enabled"}}` 即可。

## 运行方式

### 一键启动（推荐）

```bash
python web.py
```

`web.py` 启动时会自动拉起 3 个 MCP 服务子进程并等待健康检查，浏览器打开：

```text
http://127.0.0.1:8000
```

### 单独调试 MCP 服务

```bash
python weather_mcp.py   # 端口 5001
python ticket_mcp.py    # 端口 5002
python travel_mcp.py    # 端口 5003
```

每个服务提供 `GET /health`、`GET /tools`（工具 schema）、`POST /tools/{name}` 接口。

## MCP 工具清单

### 天气 MCP（1 个）

| 工具 | 参数 | 说明 |
| --- | --- | --- |
| `query_weather` | `city`, `date`（默认当天） | 和风天气 API 实时查询，支持未来 1-7 天 |

### 票务 MCP（6 个，查询走 MySQL，预订为模拟）

| 工具 | 参数 | 说明 |
| --- | --- | --- |
| `query_flight` | `departure_city`, `arrival_city`, `date` | 机票查询 |
| `query_train` | `departure_city`, `arrival_city`, `date` | 火车票查询 |
| `query_concert` | `city`, `date` | 演唱会票查询 |
| `book_flight` | `flight_number`, `date`, `cabin_type`, `passenger_name`, `passenger_id` | 机票预订（模拟） |
| `book_train` | `train_number`, `date`, `seat_type`, `passenger_name`, `passenger_id` | 火车票预订（模拟） |
| `book_concert` | `artist`, `city`, `date`, `ticket_type`, `passenger_name`, `passenger_id` | 演唱会票预订（模拟） |

### 旅游 MCP（6 个，租车 / 保险走 MySQL，旅游团走 Milvus 向量检索，预订为模拟）

| 工具 | 参数 | 说明 |
| --- | --- | --- |
| `query_car_rental` | `city`, `date` | 租车查询 |
| `query_tour_group` | `city`, `date` | 旅游团向量检索 |
| `query_insurance` | `insurance_type` | 保险查询 |
| `book_car_rental` | `company`, `car_model`, `city`, `pickup_date`, `passenger_name` | 租车预订（模拟） |
| `book_tour_group` | `tour_id`, `passenger_name` | 旅游团预订（模拟） |
| `book_insurance` | `insurance_name`, `passenger_name`, `duration_days` | 保险预订（模拟） |

## Web API

### 聊天（SSE 流式）

```text
GET /api/chat/stream?message=上海到南京的交通&session_id=1
```

事件类型：

| 事件 | 说明 |
| --- | --- |
| `meta` | 连接建立，返回 `session_id` |
| `step` | 工具调用进度（工具名、输入、返回结果） |
| `token` | LLM 流式增量 |
| `done` | 最终答案 |
| `error` | 异常信息 |

### 会话管理

| 接口 | 方法 | 说明 |
| --- | --- | --- |
| `/api/sessions` | GET | 会话列表（按最近更新排序） |
| `/api/sessions` | POST | 新建会话 |
| `/api/sessions/{id}/messages` | GET | 会话消息 |
| `/api/sessions/{id}` | DELETE | 删除会话 |
| `/api/health` | GET | 健康检查 |

## 前端说明

单文件 `static/index.html`，包含：

- 消息区 + 输入框（输入框固定底部，滚动不影响输入）
- 轻量 Markdown 渲染（标题、列表、表格等）
- 思考过程 / 工具调用过程实时折叠显示
- 左侧历史会话列表（新建 / 切换 / 删除）
- SSE 订阅，流式期间禁用发送，内置 300s 看门狗防止页面假死

## 常见问题

- **查询慢 / 首 token 慢**：思考模式已默认禁用；若仍慢，多为网络或 DeepSeek 服务端波动，可检查 `DEEPSEEK_API_KEY` 与网络连通性。
- **前端卡住不显示**：已修复为“先发 done 再后台落库”，并增加服务端 / 前端双看门狗与 MySQL 超时，正常情况下不会再卡死。
- **查询“南京旅游团”无结果**：当前 Milvus 数据集中暂无南京线路（多为丽江、昆明、成都等），如需可补充数据后重新执行 `sql/init_tour_group_rag.py`。
- **端口被占用**：修改 `config.py` 中 `mcp_servers` 与 `web_port` 即可，其它文件无需改动。
