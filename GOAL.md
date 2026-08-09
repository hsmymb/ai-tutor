# 项目持续优化目标

## 当前主线：v1.0 — LangGraph 教学 Agent Core 重构

目标：在保留现有 FastAPI、微信公众号、微信小程序、Vue 管理后台、SQLite 数据和本地演示模式的前提下，以 LangGraph 重写问答主体，加入受控 ReAct、课程检索、SymPy 控制计算、答案核验、三级记忆、失败回退和节点级可观测性。

详细设计：[LangGraph 教学 Agent Core 重构设计](docs/superpowers/specs/2026-08-07-langgraph-agent-core-design.md)

### M0 — 基线与安全清理

- [x] 固化现有 API、微信和小程序响应契约
- [x] 记录后端测试与前端构建基线
- [x] 将 LangGraph、SQLite checkpointer、SymPy、python-dotenv 等加入正式依赖
- [x] 清理 `__pycache__`、`.pytest_cache`、旧 Playwright 产物及确认无引用的旧模型残留
- [x] 保留工作区已有功能改动，不覆盖未提交文件
- 验收：旧测试全部通过，前端生产构建通过，服务健康检查正常
- 证据：提交 `e7a150e`；2026-08-07 最终后端 97 项测试、Vue 与小程序生产构建均通过。

### M1 — Agent 基础

- [x] 建立 `AgentState`、`RuntimeContext` 和统一 `AgentApplication`
- [x] 建立自定义 `StateGraph` 骨架与条件边
- [x] 接入独立 SQLite checkpointer
- [x] 增加 `agent_runs`、`agent_steps`、会话摘要和实体记忆迁移
- [x] 建立脱敏 Telemetry
- 验收：最小图可执行、保存、恢复，并能在无外部 API Key 时运行
- 证据：提交 `81520f5`、`4cb79c8`、`e7263a7`；`test_agent_graph` 与 `test_agent_persistence` 通过。

### M2 — 工具层

- [x] 实现 `course_retrieval` 工具并适配当前 SQLite 检索
- [x] 实现白名单 SymPy `control_math` 工具
- [x] 覆盖传递函数、极点/零点、稳态误差、Routh 表和基础方程
- [x] 实现 `memory_recall` 工具
- 验收：工具单元测试、数学黄金用例和错误输入测试全部通过
- 证据：提交 `6d09438`、`e4a5b6f`、`76b99b4`；`test_agent_tools`、`test_control_math` 全部通过。

### M3 — 主执行图

- [x] 实现课程相关性和题型路由
- [x] 实现 ReAct 工具循环及最大 6 步预算
- [x] 实现草稿生成、引用/公式核验和一次修复
- [x] 实现模型、检索、工具、超时和预算耗尽回退
- [x] 无课程资料回答标记为通用知识、低置信且无伪造引用
- 验收：所有主要图路径和故障注入测试通过
- 证据：提交 `b592550`、`6c095cc`、`e7263a7`；六类图路径、预算耗尽和二次核验失败测试通过。

### M4 — 三级记忆

- [x] 保留最近 8 轮消息
- [x] 超过阈值时生成会话摘要
- [x] 提取并合并系统、参数、公式、知识点和学习偏好实体
- [x] 按语义相关度、重要度和时间衰减召回实体
- [x] 确保原始 OpenID 不进入记忆和轨迹
- 验收：多轮追问、摘要压缩、实体纠正、衰减和隐私测试通过
- 证据：`test_agent_memory` 四项策略测试及 `test_privacy_audit` 业务库/checkpoint 二进制扫描通过。

### M5 — 渠道切换

- [x] `/api/v1/ask` 切换至 `AgentApplication`
- [x] 微信公众号接入 graph，保持约 4.2 秒同步窗口和“继续”机制
- [x] 小程序保持 JWT、历史、反馈、统计和建议行为
- [x] 教师补充答案进入新 RetrievalService
- [x] 保持现有 JSON/XML 兼容
- 验收：API、微信公众号、小程序和管理后台契约测试通过
- 证据：提交 `de5cde6`、`92b4b20`；API 契约、公众号超时/恢复/加密回调测试及小程序构建通过。

### M6 — 旧核心退出与项目清理

- [x] 切换全部 Python 和 TypeScript 引用
- [x] 删除已被替代的旧 RAG、LLM、embedding、storage 和 models 顶层模块
- [x] 删除 `.codex_deps` 特殊依赖目录及启动绕行逻辑
- [x] 清理未使用的前端模板文档、mock、演示组件和图片
- [x] Vue 后台验证后删除旧 Jinja 管理页，保留 `/admin` 跳转
- [x] 删除清理完成后不再需要的 `frontend/scripts/clean-dev.ts`
- 验收：全仓引用扫描无失效路径，后端测试和前端构建通过
- 证据：提交 `4bb5b8b`、`2247585`；清理证据见 `docs/cleanup/frontend-unused-files.md`，删除后逐组构建通过。

### M7 — 发布验证

