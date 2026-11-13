# SmartVoyage · 旅行助手

一个可本地运行的 Python AI 应用。用户可以查天气、票务和旅行信息；主控识别意图、通过 A2A 派发给专业 Agent，再由 Agent 使用 MCP 工具取数。网页按会话保存上下文和历史。

## 先跑演示

需要 Python 3.12。使用本机终端，在项目目录运行：

```powershell
python -m pip install -r requirements.txt
python -m api_server --demo --port 8081
```

打开 [http://127.0.0.1:8081](http://127.0.0.1:8081)。演示模式明确标注示例数据：模型判断与远程 Agent 都由固定样例替代，主控流程、网页 API、会话和 SQLite 仍运行真实代码。无需模型、MySQL、Milvus 或数据服务密钥。顶部的在线攻略功能仍会联网查询真实资料。演示会话和正式会话分别保存。

| 演示输入 | 观察点 |
|---|---|
| 你好 | 直接回答，不调用模型或工具 |
| 查武汉明天的天气，如果下雨就找室内旅游团 | 明天的样例为小雨，继续查询室内行程；点“查看地点地图”展开标点 |
| 查武汉后天的天气，如果下雨就找室内旅游团 | 后天的样例为晴天，停止，不查室内行程 |
| 查武汉明天的天气，接着单独发“后天呢？” | 同一会话使用最近上下文补全追问 |
| 新建对话，再切回旧对话 | 两条会话独立，旧会话历史可恢复 |

## 真实模式

1. 复制 `.env.example` 为 `.env`，填写实际模型名称、OpenAI 兼容端点及其凭据。模型需支持工具调用。使用本地 Ollama 时，先确认所配置的模型已可用。
2. 根据需要配置 MySQL、和风天气、Milvus 及 DashScope。MySQL 的数据库和用户需提前建立。在该库中执行 `sql/01_schema.sql` 创建表，该脚本不删除表或数据。SQL 只建表，不导入票务、租车或保险样例；这些查询需要实际记录。火车票查询可在本地缺记录或 MySQL 不可用时回退第三方 API。天气可以在配置 API 凭据后回退线上查询，也可用 `python scripts/spider_weather.py --city 北京` 预取天气。旅游团语义检索需要先用 `python scripts/to_milvus.py` 导入数据。首次克隆默认使用 `scripts/tour_groups.example.jsonl` 的虚构示例；可用 `TOUR_GROUP_JSONL` 指定自有数据。
3. 在 Windows PowerShell 中启动七个 A2A/MCP 服务和网页。默认使用终端当前的 `python`；需要换环境时可传入 `-PythonExe`：

```powershell
.\scripts\start_services.ps1 -PythonExe (Get-Command python).Source
python -m api_server
```

打开 [http://127.0.0.1:8080](http://127.0.0.1:8080)，查看右上角服务状态。用 `Ctrl+C` 停止网页，再用 `.\scripts\stop_services.ps1` 停止 A2A/MCP。若 PowerShell 限制脚本执行，可在本机允许此次调用后再运行。真实模式建议先演示一个单项查询，再用同一会话追问；条件分支随实际查询结果变化。

## 请求怎么走

```mermaid
flowchart LR
    U[网页] --> W[FastAPI]
    W <--> S[(SQLite 会话)]
    W --> R[主控 ChatService]
    R --> A["A2A：天气 / 票务 / 行程 / 攻略"]
    A --> M["MCP：天气 / 票务 / 行程"]
    M --> D["MySQL / Milvus / 第三方 API / 维基导游"]
    A -->|查询结果| R
    R -->|正文增量与景点数据| W
    W -->|SSE| U
```

- `chat_service.py`：把模型输出校验成路由计划。程序根据固定字典选服务地址；格式错时最多重试一次，发生在调用业务工具之前。
- `a2a_server/`：独立的天气、票务、行程、攻略 Agent；行程和攻略共用一个 MCP 服务，通过工具白名单分工。条件查询通过 A2A 元数据标为只读，票务和行程 Agent 仅获得查询工具。
- `mcp_server/`：封装数据查询、输入校验和模拟预订。模拟预订不会实际下单、扣库存或付款。第三方火车票接口没有提供的价格、余票数量不补造。
- `session_store.py`：SQLite 保存完整会话；主控读取最近 10 条消息和会话偏好。业务数据和对话数据分开。
- `api_server.py`：网页、会话和 SSE 接口。SSE 先发送处理状态，然后转发最终回复的模型文本增量，最后附上完整正文和标点。

## 行程地图

城市攻略正文生成后，再单独提取正文中的具名景点。后端将查到的标点放入 SSE 最终事件，并保存到该条会话消息。网页按首次出现顺序显示编号标点，展开后才请求底图。顶部「地图与攻略」打开当前会话最新地点的大图，单条回复也有大图入口。

- 内置地点来自 `place_catalog.py`。在「地图与攻略」中开启「自动联网标注新景点」后，新攻略会用 `place_geocoder.py` 按「城市 + 景点名」查询 [Photon](https://github.com/komoot/photon#demo-server)，查不到时尝试中文维基百科坐标。默认关闭；历史读档和演示模式不会联网标点。成功坐标按城市和景点名在内存缓存 7 天，已生成的标点随会话持久保存。可用 `PHOTON_SEARCH_URL` 改用自有实例，用 `PLACE_LOOKUP_USER_AGENT` 设置含联系信息的客户端标识。
- 渲染在 `static/place-map.js`，使用随项目分发的 Leaflet 1.9.4（许可证见 `static/vendor/leaflet/LICENSE`）。它在浏览器中叠加标点并自动调整视野。
- 底图使用 OpenStreetMap 公共瓦片，须联网，保留署名并遵循[瓦片使用政策](https://operations.osmfoundation.org/policies/tiles/)。瓦片不可用时仍可看到标点及地点链接。
- 地图只画标点。无法确认坐标的地点仍保留在攻略正文。

### 在线城市攻略

顶部「地图与攻略」输入城市即可查询。网页请求 `GET /api/guide?city=武汉`；后端在 `travel_guide.py` 通过 HTTPS 调用[维基导游 Action API](https://zh.wikivoyage.org/w/api.php)，读取纯文本章节，短时缓存，返回原文版本链接和 CC BY-SA 4.0 署名。无需 API Key。正式模式中也可直接聊天说“给我武汉游玩攻略”：主控把 `city_guide` 派给专门的攻略 Agent（端口 5008）。它只使用现有行程 MCP 中的 `query_travel_guide` 工具取资料，按用户指定天数生成逐日攻略。租车、跟团和保险仍由行程 Agent 负责。

城市攻略是社区编辑资料，可能缺页或未及时更新；营业时间与票价请核对官方来源。已收录的攻略地点可在大图标注。分发时可通过 `WIKIVOYAGE_USER_AGENT` 配置含有效联系信息的客户端标识。

## 测试与面试讲解

```powershell
python -m unittest discover -s tests -v
```

默认不需要外部服务。已有数据库样例时可设 `$env:RUN_DB_E2E = "1"`，运行 `python -m unittest tests.test_mcp_servers -v`；这些用例依赖已有课件样例记录。七个服务和真实模型都就绪时，可设 `$env:RUN_A2A_E2E = "1"`，运行 `python -m unittest tests.test_agent_servers -v`。

面试时按“问题 → 数据 → 工具 → 回复”讲：

1. **为什么用 A2A 和 MCP？** A2A 是主控与专业 Agent 之间的接口；MCP 是专业 Agent 与工具之间的接口。业务简单时，主控直接用 MCP 也成立；这里用 A2A 展示服务拆分。
2. **怎样约束模型？** 结构化路由、固定服务地址、最多追加一轮条件查询、只读工具白名单。跨服务条件由模型依据返回文本判断，仍有误判可能；生产版可用带状态和字段的结构化工具结果判断。
3. **怎么处理失败？** 工具失败不能解释为无票；总结失败保留原始结果；输入不足先追问。通过隔离的演示模式和测试复现条件成立、停止、空结果、会话切换等情形。

真实模式的密钥、运行日志、会话数据库和个人数据均不提交。仓库自带的旅游团示例是虚构数据，不代表真实团期或价格。

项目是本机单用户面试作品：没有公网上线所需的账号与权限体系；当前也没有真实交易和导航功能。

