# PostgreSQL + pgvector 迁移方案

## 背景

当前使用 SQLite 存储所有数据，向量搜索通过全表加载 + numpy 余弦相似度实现。
当数据量增大（>10k chunks），全表扫描将成为性能瓶颈。迁移到 PostgreSQL + pgvector 可以：

- 使用 pgvector 的 HNSW/IVFFlat 索引实现高效近似最近邻搜索
- 支持并发读写（SQLite 单写入者限制）
- 为后续多实例部署打基础

## 当前 SQLite Schema（5 张表）

```sql
materials    (id, name, source_file, file_type, uploaded_at)
chunks       (id, material_id, text, source_file, locator, title, topic, embedding[TEXT/JSON], created_at)
questions    (id, user_id_hash, question, answer, topic, confidence, answered_from_materials, sources[TEXT/JSON], feedback, created_at)
pending_answers (id, user_id_hash, question, payload, consumed, created_at)
wechat_seen  (msg_id, created_at)
```

关键差异：`chunks.embedding` 在 SQLite 中以 JSON 文本存储，在 PostgreSQL 中将使用 `vector` 列类型。

## 目标 PostgreSQL Schema

```sql
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE materials (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    source_file TEXT NOT NULL,
    file_type TEXT NOT NULL,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE chunks (
    id SERIAL PRIMARY KEY,
    material_id INTEGER NOT NULL REFERENCES materials(id) ON DELETE CASCADE,
    text TEXT NOT NULL,
    source_file TEXT NOT NULL,
    locator TEXT NOT NULL,
    title TEXT,
    topic TEXT NOT NULL,
    embedding vector(1536) NOT NULL,  -- DashScope text-embedding-v4 维度
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- HNSW 索引：高速近似最近邻搜索
CREATE INDEX idx_chunks_embedding ON chunks USING hnsw (embedding vector_cosine_ops);

CREATE TABLE questions (
    id SERIAL PRIMARY KEY,
    user_id_hash TEXT NOT NULL,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    topic TEXT NOT NULL,
    confidence TEXT NOT NULL,
    answered_from_materials BOOLEAN NOT NULL,
    sources JSONB NOT NULL DEFAULT '[]',
    feedback TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE pending_answers (
    id SERIAL PRIMARY KEY,
    user_id_hash TEXT NOT NULL,
    question TEXT NOT NULL,
    payload TEXT NOT NULL,
    consumed BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE wechat_seen (
    msg_id TEXT PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

## 迁移步骤

### 阶段 1：抽象存储层（不改变运行时）

1. 定义 `StoreBackend` Protocol，包含所有 `TutorRepository` 的公开方法
2. 让 `TutorRepository` 实现该 Protocol
3. 新增 `PostgresStore` 类（基于 psycopg2 或 asyncpg）
4. `storage.py` 中根据配置选择后端

### 阶段 2：实现 PostgresStore

```python
# storage.py 中新增
class PostgresStore:
    def __init__(self, dsn: str):
        self.dsn = dsn
        self.pool = ...  # 连接池

    def search_chunks(self, query_embedding, *, topic="其他", limit=5):
        # 使用 pgvector 原生查询代替全表扫描
        sql = """
            SELECT id, material_id, text, source_file, locator, title, topic,
                   1 - (embedding <=> %s::vector) AS score
            FROM chunks
            ORDER BY embedding <=> %s::vector
            LIMIT %s
        """
        ...
```

### 阶段 3：数据迁移脚本

```python
# scripts/migrate_sqlite_to_pg.py
# 1. 读取 SQLite 中所有数据
# 2. 写入 PostgreSQL（embedding 从 JSON 转为 vector）
# 3. 验证行数一致性
```

### 阶段 4：切换配置

在 `.env` 中新增：
```
DATABASE_URL=postgresql://user:pass@localhost:5432/ai_tutor
# 留空则使用 SQLite（开发模式）
```

`config.py` 中根据 `DATABASE_URL` 是否存在选择后端。

## 依赖变更

```txt
# requirements.txt 新增
psycopg2-binary>=2.9   # PostgreSQL 驱动
pgvector>=0.3          # pgvector Python 绑定
```

## 注意事项

- **开发环境保持 SQLite**：零配置，不需要本地 PostgreSQL
- **生产环境使用 PostgreSQL**：通过 `DATABASE_URL` 环境变量切换
- **向量维度固定**：DashScope text-embedding-v4 输出 1536 维，HashingEmbeddingClient 384 维 — 迁移前需统一
- **HNSW vs IVFFlat**：HNSW 查询更快但构建更慢，适合读多写少场景（本项目符合）
- **兼容性**：`PostgresStore` 和 `TutorRepository` 共用同一 Protocol，上层代码无需修改
