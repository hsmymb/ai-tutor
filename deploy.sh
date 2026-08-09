#!/bin/bash
set -euo pipefail

# AI智控 生产部署脚本
# 用法: ./deploy.sh [--no-build]

BUILD_FRONTEND=true
if [[ "${1:-}" == "--no-build" ]]; then
    BUILD_FRONTEND=false
fi

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$PROJECT_DIR"

echo "=== Pull latest code ==="
git pull

echo "=== Install Python dependencies ==="
source venv/bin/activate
pip install -r requirements.txt

if $BUILD_FRONTEND; then
    echo "=== Build frontend ==="
    cd frontend
    pnpm install
    pnpm build
    cd "$PROJECT_DIR"
fi

echo "=== Restart services ==="
sudo systemctl restart ai-tutor
sudo systemctl reload nginx

echo "=== Deploy complete ==="
systemctl status ai-tutor --no-pager
