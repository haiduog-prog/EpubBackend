#!/bin/sh
# Khởi tạo repo F-Droid lần đầu, giữ cấu hình khớp env, rồi theo dõi /fdroid/incoming.
set -eu

FDROID_DIR=/fdroid
INCOMING="$FDROID_DIR/incoming"
REPO_NAME="${FDROID_REPO_NAME:-EpubBackend apps}"
REPO_DESC="${FDROID_REPO_DESCRIPTION:-}"
POLL_SECONDS=20

log() { printf '[fdroid] %s\n' "$*"; }

if [ -z "${FDROID_REPO_URL:-}" ]; then
    log "THIEU FDROID_REPO_URL (vi du https://example.com/fdroid/repo). Dat trong .env.vps roi restart. Dich vu dang nghi."
    while true; do sleep 3600; done
fi
REPO_URL="${FDROID_REPO_URL%/}"

cd "$FDROID_DIR"
mkdir -p "$INCOMING" "$FDROID_DIR/repo" "$FDROID_DIR/archive" "$FDROID_DIR/metadata"

# Ghi `key: 'value'` vào config.yml, thay dòng đang hoạt động cùng tên (dòng comment giữ nguyên).
set_config() {
    key="$1"
    value="$2"
    escaped=$(printf '%s' "$value" | sed "s/'/''/g")
    sed -i "/^${key}:/d" config.yml
    printf "%s: '%s'\n" "$key" "$escaped" >> config.yml
}

if [ ! -f config.yml ]; then
    log "Chua co config.yml: chay fdroid init (sinh khoa ky repo)"
    if ! fdroid init --no-prompt --keystore "$FDROID_DIR/keystore.p12"; then
        log "fdroid init that bai"
        rm -f config.yml
        exit 1
    fi
    if [ ! -f keystore.p12 ] || [ ! -f config.yml ]; then
        log "fdroid init khong tao du keystore.p12 va config.yml"
        rm -f config.yml
        exit 1
    fi
    printf 'archive_older: 3\n' >> config.yml
    log "============================================================"
    log "QUAN TRONG: sao luu $FDROID_DIR/keystore.p12 va config.yml (thu muc fdroid/ tren VPS)."
    log "Mat hai file nay thi moi nguoi dung phai them lai repo voi khoa moi."
    log "============================================================"
fi

# Luôn đồng bộ theo env để đổi domain chỉ cần restart.
set_config repo_url "$REPO_URL"
set_config repo_name "$REPO_NAME"
if [ -n "$REPO_DESC" ]; then
    set_config repo_description "$REPO_DESC"
fi
chmod 600 config.yml keystore.p12 2>/dev/null || true

print_fingerprint() {
    fp=$(grep -o 'fingerprint=[0-9A-Fa-f]*' repo/index.html 2>/dev/null | head -n 1 | cut -d= -f2 || true)
    if [ -n "$fp" ]; then
        log "Fingerprint repo (SHA-256): $fp"
        log "Link them repo: $REPO_URL?fingerprint=$fp"
    else
        log "Chua doc duoc fingerprint tu repo/index.html"
    fi
}

run_update() {
    if fdroid update --create-metadata; then
        log "fdroid update xong"
        print_fingerprint
        return 0
    fi
    log "fdroid update LOI (se thu lai khi co APK moi)"
    return 1
}

process_incoming() {
    moved=0
    for apk in "$INCOMING"/*.apk; do
        [ -f "$apk" ] || continue
        if command -v apksigner >/dev/null 2>&1 && ! apksigner verify "$apk" >/dev/null 2>&1; then
            log "APK khong hop le, chuyen vao incoming/rejected: $(basename "$apk")"
            mkdir -p "$INCOMING/rejected"
            mv -f "$apk" "$INCOMING/rejected/" || true
            continue
        fi
        if mv -f "$apk" "$FDROID_DIR/repo/"; then
            log "Nhan APK: $(basename "$apk")"
            moved=1
        else
            log "Khong chuyen duoc $(basename "$apk") vao repo/"
        fi
    done
    if [ "$moved" -eq 1 ]; then
        run_update || true
    fi
}

# Chạy một lần khi khởi động: repo rỗng vẫn sinh index để Caddy có gì để phục vụ.
run_update || true

log "Theo doi $INCOMING moi ${POLL_SECONDS}s"
while true; do
    find "$INCOMING" -maxdepth 1 -name '*.tmp' -mmin +60 -delete 2>/dev/null || true
    process_incoming || log "process_incoming loi, tiep tuc"
    sleep "$POLL_SECONDS"
done
