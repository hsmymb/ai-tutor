# LangGraph 教学 Agent 运维手册

## 执行图

请求由 `AgentApplication` 进入同一张 StateGraph：

```text
normalize → load_context → route_intent
  ├─ off_course → guarded
  └─ course → agent ⇄ tools → collect_evidence
                    ↓
                  draft → verify → repair（最多一次）
                              ├─ finalize
                              └─ fallback
guarded / finalize / fallback → update_memory → persist
```

`agent` 最多发起 `AGENT_MAX_TOOL_STEPS` 次工具调用，默认 6 次。可用工具是课程检索、安全 SymPy 控制计算和记忆召回。核验检查引用和计算证据；失败时最多修复一次，随后进入可解释回退。整张图受 `AGENT_GRAPH_TIMEOUT_SECONDS` 限制。

## 数据与保留

- `AI_TUTOR_DB`：课程资料、分块、问题、反馈、公众号待取答案、摘要、实体与 telemetry。
- `LANGGRAPH_CHECKPOINT_DB`：LangGraph 线程检查点。它与业务库分离，可独立备份和轮换。
- `agent_runs`：每次请求的哈希用户/线程、渠道、路径、状态、工具数和耗时。
- `agent_steps`：节点、尝试次数、耗时、截断且脱敏的输入/输出摘要和错误类型。
- `conversation_summaries`：线程哈希对应的滚动摘要。
- `conversation_entities`：用户哈希对应的系统、参数、公式、知识点和偏好；召回时综合相关性、重要度和时间衰减。

默认保留最近 8 轮原始消息；更早消息进入摘要。实体保留期和衰减由 `AGENT_MEMORY_RETENTION_DAYS`、`AGENT_MEMORY_DECAY_RATE` 控制。OpenID 和 thread ID 在 telemetry、摘要索引与实体索引中均先做 SHA-256 哈希。

## 本地模式

不配置 `DEEPSEEK_API_KEY` 时使用 `DeterministicModelGateway`；不配置 `DASHSCOPE_API_KEY` 时使用本地哈希 embedding。因此健康检查、资料入库、图路由、工具、API 和渠道测试不依赖外部模型服务。

启动：

```powershell
conda run -n ass python -m ai_tutor
```

检查 `/health`、`/health/ready`、`/admin` 和 `/docs`。`/admin` 返回 307 并跳转至 `ADMIN_FRONTEND_URL`，不再提供 Jinja/Basic Auth 页面。

## 公众号超时与恢复

公众号在 `WECHAT_SYNC_TIMEOUT_SECONDS` 内等待图结果。超时不会取消后台任务；完成结果写入 `pending_answers`，用户发送“继续”即可取回。后台异常只缓存友好错误，不返回堆栈或供应商信息。公众号 thread ID 由 OpenID 哈希生成，可跨消息恢复检查点。

## 升级

1. 备份 `AI_TUTOR_DB` 和 `LANGGRAPH_CHECKPOINT_DB`。
2. 安装 `requirements.txt`，分别安装前端和小程序锁定依赖。
3. 运行后端全量测试、两个前端生产构建。
4. 在无 Key 环境完成健康、问答、资料、微信和 JWT 冒烟检查。
5. 滚动替换应用进程；`TutorRepository.initialize()` 和 checkpointer `setup()` 会幂等创建新表。

## 回滚

代码回滚到 LangGraph 切换前的应用提交时，不要回滚或删除业务 SQLite 文件。旧程序会忽略新增的 `agent_runs`、`agent_steps`、`conversation_summaries` 和 `conversation_entities` 表。独立 checkpoint 文件可保留供再次升级，也可在确认不再需要会话恢复后归档。回滚前后都应先复制数据库文件，并验证 `/health` 和一条只读查询。

## 故障定位

- `status=timeout`：检查模型延迟、工具循环和 `AGENT_GRAPH_TIMEOUT_SECONDS`。
- `fallback_reason=tool_budget_exhausted`：检查模型是否重复调用工具及工具输出是否有效。
- `question_log_failed`：检查业务 SQLite 可写性和磁盘空间。
- `/health/ready` 非 ready：按返回的数据库或上传目录问题处理。
- 公众号持续要求“继续”：检查后台任务日志和 `pending_answers`，不要扩大同步窗口超过微信平台限制。
