FROM python:3.11-slim

WORKDIR /app

# 系统依赖
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc libc6-dev && \
    rm -rf /var/lib/apt/lists/*

# Python 依赖
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 应用代码
COPY ai_tutor/ ai_tutor/
COPY data/ data/

# 环境变量（运行时通过 .env 或 docker-compose 注入）
ENV AI_TUTOR_DB=/app/data/ai_tutor.db
ENV AI_TUTOR_UPLOAD_DIR=/app/data/uploads
ENV LOG_FORMAT=json

EXPOSE 8001

CMD ["gunicorn", "-c", "gunicorn.conf.py", "ai_tutor.app:app"]
