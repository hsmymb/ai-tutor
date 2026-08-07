# LangGraph 教学 Agent Core 重构设计

- 状态：已获用户确认，待书面复核
- 日期：2026-08-07
- 范围：后端 Agent Core、会话记忆、控制理论工具、可观测性、兼容层与旧文件清理

## 1. 背景

当前项目以 `RagService.answer()` 串行完成知识点分类、向量检索、答案生成、置信度判断、问题记录和相似问题推荐。它已经支持 FastAPI、微信公众号、微信小程序、Vue 管理后台、SQLite 知识库及无 API Key 的本地演示模式，但存在以下结构性限制：

1. 问答步骤由单个服务方法固定编排，难以加入受控的工具循环、答案核验和节点级回退。
2. 每次问答基本独立，缺少可恢复的线程状态、会话摘要和跨会话实体记忆。
3. 检索、模型、持久化、分析和路由职责集中在少数大文件中，局部变更容易扩大回归面。
4. 当前没有课程专用公式计算工具，也没有统一的步数、超时和失败预算。
5. 工作区包含旧模型开发残留、生成缓存、前端模板资源和迁移后将失效的旧核心文件，需要有证据地清理。

本设计以 LangGraph 为主体框架，重写 Agent Core，同时保留现有 HTTP、微信和小程序协议，让三端无需同步重做。

## 2. 已确认的产品决策

1. 选择“整体重写 Agent Core”，而不是仅在 `RagService` 外包装 LangGraph。
2. 保留现有 FastAPI 路径、微信交互方式、小程序 JWT 和主要响应字段。
3. 无可靠课程资料时，允许模型使用通用控制理论知识回答，但必须满足：
   - `answered_from_materials=false`；
   - `confidence=low`；
   - `sources=[]`；
   - 明确标记为通用知识回答；
   - 进入教师复核范围；
   - 不得生成课程文件名、页码或其他伪造引用。
4. 多轮上下文采用三级机制：近期消息窗口、会话摘要、带时间衰减的实体记忆。
5. 第一阶段公式工具使用 SymPy，覆盖传递函数化简、极点和零点、稳态误差、Routh 表及基础方程求解。
6. DeepSeek 仍是主模型；没有 Key 或主模型失败时保留确定性本地回退。
7. 第一阶段验收以工程兼容性、测试和可观测性为准，不宣称未经评测集验证的召回率或幻觉率指标。

## 3. 目标与非目标

### 3.1 目标

- 使用自定义 `StateGraph` 编排教学 Agent。
- 使用受控 ReAct 循环选择课程检索、控制计算和记忆召回工具。
- 显式限制工具调用次数、答案修复次数、节点超时和总执行时间。
- 建立答案核验与低置信回退路径。
- 通过 LangGraph checkpointer 保存线程状态并支持故障续跑。
- 保存近期对话、会话摘要和跨线程实体记忆。
- 记录每次运行和节点的耗时、Token、工具轨迹及错误分类。
- 拆分当前大文件，形成可独立测试的模块边界。
- 在替代实现验证完成后删除旧核心和无用文件。
- 保持无外部 API Key 的本地演示能力。

### 3.2 非目标

- 第一阶段不实现 BM25 + FAISS 双路召回、RRF 或外部 Reranker。
- 第一阶段不迁移到 PostgreSQL/pgvector。
- 第一阶段不强制把网页或小程序改成流式响应。
- 第一阶段不允许执行任意 Python 代码；公式工具只暴露白名单 SymPy 能力。
- 第一阶段不重做 Vue 管理后台和小程序视觉界面。
- 第一阶段不以图片中的 92% 召回率、30% 幻觉率下降或 38% Token 下降作为已达成指标。

## 4. 总体架构

```mermaid
flowchart TD
    API["FastAPI / 微信公众号 / 小程序 / 管理后台"] --> APP["AgentApplication"]
    APP --> LOAD["load_context"]
    LOAD --> ROUTE["route_intent"]
    ROUTE -->|课程相关| AGENT["ReAct agent"]
    ROUTE -->|非课程问题| GUARD["guarded_response"]
    AGENT -->|tool_calls| TOOLS["ToolNode"]
    TOOLS --> AGENT
    AGENT -->|形成草稿| DRAFT["draft_answer"]
    DRAFT --> VERIFY["verify_answer"]
    VERIFY -->|通过| FINAL["finalize"]
    VERIFY -->|首次失败| REPAIR["repair_answer"]
    REPAIR --> VERIFY
    VERIFY -->|再次失败| FALLBACK["fallback_answer"]
    GUARD --> FINAL
    FALLBACK --> FINAL
    FINAL --> MEMORY["update_memory"]
    MEMORY --> LOG["persist_log"]
    LOG --> END["END"]

    TOOLS --> RETRIEVAL["course_retrieval"]
    TOOLS --> MATH["control_math"]
    TOOLS --> RECALL["memory_recall"]
```

