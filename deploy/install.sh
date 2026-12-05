#!/usr/bin/env bash
# Cài đặt / cấu hình lại QLVB trên Ubuntu Server (22.04 / 24.04).
#
#   Có người ngồi gõ:   sudo bash deploy/install.sh
#   Tự động (AI agent, CI, script):
#     sudo QLVB_DOMAIN=vanban.example.com CLOUDFLARE_TUNNEL_TOKEN=... bash deploy/install.sh --khong-hoi
#
# Chế độ không hỏi được bật khi có --khong-hoi, khi QLVB_KHONG_HOI=1, hoặc khi không có terminal.
# Mọi giá trị lấy theo thứ tự: biến môi trường → .env cũ → mặc định. Xem AGENTS.md để biết danh sách biến.
# Chạy lại bao nhiêu lần cũng được (idempotent): giữ SECRET_KEY, token, cấu hình Hermes và dữ liệu.
set -euo pipefail

cd "$(dirname "$0")/.."
DU_AN="$(pwd)"
ENV_FILE="$DU_AN/.env"
APP_UID=1000
FILE_TK_QUAN_TRI=/root/qlvb-tai-khoan-quan-tri.txt

KHONG_HOI="${QLVB_KHONG_HOI:-0}"
for a in "$@"; do
  case "$a" in
    --khong-hoi|-y|--yes) KHONG_HOI=1 ;;
    -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
    *) printf 'Tham số không hợp lệ: %s\n' "$a" >&2; exit 2 ;;
  esac
done
[[ -t 0 ]] || KHONG_HOI=1

buoc() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
canh() { printf '\033[1;33m[!]\033[0m %s\n' "$*"; }
loi()  { printf '\033[1;31m[x]\033[0m %s\n' "$*" >&2; echo "QLVB_KET_QUA=LOI" >&2; exit 1; }

[[ $EUID -eq 0 ]] || loi "Cần chạy bằng sudo: sudo bash deploy/install.sh"

# Giá trị trong .env cũ (nếu có)
cu() { [[ -f "$ENV_FILE" ]] && grep -E "^$1=" "$ENV_FILE" | tail -1 | cut -d= -f2- || true; }
# hoi BIEN "Câu hỏi" "mặc định": chế độ không hỏi thì lấy luôn mặc định
hoi() {
  local tra_loi=""
  [[ "$KHONG_HOI" == 1 ]] || read -rp "$2 [${3}]: " tra_loi
  printf -v "$1" '%s' "${tra_loi:-$3}"
}
dong_y() { # dong_y "Câu hỏi" → mặc định Có
  local ok=""
  [[ "$KHONG_HOI" == 1 ]] && return 0
  read -rp "$1 [Y/n]: " ok
  [[ "${ok:-Y}" =~ ^[Yy]$ ]]
}
# Biến môi trường (kể cả rỗng) → .env cũ → mặc định
lay() { local k="$1" md="${2-}"; if [[ -n "${!k+x}" ]]; then printf '%s' "${!k}"; else local v; v="$(cu "$k")"; printf '%s' "${v:-$md}"; fi; }

# ------------------------------------------------------------------ Docker
if ! command -v docker >/dev/null || ! docker compose version >/dev/null 2>&1; then
  canh "Chưa có Docker / Docker Compose."
  dong_y "Cài từ kho Ubuntu (apt install docker.io docker-compose-v2)?" || loi "Cài Docker rồi chạy lại script."
  export DEBIAN_FRONTEND=noninteractive
  apt-get update
  apt-get install -y docker.io docker-compose-v2
  systemctl enable --now docker
fi
for lenh in curl openssl; do command -v "$lenh" >/dev/null || apt-get install -y "$lenh"; done

# ------------------------------------------------------------------ Vị trí lưu trữ
buoc "Vị trí lưu trữ trên server (đường dẫn tuyệt đối)."
DB_CU="$(cu DB_PATH)"; FILES_CU="$(cu FILES_PATH)"; BACKUP_CU="$(cu BACKUP_PATH)"
GOC_MD="${QLVB_DATA_ROOT:-$(dirname "${DB_CU:-/srv/qlvb/db}")}"
hoi GOC "Thư mục gốc dữ liệu" "$GOC_MD"
if [[ -n "$DB_CU" && "$GOC" == "$(dirname "$DB_CU")" ]]; then
  MD_DB="$DB_CU"; MD_FILES="${FILES_CU:-$GOC/files}"; MD_BACKUP="${BACKUP_CU:-$GOC/backups}"
else
  MD_DB="$GOC/db"; MD_FILES="$GOC/files"; MD_BACKUP="$GOC/backups"
