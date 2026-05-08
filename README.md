# AI智控 — 微信公众号《自动控制原理》AI 答疑助手

基于 RAG（检索增强生成）的轻量级教学辅助系统，将《自动控制原理》课程资料接入微信公众号，实现智能答疑、资料引用和学情统计。

## 功能特性

- **微信公众号集成** — 通过公众号消息回调自动回答学生提问
- **RAG 智能答疑** — 检索课程资料后生成带引用的精准回答
- **多格式资料入库** — 支持 PDF / PPTX 课件自动解析与向量化
- **管理后台** — 资料上传、问答记录查看、学情分析、CSV 导出
- **本地演示模式** — 无 API Key 时自动使用假模型，方便流程演示

## 项目结构

```
ai_tutor/
├── __main__.py        # 启动入口
├── app.py             # FastAPI 路由与应用工厂
├── rag.py             # RAG 核心服务（检索 + 生成）
├── storage.py         # SQLite 持久化与向量检索
├── embeddings.py      # DashScope 向量嵌入
├── llm.py             # DeepSeek 大语言模型客户端
├── chunking.py        # 文本切块与知识点分类
├── extractors.py      # PDF / PPTX 文本提取
├── ingestion.py       # 资料入库流水线
├── wechat.py          # 微信签名校验与 XML 解析
├── config.py          # 环境变量配置
├── models.py          # 数据模型定义
├── static/admin.css   # 管理后台样式
└── templates/admin.html  # 管理后台模板
```

## 快速启动

```bash
python -m venv .venv
source .venv/Scripts/activate  # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env           # Windows: copy .env.example .env
python -m ai_tutor
```

启动后访问：

- 管理后台：http://127.0.0.1:8000/admin
- 健康检查：http://127.0.0.1:8000/health

## 环境变量

在项目根目录创建 `.env` 文件（参考 `.env.example`）：

| 变量 | 说明 | 必填 |
|------|------|------|
| `WECHAT_TOKEN` | 公众号后台配置的 Token | 是 |
| `DEEPSEEK_API_KEY` | DeepSeek API Key | 否（缺省为演示模式） |
| `DASHSCOPE_API_KEY` | 阿里云百炼 DashScope API Key | 否（缺省为演示模式） |
| `AI_TUTOR_DB` | SQLite 数据库路径，默认 `data/ai_tutor.db` | 否 |
| `AI_TUTOR_UPLOAD_DIR` | 上传文件目录，默认 `data/uploads` | 否 |

## 公众号配置

1. 在公众号后台启用服务器配置。
2. URL 填写公网可访问地址，如 `https://你的域名/wechat/callback`。
3. Token 与 `.env` 中的 `WECHAT_TOKEN` 保持一致。
4. MVP 阶段建议选明文消息模式。

本地开发可用内网穿透工具将 `http://127.0.0.1:8000` 暴露为 HTTPS 地址。

## 测试

```bash
python -m unittest discover -s tests -v
```

测试覆盖：课程资料切块与知识点分类、有依据回答与无依据拒答、微信签名校验与 XML 解析、学情统计（不含个人 OpenID）。

## 后续规划

- 迁移至 PostgreSQL + pgvector
- 教师审核知识库补充流程
- 题库、作业解析与章节学习路径
- 小程序端接入