使用自定义 `StateGraph + ToolNode`，不直接依赖预制 Agent。原因是本项目必须明确控制课程边界、工具白名单、最大步数、渠道时限、核验重试和低置信回退。

## 5. 模块边界与目标目录

```text
ai_tutor/
├─ app.py
├─ api/
│  ├─ dependencies.py
│  ├─ schemas.py
│  └─ routes/
│     ├─ ask.py
│     ├─ materials.py
│     ├─ review.py
│     └─ analytics.py
├─ agent/
│  ├─ state.py
│  ├─ graph.py
│  ├─ service.py
│  ├─ nodes/
│  │  ├─ routing.py
│  │  ├─ reasoning.py
│  │  ├─ verification.py
│  │  ├─ finalization.py
│  │  └─ memory.py
│  └─ tools/
│     ├─ retrieval.py
│     ├─ control_math.py
│     └─ memory.py
├─ retrieval/
│  ├─ service.py
│  ├─ embeddings.py
│  ├─ ingestion.py
│  ├─ extractors.py
│  └─ chunking.py
├─ persistence/
│  ├─ database.py
│  ├─ repositories.py
│  ├─ analytics.py
│  └─ checkpoints.py
├─ integrations/
│  ├─ llm.py
│  ├─ wechat.py
│  └─ miniprogram.py
└─ observability.py
```

职责约束：

- `app.py` 只负责应用工厂、中间件、路由挂载和生命周期资源装配。
- `api/` 只做协议转换、认证、参数校验和 HTTP 错误映射，不包含 Agent 决策。
- `agent/` 只编排状态和工具，不直接拼写 SQL 或调用微信接口。
- `retrieval/` 负责资料抽取、分块、向量化及检索接口。
- `persistence/` 负责数据库连接、迁移、领域 Repository、分析查询和 checkpoint。
- `integrations/` 负责外部模型及渠道协议。
- `observability.py` 提供节点计时、轨迹记录和脱敏策略。

## 6. AgentState 与 RuntimeContext

### 6.1 AgentState

所有 checkpoint 字段必须能够安全序列化。状态包含：

- 会话：`messages`、`summary`。
- 请求：`question`、`channel`、`request_id`。
- 理解：`intent`、`topic`、`entities`。
- 证据：`retrieved_chunks`、`calculations`、`recalled_memories`。
- 控制：`step_count`、`retry_count`、`deadline`。
- 结果：`draft`、`verification`、`answer`、`sources`、`confidence`、`answered_from_materials`。
- 失败：`errors`、`fallback_reason`。

状态中只保存 chunk 标识、必要文本片段和结构化工具结果，不保存数据库连接、HTTP 客户端、模型实例或不可控的大对象。

### 6.2 RuntimeContext

运行时上下文包含：

- 已哈希用户标识和 `thread_id`；
- 渠道类型；
- 模型网关、Repository、Memory Store 和 Telemetry；
- 最大 6 次工具调用；
- 最大 1 次答案修复；
- 节点及总体截止时间；
- 可注入的测试时钟和故障桩。

原始 OpenID 不进入分析表、运行轨迹或跨线程记忆命名空间。

## 7. 节点与条件边

1. `normalize_input`：清理输入、限制长度、生成请求标识。
2. `load_context`：载入 thread checkpoint、会话摘要、近期消息和相关实体记忆。
3. `route_intent`：判断课程相关性、题型和知识点；非课程问题进入受限回复。
4. `agent`：模型基于状态决定调用工具还是形成答案草稿。
5. `tools`：通过 ToolNode 执行白名单工具；每次执行递增步数并检查预算。
6. `draft_answer`：将证据、计算结果和记忆整理为统一草稿。
7. `verify_answer`：执行确定性检查和受限模型核验。
8. `repair_answer`：仅在首次核验失败时修复答案。
9. `fallback_answer`：对超时、预算耗尽或二次核验失败生成受限低置信回答。
10. `finalize`：产生兼容现有 `AnswerResult` 的输出。
11. `update_memory`：更新摘要及实体记忆。
12. `persist_log`：写入问题、来源、反馈关联和运行轨迹。

