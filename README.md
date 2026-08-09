# AI智控 — LangGraph 自动控制原理教学 Agent

面向《自动控制原理》课程的多渠道教学助手。后端以 LangGraph 编排受控 ReAct 流程，统一服务 FastAPI、微信公众号和 UniApp 微信小程序；教师可通过 Vue 管理后台维护课程资料、复核答案并查看聚合学情。

## 核心能力

- LangGraph 有界推理：课程相关性路由、最多 6 次工具调用、答案核验、一次修复及故障回退。
- 课程资料检索：PDF/PPTX 提取、分块、本地 SQLite 向量检索和来源引用。
- 控制理论计算：白名单 SymPy 工具支持传递函数、极点零点、稳态误差、Routh 表和基础方程。
- 三级记忆：最近 8 轮消息、滚动摘要、带重要度和时间衰减的实体记忆。
- 渠道一致性：API、公众号同步窗口与“继续”取回、小程序稳定 thread ID。
- 可观测与隐私：节点级运行轨迹、失败类型和耗时；OpenID、线程标识和密钥不以原文写入统计轨迹。
- 离线演示：未配置 DeepSeek/DashScope Key 时自动使用确定性模型和本地哈希向量。

## 目录结构

```text
ai_tutor/
├── agent/                 # StateGraph、节点、状态、服务和工具
├── api/                   # 认证、中间件、限流和拆分后的路由
├── integrations/          # DeepSeek、微信公众号、小程序适配
├── persistence/           # 业务仓储、统计仓储、迁移和 checkpointer
├── retrieval/             # 抽取、切块、embedding、检索与入库
├── app.py                 # FastAPI 依赖装配与生命周期
└── observability.py       # 脱敏 Agent telemetry
frontend/                  # Vue 3 管理后台
miniprogram/               # UniApp 微信小程序
tests/                     # 单元、图路径、API、渠道、隐私测试
```

## 快速启动

推荐使用已有 Conda 环境：

```powershell
conda activate ass
pip install -r requirements.txt
Copy-Item .env.example .env
python -m ai_tutor
```

无 Conda 环境时可使用 `.venv`。服务默认监听 `http://127.0.0.1:8001`：

- 健康检查：`/health`、`/health/ready`
- OpenAPI：`/docs`
- 管理入口：`/admin`，跳转至 Vue 的 `/ai-tutor/qa`
- 学生问答：`POST /api/v1/ask`
- 微信回调：`/wechat/callback`

管理后台：

```powershell
Set-Location frontend
npm install
npm run dev
```

微信小程序生产构建：

```powershell
Set-Location miniprogram
npm install
npm run build:mp-weixin
```

## 配置

完整模板见 `.env.example`。关键变量：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `DEEPSEEK_API_KEY` | 空 | 空值启用确定性本地模型 |
| `DASHSCOPE_API_KEY` | 空 | 空值启用本地哈希 embedding |
| `LANGGRAPH_CHECKPOINT_DB` | `data/langgraph_checkpoints.db` | 会话检查点数据库 |
| `AGENT_MAX_TOOL_STEPS` | `6` | 单次图运行的工具预算 |
| `AGENT_MAX_REPAIRS` | `1` | 核验失败后的最大修复次数 |
| `AGENT_RECENT_TURNS` | `8` | 保留的最近对话轮数 |
| `AGENT_GRAPH_TIMEOUT_SECONDS` | `45.0` | 整体图超时 |
| `ADMIN_FRONTEND_URL` | `/ai-tutor/qa` | `/admin` 跳转目标 |
| `WECHAT_SYNC_TIMEOUT_SECONDS` | `4.2` | 公众号同步回答窗口 |
| `JWT_SECRET` | 开发默认值 | 生产环境必须替换 |

## 验证

```powershell
conda run -n ass python -m unittest discover -s tests -v
Set-Location frontend; npm run build
Set-Location ..\miniprogram; npm run build:mp-weixin
```

详细运行、数据保留和回滚说明见 [LangGraph 运维手册](docs/langgraph-operations.md)。

## 当前边界

- 向量检索仍使用 SQLite 全表扫描和余弦相似度；迁移建议见 `docs/pgvector-migration-plan.md`。
- 仅支持可复制文本的 PDF 和 `.pptx`；扫描 PDF 需先 OCR，旧 `.ppt` 需先转换。
- 未通过独立评测集验证前，不宣称固定召回率、幻觉率或 Token 降幅。
