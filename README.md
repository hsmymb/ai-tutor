# AI智控 — 《自动控制原理》AI 答疑助手

基于 RAG（检索增强生成）的教学辅助系统，将课程资料接入微信公众号和小程序，实现智能答疑、教师审核、学情分析。

## 功能特性

- **微信公众号集成** — 消息回调自动回答，支持安全模式加解密
- **微信小程序** — UniApp + Vue3 聊天界面，JWT 认证，历史记录与反馈
- **RAG 智能答疑** — 检索课程资料后生成带引用的精准回答，低置信度标记供教师复核
- **教师审核工作流** — 低置信问题一键补充答案，自动入库供后续引用
- **多格式资料入库** — PDF / PPTX 自动解析、分块、向量化
- **Vue3 管理后台** — 仪表盘统计、趋势图表、话题分布、学生预警、CSV 导出
- **结构化日志** — JSON 格式请求日志，便于线上排查
- **本地演示模式** — 无 API Key 时自动使用 echo 模型，方便流程演示

## 项目结构

```
教学助手/
├── ai_tutor/                  # Python 后端 (FastAPI)
│   ├── app.py                 # 应用工厂、路由、lifespan
│   ├── rag.py                 # RAG 核心服务
│   ├── storage.py             # SQLite 持久化与向量检索
│   ├── embeddings.py          # DashScope / 本地哈希 embedding
│   ├── llm.py                 # DeepSeek / echo LLM 客户端
│   ├── chunking.py            # 文本切块与 8 大知识点分类
│   ├── extractors.py          # PDF / PPTX 文本提取
│   ├── ingestion.py           # 资料入库流水线
│   ├── wechat.py              # 微信签名、XML、消息加解密
│   ├── wx_miniprogram.py      # 小程序 code2session + token 缓存
│   ├── logging_config.py      # 结构化日志配置
│   ├── config.py              # 环境变量配置
│   └── models.py              # 数据模型
├── frontend/                  # Vue3 + Element Plus 管理后台
│   └── src/
│       ├── api/ai-tutor/      # 类型安全的 API 客户端
│       ├── views/ai-tutor/    # 问答、资料、分析、预警 4 个页面
│       └── types/api/         # TypeScript 类型定义
├── miniprogram/               # 微信小程序 (UniApp + Vue3)
│   └── pages/                 # 聊天、历史、我的 3 个 Tab
├── tests/                     # 56 个测试（API + storage + crypto + core + LaTeX）
├── docs/                      # pgvector 迁移方案等文档
├── .env.example               # 环境变量模板
└── requirements.txt           # Python 依赖
```

## 快速启动

### 后端

```bash
python -m venv .venv
source .venv/Scripts/activate   # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env             # 编辑 .env 填入 API Key
python -m ai_tutor               # 启动在 http://localhost:8001
```

### 前端

```bash
cd frontend
pnpm install
pnpm dev                         # 启动在 http://localhost:5173
```

启动后访问：

- 管理后台：http://localhost:5173/ai-tutor/qa
- 旧版管理页：http://localhost:8001/admin（Basic Auth）
- 健康检查：http://localhost:8001/health
- API 文档：http://localhost:8001/docs

## 环境变量

参考 `.env.example`，主要配置项：

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `DEEPSEEK_API_KEY` | DeepSeek API Key（空则用 echo 模式） | 空 |
| `DEEPSEEK_MODEL` | DeepSeek 模型名 | `deepseek-chat` |
| `DASHSCOPE_API_KEY` | 阿里云百炼 API Key（空则用本地哈希） | 空 |
| `WECHAT_TOKEN` | 公众号后台 Token | `change-me` |
| `JWT_SECRET` | API 认证密钥（生产环境必须修改） | `change-me-jwt-secret` |
| `ADMIN_USERNAME` | 管理员用户名 | `admin` |
| `ADMIN_PASSWORD_HASH` | 管理员密码 bcrypt 哈希（生产环境必须配置） | 空 |
| `MINIPROGRAM_APPID` | 微信小程序 AppID | 空 |
| `MINIPROGRAM_SECRET` | 微信小程序 Secret | 空 |
| `LOG_FORMAT` | 日志格式 `json` 或 `text` | `json` |
| `ENV` | 运行环境 `development` 或 `production` | `development` |
| `MAX_UPLOAD_SIZE` | 上传文件大小限制（字节） | `52428800` (50MB) |
| `CONFIDENCE_THRESHOLD` | 检索置信度阈值 | `0.18` |
| `TOPIC_BOOST` | 话题匹配加分 | `0.08` |
| `THREAD_POOL_WORKERS` | 线程池大小 | `4` |
| `RATE_LIMIT_MAX_REQUESTS` | 限流窗口内最大请求数 | `20` |
| `RATE_LIMIT_WINDOW_SECONDS` | 限流窗口大小（秒） | `60` |
| `INGESTION_EMBEDDING_WORKERS` | 导入时嵌入计算并发数 | `4` |

## 测试

```bash
python -m unittest discover -s tests -v
```

56 个测试覆盖：FastAPI 端点集成（TestClient）、storage CRUD、WeChatCrypto 加解密、RAG 检索生成、LaTeX 公式转换、学情统计。

## 架构

- **后端**：FastAPI + SQLite + numpy 余弦相似度检索
- **前端**：Vue 3.5 + Element Plus + ECharts 6 + TailwindCSS 4 + Vite 7
- **小程序**：UniApp + Vue 3，3 个 Tab 页（聊天/历史/我的）
- **认证**：JWT Bearer（API v1）+ HTTP Basic Auth（旧版 admin）
- **向量搜索**：全表扫描 + numpy 余弦相似度（规划迁移至 pgvector）

## 后续规划

- [ ] PostgreSQL + pgvector 迁移（方案见 `docs/pgvector-migration-plan.md`）
- [ ] 题库、作业解析与章节学习路径
- [ ] 微信消息安全模式对接
- [ ] 小程序 AppID 配置后联调