条件边必须覆盖：课程/非课程、需要工具/形成草稿、核验通过/修复/回退、预算充足/耗尽及异常回退。任何图路径都必须到达 `END` 或返回明确的可重试错误，不允许无限循环。

## 8. 工具设计

### 8.1 course_retrieval

输入为查询、知识点和数量限制，输出结构化 chunk 列表。第一阶段复用当前 SQLite 全表向量相似度与 topic boost，但通过 `RetrievalService` 隔离实现，为后续 BM25、FAISS、RRF 和 Reranker 留出接口。

检索结果必须保留：`chunk_id`、`material_id`、文件名、定位信息、标题、知识点、得分及受长度限制的文本。答案来源只能从这组结果生成。

### 8.2 control_math

使用 SymPy 和白名单控制理论函数，首批支持：

- 有理传递函数化简；
- 极点、零点及稳定性初判；
- 终值定理相关的稳态误差计算；
- Routh 表构造及首列符号变化统计；
- 基础代数方程求解。

工具只接受结构化参数或经严格解析的数学表达式，禁止文件、网络、进程和任意 Python 执行。结果返回输入归一化、步骤、最终值、警告和 LaTeX 表示，便于核验和展示。

### 8.3 memory_recall

按用户哈希、thread 和当前问题召回会话摘要及实体。实体至少包括系统名称、参数、传递函数、已讨论知识点和稳定的学习偏好。临时闲聊和敏感身份信息不进入长期记忆。

## 9. 三级记忆

### 9.1 近期窗口

保留最近 8 轮用户与助手消息。工具原始输出只保留结构化摘要，避免 checkpoint 无界增长。

### 9.2 会话摘要

当消息超过 8 轮或估算上下文超过配置阈值时，摘要旧消息，仅保留最近窗口。摘要记录已确认的系统、参数、结论、未解决问题和引用过的资料，不保存模型内部推理。

### 9.3 实体记忆与时间衰减

跨线程实体使用用户哈希命名空间，字段包括：实体键、类型、结构化值、重要度、首次出现时间、最近出现时间和更新时间。

召回分数采用：

```text
score = semantic_similarity * importance * exp(-decay_rate * age_days)
```

同一实体再次出现时更新 `last_seen_at` 并合并值；用户明确纠正的信息覆盖旧值。低重要度且长期未使用的实体不会进入 prompt，但保留到配置的清理周期后再删除。

## 10. 持久化与数据库迁移

现有 `materials`、`chunks`、`questions`、`pending_answers`、`wechat_seen` 和 `rate_limit` 数据保持兼容。新增：

- `agent_runs`：run 标识、线程哈希、用户哈希、渠道、状态、最终路径、置信度、资料命中、工具次数、Token、总耗时、回退原因和时间。
- `agent_steps`：run 标识、节点、尝试次数、状态、耗时、脱敏输入输出摘要、错误类型和时间。
- `conversation_summaries`：线程哈希、摘要、摘要覆盖位置和更新时间。
- `conversation_entities`：用户哈希、实体键、类型、结构化值、重要度、首次/最近出现及更新时间。

LangGraph checkpoint 使用独立 SQLite 数据库文件，避免与业务 Repository 的事务和连接生命周期互相干扰。开发和当前轻量部署使用异步 SQLite checkpointer；未来生产迁移 pgvector 时再评估 PostgreSQL checkpointer。

所有迁移必须幂等；启动时只执行 schema 升级，不删除已有列和数据。回滚时旧服务仍能读取原有业务表。

## 11. 模型网关与本地模式

模型网关提供统一的异步接口，屏蔽 DeepSeek 和本地回退差异。DeepSeek 失败策略：

1. 对超时、429 和 5xx 做有限次数退避重试。
2. 达到重试上限后切换到确定性本地回退。
3. 本地回退可以根据检索证据组织答案；无证据时返回低置信学习建议。
4. 模型响应必须返回或转换成统一的工具调用、Token 使用和错误元数据。

实现阶段加入 LangGraph、SQLite checkpointer、LangChain 核心工具类型、SymPy 和 python-dotenv 的正式依赖，并移除对 `.codex_deps` 的特殊启动导入。

## 12. 渠道兼容

### 12.1 FastAPI 与小程序