fi
hoi DB_PATH     "  CSDL (nhỏ, nên ở SSD)"             "${DB_PATH:-$MD_DB}"
hoi FILES_PATH  "  Tệp văn bản (dung lượng lớn)"      "${FILES_PATH:-$MD_FILES}"
hoi BACKUP_PATH "  Sao lưu (khuyến nghị ổ đĩa KHÁC)"  "${BACKUP_PATH:-$MD_BACKUP}"
for p in "$DB_PATH" "$FILES_PATH" "$BACKUP_PATH"; do
  [[ "$p" = /* ]] || loi "Đường dẫn phải là tuyệt đối: $p"
done

# Đổi vị trí → dừng app, chép dữ liệu cũ sang (thư mục cũ được giữ nguyên)
can_chuyen() { [[ -n "$1" && "$1" != "$2" && -d "$1" && -n "$(ls -A "$1" 2>/dev/null)" ]]; }
if can_chuyen "$DB_CU" "$DB_PATH" || can_chuyen "$FILES_CU" "$FILES_PATH" || can_chuyen "$BACKUP_CU" "$BACKUP_PATH"; then
  command -v rsync >/dev/null || apt-get install -y rsync
  if docker compose ps -q app 2>/dev/null | grep -q .; then
    buoc "Tạm dừng ứng dụng để chuyển dữ liệu…"
    docker compose stop app
  fi
  chuyen() {
    can_chuyen "$1" "$2" || return 0
    dong_y "Chuyển $3 từ $1 sang $2?" || return 0
    mkdir -p "$2"; buoc "Đang chép $3 (rsync)…"; rsync -a "$1"/ "$2"/
    canh "Đã chép $3. Thư mục cũ $1 được GIỮ NGUYÊN — tự xoá sau khi kiểm tra."
  }
  chuyen "$DB_CU" "$DB_PATH" "CSDL"
  chuyen "$FILES_CU" "$FILES_PATH" "tệp văn bản"
  chuyen "$BACKUP_CU" "$BACKUP_PATH" "bản sao lưu"
fi
mkdir -p "$DB_PATH" "$FILES_PATH" "$BACKUP_PATH"
chown -R "$APP_UID:$APP_UID" "$DB_PATH" "$FILES_PATH" "$BACKUP_PATH"
chmod 750 "$DB_PATH" "$FILES_PATH" "$BACKUP_PATH"

# ------------------------------------------------------------------ Tên miền + Cloudflare Tunnel
DOMAIN_CU="$(cu CSRF_TRUSTED_ORIGINS | sed 's#https://##')"
hoi DOMAIN "Tên miền truy cập (đã thêm vào Cloudflare)" "${QLVB_DOMAIN:-$DOMAIN_CU}"
[[ -n "$DOMAIN" ]] || loi "Thiếu tên miền: đặt QLVB_DOMAIN=vanban.example.com"
[[ "$DOMAIN" =~ ^[A-Za-z0-9.-]+$ ]] || loi "Tên miền không hợp lệ: $DOMAIN"

TOKEN="$(lay CLOUDFLARE_TUNNEL_TOKEN)"
if [[ "$KHONG_HOI" != 1 ]]; then
  read -rsp "Cloudflare Tunnel token (Enter = ${TOKEN:+giữ token cũ}${TOKEN:-bỏ qua, không dùng tunnel}): " t; echo
  TOKEN="${t:-$TOKEN}"
fi
if [[ -n "$TOKEN" ]]; then PROFILES=tunnel
else PROFILES=""; canh "Không có Cloudflare Tunnel token: chỉ chạy ứng dụng tại 127.0.0.1, không có truy cập từ Internet."
fi

SECRET="$(cu SECRET_KEY)"
[[ -n "$SECRET" && "$SECRET" != thay-bang* ]] || SECRET="$(openssl rand -base64 48 | tr -d '\n=+/')"
APP_PORT="$(lay APP_PORT 8000)"

# Hermes / LLM: biến môi trường → .env cũ → mặc định
HERMES_MODE_V="$(lay HERMES_MODE auto)"
HERMES_API_URL_V="$(lay HERMES_API_URL)"
HERMES_API_KEY_V="$(lay HERMES_API_KEY)"
HERMES_MODEL_V="$(lay HERMES_MODEL hermes)"
HERMES_TIMEOUT_V="$(lay HERMES_TIMEOUT 60)"
# Biến tự thêm khác trong .env cũ: giữ nguyên
KHAC=""
if [[ -f "$ENV_FILE" ]]; then
  KHAC="$(grep -vE '^(#|$|SECRET_KEY=|DEBUG=|SECURE_COOKIES=|ALLOWED_HOSTS=|CSRF_TRUSTED_ORIGINS=|CLOUDFLARE_TUNNEL_TOKEN=|COMPOSE_PROFILES=|DB_PATH=|FILES_PATH=|BACKUP_PATH=|APP_PORT=|HERMES_(MODE|API_URL|API_KEY|MODEL|TIMEOUT)=)' "$ENV_FILE" || true)"
fi

umask 077
cat > "$ENV_FILE" <<EOF
# Tạo bởi deploy/install.sh lúc $(date '+%F %T'). Chạy lại script để thay đổi. KHÔNG đưa lên git.
SECRET_KEY=$SECRET
DEBUG=0
SECURE_COOKIES=1
ALLOWED_HOSTS=$DOMAIN,localhost,127.0.0.1
CSRF_TRUSTED_ORIGINS=https://$DOMAIN
CLOUDFLARE_TUNNEL_TOKEN=$TOKEN
COMPOSE_PROFILES=$PROFILES
DB_PATH=$DB_PATH
FILES_PATH=$FILES_PATH
BACKUP_PATH=$BACKUP_PATH
APP_PORT=$APP_PORT

# Hermes Agent / LLM. Hermes chạy trên chính server: dùng host.docker.internal thay cho localhost,
# ví dụ HERMES_API_URL=http://host.docker.internal:8642/v1/chat/completions
HERMES_MODE=$HERMES_MODE_V
HERMES_API_URL=$HERMES_API_URL_V
HERMES_API_KEY=$HERMES_API_KEY_V
HERMES_MODEL=$HERMES_MODEL_V
HERMES_TIMEOUT=$HERMES_TIMEOUT_V
${KHAC}
EOF
chmod 600 "$ENV_FILE"
umask 022

# ------------------------------------------------------------------ Khởi động
buoc "Dựng và khởi động container…"
# Tắt tunnel: dừng và gỡ container cloudflared cũ (nếu có)
[[ -n "$PROFILES" ]] || docker compose --profile tunnel rm -sf cloudflared >/dev/null 2>&1 || true
docker compose up -d --build --remove-orphans

buoc "Chờ ứng dụng sẵn sàng…"
SAN_SANG=0
for _ in $(seq 1 60); do
  if curl -fsS "http://127.0.0.1:$APP_PORT/healthz" >/dev/null 2>&1; then SAN_SANG=1; break; fi
  sleep 2
done
[[ $SAN_SANG == 1 ]] || loi "Ứng dụng chưa chạy sau 120 giây. Xem log: docker compose logs --tail=100 app"

# ------------------------------------------------------------------ Sao lưu hằng ngày
cat > /etc/cron.d/qlvb <<EOF
# Sao lưu QLVB lúc 01:30 hằng ngày, giữ 30 bản CSDL.
30 1 * * * root cd "$DU_AN" && docker compose exec -T app python manage.py sao_luu --giu 30 >> /var/log/qlvb-sao-luu.log 2>&1
EOF
chmod 644 /etc/cron.d/qlvb

# ------------------------------------------------------------------ Tài khoản quản trị đầu tiên
if ! docker compose exec -T app python manage.py shell -c \
     "from django.contrib.auth import get_user_model as g; import sys; sys.exit(0 if g().objects.filter(is_superuser=True).exists() else 1)"; then
  TEN_QT="${QLVB_ADMIN_USER:-quantri}"
  [[ "$TEN_QT" =~ ^[A-Za-z0-9_.@+-]{1,150}$ ]] || loi "QLVB_ADMIN_USER không hợp lệ: $TEN_QT"
  MK_QT="${QLVB_ADMIN_PASSWORD:-}"
  if [[ -z "$MK_QT" && "$KHONG_HOI" != 1 ]]; then
    read -rsp "Mật khẩu cho tài khoản quản trị '$TEN_QT' (Enter = tạo ngẫu nhiên): " MK_QT; echo
  fi
  TU_TAO=0
  if [[ -z "$MK_QT" ]]; then MK_QT="$(openssl rand -base64 18 | tr -d '\n=+/')"; TU_TAO=1; fi
  buoc "Tạo tài khoản quản trị '$TEN_QT'…"
  # Mật khẩu truyền qua stdin, không lộ trên dòng lệnh / danh sách tiến trình
  printf '%s\n%s\n' "$TEN_QT" "$MK_QT" | docker compose exec -T app python manage.py shell -c \
    "import sys; from django.contrib.auth import get_user_model as g; u, p = sys.stdin.readline().strip(), sys.stdin.readline().rstrip('\n'); g().objects.create_superuser(u, '', p)"
  if [[ $TU_TAO == 1 ]]; then
    umask 077
    printf 'Tài khoản quản trị QLVB (tạo %s)\nURL: https://%s\nTên đăng nhập: %s\nMật khẩu: %s\nHãy đổi mật khẩu sau lần đăng nhập đầu rồi xoá file này.\n' \
      "$(date '+%F %T')" "$DOMAIN" "$TEN_QT" "$MK_QT" > "$FILE_TK_QUAN_TRI"
    umask 022
    canh "Mật khẩu quản trị được tạo ngẫu nhiên, lưu ở $FILE_TK_QUAN_TRI (chỉ root đọc được)."
  fi
  unset MK_QT
fi

cat <<EOF

$(buoc "Hoàn tất.")
  Truy cập:        https://$DOMAIN
  CSDL:            $DB_PATH
  Tệp văn bản:     $FILES_PATH
  Sao lưu:         $BACKUP_PATH   (cron 01:30 hằng ngày, log /var/log/qlvb-sao-luu.log)
  Kiểm tra nội bộ: curl http://127.0.0.1:$APP_PORT/healthz
  Cloudflare Tunnel: ${PROFILES:+đang bật}${PROFILES:-KHÔNG bật}

Trong Cloudflare Zero Trust → Tunnels → Public Hostname, đặt:
  $DOMAIN  →  HTTP  →  app:8000
EOF
echo "QLVB_KET_QUA=OK"
