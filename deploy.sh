#!/usr/bin/env bash
# Deploy trên VPS: kéo code mới, build lại, đợi app chạy rồi báo kết quả.
# Chạy trên VPS: ./deploy.sh  (hoặc từ VS Code: Run Task > Deploy VPS)
set -euo pipefail

cd "$(dirname "$0")"
COMPOSE=(docker compose --env-file .env.vps -f docker-compose.vps.yml)

if [ ! -f .env.vps ]; then
    echo "Thiếu .env.vps trong $(pwd). Tạo file này trước (xem hướng dẫn deploy)." >&2
    exit 1
fi

echo "==> Kéo code mới"
git pull --ff-only

echo "==> Build và khởi động lại"
"${COMPOSE[@]}" up -d --build

echo "==> Đợi app chạy"
for _ in $(seq 1 45); do
    if "${COMPOSE[@]}" exec -T app python -c \
        "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/auth/config', timeout=3)" \
        >/dev/null 2>&1; then
        docker image prune -f >/dev/null 2>&1 || true
        echo ""
        echo "Deploy OK: $(git log --oneline -1)"
        exit 0
    fi
    sleep 2
done

echo ""
echo "Deploy LỖI: app không lên sau 90 giây. 20 dòng log cuối:" >&2
"${COMPOSE[@]}" logs --tail=20 app >&2
exit 1