- `/api/v1/ask` 保持现有请求和主要响应字段。
- 请求提供 JWT 时，从 token 确定用户；匿名兼容路径仍保留，但轨迹明确标记匿名来源。
- 第一阶段返回完整 JSON，不要求前端消费 LangGraph 流。
- 新增可选 `thread_id`；未提供时按渠道生成稳定默认 thread，旧客户端不受影响。

### 12.2 微信公众号

- 保持签名、AES、XML、去重、“帮助”“继续”和反馈行为。
- 同步等待窗口仍约 4.2 秒。
- 超时后 graph 继续执行并写 checkpoint；完成结果写入 pending answer。
- 回调执行与 pending 写入必须处理 graph 异常，不能让 done callback 未捕获异常。

### 12.3 管理后台

- 现有资料、审核、分析和导出 API 保持兼容。
- 新版 Vue 后台部署验证完成后删除 Jinja 模板和 CSS。
- `/admin` 保留地址并跳转到 Vue 管理后台入口。

## 13. 答案核验

核验由确定性检查和受限模型判断组成：

- 引用的 chunk 必须存在于本轮检索结果。
- 无资料回答不得出现课程文件名或页码。
- 公式工具结果通过代入、符号化简或专用算法结果再次验证。
- 回答必须与自动控制原理相关并覆盖用户问题。
- 作业型问题应提供思路和提示，避免直接代写完整答案。
- 工具错误不得被改写为确定性计算结论。

核验失败时只允许一次修复。再次失败、达到时间上限或缺少可恢复证据时进入低置信回退，并写入教师复核队列。

## 14. 错误处理

| 故障 | 行为 |
|---|---|
| 模型超时、429、5xx | 有限重试与退避，随后本地回退 |
| Embedding 或课程检索失败 | 记录故障，允许通用知识低置信回答 |
| 公式输入无法解析 | 返回结构化工具错误，Agent 追问参数或提供手工路径 |
| 核验首次失败 | 执行一次 repair |
| 核验再次失败 | 低置信回退并进入教师复核 |
| 工具步数或总时限耗尽 | 停止循环，根据已有证据生成受限答案 |
| Checkpoint 失败 | 请求失败并返回可重试错误，避免产生不可恢复的线程状态 |
| 问题日志写入失败 | 若答案已生成则返回答案并记录基础设施告警，不伪造日志成功 |

每个节点使用统一错误分类，不把异常文本直接暴露给学生。

## 15. 可观测性与隐私

每次运行记录：

- `run_id`、thread 哈希、用户哈希和渠道；
- 实际经过的节点路径；
- 每节点开始、结束、耗时、尝试次数和状态；
- 模型名、Token 数和回退情况；
- 工具名、结果状态及脱敏参数摘要；
- 最终置信度、资料命中、总耗时和回退原因。

不记录原始 OpenID、JWT、API Key、完整模型 prompt 或包含敏感内容的工具参数。问题正文沿用现有业务表的隐私规则；运行轨迹只存长度受限摘要。

## 16. 文件迁移与清理

### 16.1 第一批：明确生成物

在实现开始时删除可再生且已被忽略的：

- 根目录、`ai_tutor/` 和 `tests/` 下的 `__pycache__/`；
- `.pytest_cache/`；
- `.playwright-mcp/` 的历史日志、页面快照和截图。

### 16.2 第二批：确认的旧模型遗留

- 删除不参与项目运行的 `.claude/settings.local.json`。
- 删除没有任何代码或正式文档引用的 `scripts/section4_draft.md`。
- 先把 python-dotenv 纳入正式依赖并删除 `__main__.py` 的特殊路径逻辑，再删除 `.codex_deps/`。

### 16.3 第三批：迁移后旧核心

完成导入切换、数据兼容验证和全量测试后，删除被替代的顶层旧模块：

- `ai_tutor/rag.py`；
- `ai_tutor/llm.py`；
- `ai_tutor/embeddings.py`；
- `ai_tutor/storage.py`；
- `ai_tutor/models.py`。

`app.py` 保留文件名但缩减为应用装配。检索和渠道相关旧文件只有在对应新模块完整迁移后删除原路径。

### 16.4 前端模板清理

先建立 TypeScript/Vite 引用清单，再处理：

- 模板自带 README 和 CHANGELOG；
- 未被业务页面使用的 mock 数据；
- 未被静态路由、动态组件注册或业务页面使用的演示组件和图片；
- 完成清理后不再需要的 `frontend/scripts/clean-dev.ts`。

