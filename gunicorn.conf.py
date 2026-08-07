# gunicorn 配置文件
# 用法: gunicorn -c gunicorn.conf.py ai_tutor.app:app

import os
import multiprocessing

# 绑定地址
bind = os.getenv("GUNICORN_BIND", "0.0.0.0:8001")

# Worker 数量（默认 CPU 核心数 * 2 + 1）
workers = int(os.getenv("GUNICORN_WORKERS", min(multiprocessing.cpu_count() * 2 + 1, 4)))

# Worker 类型（uvicorn 兼容异步）
worker_class = "uvicorn.workers.UvicornWorker"

# 超时
timeout = int(os.getenv("GUNICORN_TIMEOUT", "30"))
graceful_timeout = 10

# 日志
accesslog = "-"
errorlog = "-"
loglevel = os.getenv("GUNICORN_LOG_LEVEL", "info")

# 进程名
proc_name = "ai-tutor"