- [x] 运行后端全量测试和无 Key 本地模式测试
- [x] 检查 `/health`、`/health/ready`、`/admin`、`/api/v1/ask`、资料上传和微信回调
- [x] 完成前端类型检查与生产构建
- [x] 审计日志、导出和 Agent 轨迹中的 OpenID 与密钥泄漏
- [x] 更新 README、部署说明和回滚步骤
- 验收：全部检查有命令输出或测试报告作为完成证据
- 证据：2026-08-07 `unittest discover` 为 97/97；Vue 和 UniApp 构建退出码 0；真实无 Key Uvicorn 冒烟得到 health/ready 200、admin 307、ask/upload/history/微信签名回调 200。

### v1.0 工作规则

1. 每个里程碑开始前先补测试或契约基线，完成后运行对应验证。
2. 替代模块未验证前不得删除旧实现；失败阶段不得勾选完成。
3. 只提交当前里程碑相关文件，不夹带现有工作区中的无关改动。
4. 保持 DeepSeek/DashScope 无 Key 时的本地演示能力。
5. 不暴露原始微信 OpenID、JWT、API Key 或包含敏感内容的完整轨迹。
6. 第一阶段不宣称未经独立评测集验证的召回率、幻觉率或 Token 降幅。

---

## 历史主线：v0.7 — 功能增强（面向真实课堂使用）

## 终极目标

让 AI智控 达到可以上线给学生真实使用的状态。

### P1 — 高影响力功能（教师 + 学生体验）

- [x] **课程资料覆盖度分析仪表盘**
  - 后端新增 `topic_coverage()` 方法 + `GET /api/v1/dashboard/coverage` 端点
  - 前端分析页面新增覆盖度表格：每个话题按置信度分色，含进度条显示覆盖率
  - 新增 CoverageItem TypeScript 类型 + API 客户端 + 52 个测试通过

- [x] **教师批量审核工作流**
  - 后端：`unanswered()` 支持话题筛选，新增 `batch_dismiss()` 方法 + `POST /api/v1/review/batch-dismiss` 端点
  - 前端：待复核表格新增多选 checkbox、话题筛选下拉框、批量忽略按钮
  - 52 个测试通过

- [x] **"答案来源"透明面板**
  - 小程序回答下方新增可展开"参考来源"区域（文件名、页码、标题）
  - 低置信/非课程资料回答显示橙色警告横幅
  - 52 个测试通过

### P2 — 智能化 + 分析增强

- [x] **相似问题推荐（"其他同学还问了"）**
  - `questions` 表新增 `embedding` 列 + 迁移脚本
  - `log_question()` 存储问题向量，`similar_questions()` 方法实现向量检索
  - `AnswerResult` 新增 `similar_questions` 字段，回答时自动附带推荐
  - 新增 `GET /api/v1/similar-questions` 端点
  - 小程序回答气泡下方显示"其他同学还问了"可点击推荐
  - 53 个测试通过

- [x] **负反馈问题专项复核**
  - 后端：`questions` 表新增 `feedback_notes` 列 + 迁移脚本
  - 新增 `negative_feedback_questions()`、`update_feedback_notes()`、`feedback_by_topic()` 方法
  - 新增 3 个 API 端点：负反馈列表、更新备注、按话题反馈统计
  - 前端 QA 页面新增"低置信/负反馈"双标签切换 + 教师备注对话框
  - 前端分析页面新增按话题正/负反馈对比表格（含好评率）
  - 53 个测试通过

- [x] **导出教学周报**
  - 后端新增 `teaching_report()` 方法 + `GET /api/v1/export/report?from=&to=` 端点
  - 报告内容：活跃学生数、问题数、资料命中率、话题分布、Top10 高频问题、反馈汇总
  - 前端分析页面新增日期范围选择器 + "生成报告"按钮 + 报告弹窗展示
  - 53 个测试通过

### P3 — 学生体验提升

- [x] **小程序 LaTeX 渲染升级**
  - 新增 `convertLatex()` 函数：支持分数、上下标、根号、希腊字母、运算符等控制理论常用符号
  - 块级公式带蓝色左边框高亮显示，行内公式带背景色
  - 支持有序列表、分割线、解题折叠（details/summary）
  - 53 个测试通过

- [x] **每日学习打卡 + 激励机制**
  - 后端新增 `user_streak()` 方法（从 questions 表计算连续天数、本周统计）+ `GET /api/v1/user/streak` 端点
  - 小程序"我的"页面新增学习打卡区域：连续天数、活跃天数、本周提问、本周话题数
  - 53 个测试通过

- [x] **智能问题推荐**
  - 后端新增 `question_suggestions()` 方法（分析用户历史，识别薄弱话题，推荐示例问题）+ `GET /api/v1/suggestions` 端点
  - 小程序首页示例问题改为个性化推荐（显示推荐理由标签）
  - 53 个测试通过

## 工作规则

1. 每次只改一个任务，改完跑 `python -m unittest discover -s tests -v`，确认全部测试通过
2. 测试通过后在 GOAL.md 标记完成
3. 每次修改写清楚改了什么、为什么
4. 不要破坏已有功能，不要引入对云 API 的硬依赖（保持 demo mode 可用）
5. 新增端点需要在 `tests/test_api.py` 中添加对应测试