不直接运行现有 `clean-dev.ts`，因为它会机械修改路由、语言配置、组件注册和 changelog。每批删除后必须执行前端类型检查与生产构建。

### 16.5 旧管理页

Vue 后台验证完成后删除：

- `ai_tutor/templates/admin.html`；
- `ai_tutor/static/admin.css`。

同时让 `/admin` 跳转到 Vue 管理后台。删除前必须验证生产 Nginx 和开发环境均有有效目标地址。

### 16.6 明确保留

不得作为清理对象：

- `data/` 运行数据和上传资料；
- 项目 DOCX；
- Docker、Nginx、systemd 和部署脚本；
- 当前 Vue 的 `ai-tutor` 业务页面；
- 小程序三个页面及 API 客户端；
- 微信 AES、签名和 XML 行为；
- 任何尚未完成迁移验证的旧实现。

## 17. 测试策略

### 17.1 单元测试

- State reducer、路由条件和预算计算。
- 课程分类与低置信策略。
- SymPy 白名单解析和控制理论黄金用例。
- 会话摘要触发、实体合并和时间衰减。
- 引用、公式和课程边界的确定性核验。

### 17.2 图路径测试

- 检索后直接回答。
- 检索 + 公式工具的多步循环。
- 无资料通用知识低置信回答。
- 非课程问题拒答。
- 核验失败后修复成功。
- 二次核验失败回退。
- 工具预算耗尽。
- 模型、检索、公式和 checkpoint 故障注入。

### 17.3 契约与集成测试

- 现有 FastAPI JSON 包装及状态码。
- 微信明文和 AES 回调、去重、超时和“继续”。
- 小程序 JWT、历史、反馈、统计和建议。
- 资料上传、分块、删除和维度不匹配提示。
- 教师补充答案进入新 RetrievalService。
- SQLite schema 从现有数据库幂等升级。

### 17.4 最终验证

交付前必须完成：

1. `python -m unittest discover -s tests -v`。
2. 新增的 graph、memory 和 control math 测试全部通过。
3. 无 DeepSeek 和 DashScope Key 的本地模式通过。
4. 启动服务并检查 `/health`、`/health/ready`、`/admin`、`/api/v1/ask` 和微信回调。
5. 资料上传行为通过。
6. Vue TypeScript 检查与生产构建通过。
7. 仓库无指向已删除文件的 Python、TypeScript、Vite、Nginx 或 Docker 引用。
8. 导出、日志和 agent 轨迹中不存在原始 OpenID。

## 18. 分阶段交付与回滚

### M0：基线与安全清理

冻结现有 API 契约，记录测试基线，补正式依赖，删除第一批生成物和确认无引用的旧模型残留。

### M1：Agent 基础

加入 State、RuntimeContext、SQLite checkpointer、数据库迁移和 Telemetry 骨架，不切换生产问答入口。

### M2：工具层

实现课程检索适配、SymPy 控制计算和记忆召回工具及单元测试。

### M3：主图

实现 ReAct、课程路由、核验、修复、预算和回退路径。

### M4：三级记忆

实现近期窗口、摘要、实体存储和时间衰减，并验证 checkpoint 恢复。

### M5：渠道切换

让 API、公众号和小程序统一调用 `AgentApplication`；完成契约和超时测试。

### M6：旧核心退出

切换全部导入，删除旧核心、前端模板残留和旧管理页，执行全量回归与引用扫描。

### M7：发布验证

完成前后端构建、部署冒烟、隐私审计、文档和回滚说明。

每个里程碑都必须在 `GOAL.md` 记录目标、任务、验证命令和完成证据。任一里程碑失败时不得勾选完成，也不得删除其替代对象。M5 前可通过保留旧服务装配回滚；M5 后若发现严重问题，回滚应用入口并继续读取未被破坏的原业务表。

## 19. 验收标准

重构完成需同时满足：

- 问答主体由 LangGraph StateGraph 执行，不再由旧 `RagService` 编排。
- 三个工具可被 ReAct 受控调用，且不存在无限循环。
- 多轮追问能够使用近期上下文、摘要和实体记忆。
- 公众号超时可以续跑并通过“继续”取得结果。
- 无资料时的通用知识回答被明确标记为低置信且无伪造引用。
- 每个 run 和 step 有脱敏可观测数据。
- 现有接口、数据、微信安全模式和本地演示能力保持可用。
- 所有测试和前端构建通过。
- 清理目标无有效引用，保留项未被误删。
- `GOAL.md` 的 M0 至 M7 均有可复核完成证据。
