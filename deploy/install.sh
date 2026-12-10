#!/usr/bin/env bash
# Cài đặt / cấu hình lại QLVB trên Ubuntu Server (22.04 / 24.04), chạy TRỰC TIẾP trên máy chủ (không Docker):
# virtualenv Python + gunicorn dưới systemd (qlvb.service) + Cloudflare Tunnel (qlvb-tunnel.service, tuỳ chọn).
#
#   Có người ngồi gõ:   sudo bash deploy/install.sh
#   Tự động (AI agent, CI, script):
#     sudo QLVB_DOMAIN=vanban.example.com CLOUDFLARE_TUNNEL_TOKEN=... bash deploy/install.sh --khong-hoi
#
# Chế độ không hỏi được bật khi có --khong-hoi, khi QLVB_KHONG_HOI=1, hoặc khi không có terminal.
# Mọi giá trị lấy theo thứ tự: biến môi trường → .env cũ → mặc định. Xem AGENTS.md để biết danh sách biến.
# Chạy lại bao nhiêu lần cũng được (idempotent): giữ SECRET_KEY, token, cấu hình Hermes và dữ liệu.
# Toàn bộ quá trình được ghi vào <repo>/logs/trien-khai.log.
set -euo pipefail

cd "$(dirname "$0")/.."
DU_AN="$(pwd)"
ENV_FILE="$DU_AN/.env"
FILE_TK_QUAN_TRI=/root/qlvb-tai-khoan-quan-tri.txt

KHONG_HOI="${QLVB_KHONG_HOI:-0}"
for a in "$@"; do
  case "$a" in
    --khong-hoi|-y|--yes) KHONG_HOI=1 ;;
    -h|--help) sed -n '2,11p' "$0"; exit 0 ;;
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

# ------------------------------------------------------------------ Nhật ký triển khai (trong repo)
LOG_DIR="$(lay LOG_DIR "$DU_AN/logs")"
[[ "$LOG_DIR" = /* ]] || loi "LOG_DIR phải là đường dẫn tuyệt đối: $LOG_DIR"
mkdir -p "$LOG_DIR"
exec > >(tee -a "$LOG_DIR/trien-khai.log") 2>&1
printf '\n===== install.sh %s =====\n' "$(date '+%F %T')"

# ------------------------------------------------------------------ Tài khoản chạy dịch vụ
# Hermes thường cài theo từng người dùng (~/.hermes), nên dịch vụ phải chạy bằng đúng tài khoản đó.
RUN_USER="$(lay QLVB_USER "${SUDO_USER:-}")"
[[ -n "$RUN_USER" && "$RUN_USER" != root ]] || RUN_USER="$(stat -c %U "$DU_AN")"
[[ -n "$RUN_USER" && "$RUN_USER" != root ]] || loi "Không xác định được tài khoản chạy dịch vụ (không nên là root). Đặt QLVB_USER=<tên tài khoản>."
id "$RUN_USER" >/dev/null 2>&1 || loi "Tài khoản không tồn tại: $RUN_USER"
RUN_HOME="$(getent passwd "$RUN_USER" | cut -d: -f6)"
as_user() { sudo -u "$RUN_USER" -H "$@"; }

# ------------------------------------------------------------------ Gói hệ thống
buoc "Kiểm tra gói hệ thống (python3, venv, curl, openssl, git)…"
THIEU=()
command -v python3 >/dev/null || THIEU+=(python3)
python3 -c 'import venv, ensurepip' >/dev/null 2>&1 || THIEU+=(python3-venv python3-pip)
for lenh in curl openssl git; do command -v "$lenh" >/dev/null || THIEU+=("$lenh"); done
if (( ${#THIEU[@]} )); then
  canh "Thiếu: ${THIEU[*]}"
  dong_y "Cài bằng apt?" || loi "Cài ${THIEU[*]} rồi chạy lại script."
  export DEBIAN_FRONTEND=noninteractive
  apt-get update
  apt-get install -y "${THIEU[@]}"
fi
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' || loi "Cần Python 3.10 trở lên (hiện có: $(python3 -V))."

# ------------------------------------------------------------------ Dừng bản Docker cũ (nếu có)
if command -v docker >/dev/null 2>&1; then
  CU_DOCKER="$(docker ps -q --filter "label=com.docker.compose.project.working_dir=$DU_AN" 2>/dev/null || true)"
  if [[ -n "$CU_DOCKER" ]]; then
    buoc "Phát hiện bản chạy bằng Docker cũ — dừng container (dữ liệu trên đĩa được giữ nguyên, không xoá gì)…"
    # shellcheck disable=SC2086
    docker stop $CU_DOCKER >/dev/null
    canh "Đã dừng container cũ. Khi ổn định, có thể gỡ Docker; KHÔNG chạy 'down -v' hay 'prune' vì dữ liệu nằm ngoài container."
  fi
fi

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

# Đổi vị trí → dừng dịch vụ, chép dữ liệu cũ sang (thư mục cũ được giữ nguyên)
can_chuyen() { [[ -n "$1" && "$1" != "$2" && -d "$1" && -n "$(ls -A "$1" 2>/dev/null)" ]]; }
if can_chuyen "$DB_CU" "$DB_PATH" || can_chuyen "$FILES_CU" "$FILES_PATH" || can_chuyen "$BACKUP_CU" "$BACKUP_PATH"; then
  command -v rsync >/dev/null || apt-get install -y rsync
  if systemctl is-active --quiet qlvb 2>/dev/null; then
    buoc "Tạm dừng ứng dụng để chuyển dữ liệu…"
    systemctl stop qlvb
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
mkdir -p "$DB_PATH" "$FILES_PATH" "$BACKUP_PATH" "$LOG_DIR"
chown -R "$RUN_USER:$RUN_USER" "$DB_PATH" "$FILES_PATH" "$BACKUP_PATH" "$LOG_DIR"
chmod 750 "$DB_PATH" "$FILES_PATH" "$BACKUP_PATH"

# ------------------------------------------------------------------ Tên miền + Cloudflare Tunnel
DOMAIN_CU="$(cu CSRF_TRUSTED_ORIGINS | sed 's#https://##')"
hoi DOMAIN "Tên miền truy cập (đã thêm vào Cloudflare)" "${QLVB_DOMAIN:-$DOMAIN_CU}"
[[ -n "$DOMAIN" ]] || loi "Thiếu tên miền: đặt QLVB_DOMAIN=vanban.example.com"
[[ "$DOMAIN" =~ ^[A-Za-z0-9.-]+$ ]] || loi "Tên miền không hợp lệ: $DOMAIN"

TOKEN="$(lay CLOUDFLARE_TUNNEL_TOKEN)"
if [[ "$KHONG_HOI" != 1 ]]; then
  GOI_Y_TOKEN="bỏ qua, không dùng tunnel"; [[ -z "$TOKEN" ]] || GOI_Y_TOKEN="giữ token cũ"
  read -rsp "Cloudflare Tunnel token (Enter = $GOI_Y_TOKEN): " t; echo
  TOKEN="${t:-$TOKEN}"
fi
[[ -n "$TOKEN" ]] || canh "Không có Cloudflare Tunnel token: chỉ chạy ứng dụng tại 127.0.0.1, không có truy cập từ Internet."

SECRET="$(cu SECRET_KEY)"
[[ -n "$SECRET" && "$SECRET" != thay-bang* ]] || SECRET="$(openssl rand -base64 48 | tr -d '\n=+/')"
APP_PORT="$(lay APP_PORT 8000)"

# ------------------------------------------------------------------ Hermes Agent (gọi trực tiếp qua CLI)
HERMES_MODE_V="$(lay HERMES_MODE auto)"
[[ "$HERMES_MODE_V" =~ ^(auto|cli|heuristic)$ ]] || HERMES_MODE_V=auto   # giá trị cũ "http" của bản dùng API
HERMES_TIMEOUT_V="$(lay HERMES_TIMEOUT 120)"
HERMES_CLI_V="$(lay HERMES_CLI_CMD)"
HERMES_BIN="$(as_user bash -lc 'command -v hermes' 2>/dev/null | tail -1 || true)"
if [[ -z "$HERMES_CLI_V" ]]; then
  HERMES_CLI_V="${HERMES_BIN:-hermes} chat -q"
  [[ -n "$HERMES_BIN" ]] || canh "Chưa thấy lệnh 'hermes' của tài khoản $RUN_USER. Cài Hermes rồi chạy lại script, hoặc đặt HERMES_CLI_CMD='/đường/dẫn/hermes chat -q'."
fi
# PATH cho dịch vụ: gồm thư mục chứa hermes và ~/.local/bin của tài khoản chạy dịch vụ
PATH_DV="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
[[ -n "$HERMES_BIN" ]] && PATH_DV="$(dirname "$HERMES_BIN"):$PATH_DV"
PATH_DV="$RUN_HOME/.local/bin:$PATH_DV"

# Tự động đẩy lỗi (ERROR+) lên GitHub Issue
GH_ENABLED_V="$(lay GITHUB_ISSUE_ENABLED 0)"
GH_REPO_V="$(lay GITHUB_ISSUE_REPO "GoSatoruu/quan_ly_van_ban")"
GH_TOKEN_V="$(lay GITHUB_ISSUE_TOKEN)"
GH_LABELS_V="$(lay GITHUB_ISSUE_LABELS "auto-error,bug")"
GH_COOLDOWN_V="$(lay GITHUB_ISSUE_COOLDOWN 3600)"
GH_MAX_HOUR_V="$(lay GITHUB_ISSUE_MAX_PER_HOUR 10)"

# Biến tự thêm khác trong .env cũ: giữ nguyên
KHAC=""
if [[ -f "$ENV_FILE" ]]; then
  KHAC="$(grep -vE '^(#|$|SECRET_KEY=|DEBUG=|SECURE_COOKIES=|ALLOWED_HOSTS=|CSRF_TRUSTED_ORIGINS=|CLOUDFLARE_TUNNEL_TOKEN=|COMPOSE_PROFILES=|DB_PATH=|FILES_PATH=|BACKUP_PATH=|LOG_DIR=|APP_PORT=|QLVB_USER=|PATH=|HERMES_[A-Z_]+=|GITHUB_ISSUE_[A-Z_]+=)' "$ENV_FILE" || true)"
fi

umask 077
cat > "$ENV_FILE" <<EOT
# Tạo bởi deploy/install.sh lúc $(date '+%F %T'). Chạy lại script để thay đổi. KHÔNG đưa lên git.
# Mỗi dòng dạng KEY=VALUE, không cần dấu nháy (systemd và deploy/manage.sh đọc trực tiếp).
SECRET_KEY=$SECRET
DEBUG=0
SECURE_COOKIES=1
ALLOWED_HOSTS=$DOMAIN,localhost,127.0.0.1
CSRF_TRUSTED_ORIGINS=https://$DOMAIN
CLOUDFLARE_TUNNEL_TOKEN=$TOKEN
DB_PATH=$DB_PATH
FILES_PATH=$FILES_PATH
BACKUP_PATH=$BACKUP_PATH
LOG_DIR=$LOG_DIR
APP_PORT=$APP_PORT
QLVB_USER=$RUN_USER
PATH=$PATH_DV

# Hermes Agent chạy trên chính server, gọi trực tiếp qua CLI (không dùng API/HTTP).
# HERMES_MODE: auto (có lệnh hermes thì dùng, không thì phân tích cục bộ) | cli | heuristic
HERMES_MODE=$HERMES_MODE_V
HERMES_CLI_CMD=$HERMES_CLI_V
HERMES_TIMEOUT=$HERMES_TIMEOUT_V

# Tự động đẩy lỗi (ERROR+) lên GitHub Issue
GITHUB_ISSUE_ENABLED=$GH_ENABLED_V
GITHUB_ISSUE_REPO=$GH_REPO_V
GITHUB_ISSUE_TOKEN=$GH_TOKEN_V
GITHUB_ISSUE_LABELS=$GH_LABELS_V
GITHUB_ISSUE_COOLDOWN=$GH_COOLDOWN_V
GITHUB_ISSUE_MAX_PER_HOUR=$GH_MAX_HOUR_V
${KHAC}
EOT
chown "$RUN_USER:$RUN_USER" "$ENV_FILE"
chmod 600 "$ENV_FILE"
umask 022

# ------------------------------------------------------------------ Mã nguồn + virtualenv
chown -R "$RUN_USER:$RUN_USER" "$DU_AN"
buoc "Cài thư viện Python vào $DU_AN/.venv …"
[[ -x "$DU_AN/.venv/bin/python" ]] || as_user python3 -m venv "$DU_AN/.venv"
as_user "$DU_AN/.venv/bin/pip" install --quiet --upgrade pip
as_user "$DU_AN/.venv/bin/pip" install --quiet -r "$DU_AN/app/requirements.txt" || loi "Cài thư viện Python thất bại."
buoc "Cập nhật CSDL và tệp tĩnh…"
bash "$DU_AN/deploy/manage.sh" migrate --noinput || loi "migrate thất bại."
bash "$DU_AN/deploy/manage.sh" collectstatic --noinput >/dev/null || loi "collectstatic thất bại."

# ------------------------------------------------------------------ Dịch vụ systemd
buoc "Cài dịch vụ systemd qlvb…"
cat > /etc/systemd/system/qlvb.service <<EOT
[Unit]
Description=QLVB - Quan ly van ban va nhiem vu (gunicorn)
After=network-online.target
Wants=network-online.target

[Service]
User=$RUN_USER
WorkingDirectory=$DU_AN/app
EnvironmentFile=$ENV_FILE
Environment=PYTHONUNBUFFERED=1
Environment=TZ=Asia/Ho_Chi_Minh
ExecStartPre=$DU_AN/.venv/bin/python manage.py migrate --noinput
# gthread: ít tiến trình + nhiều luồng — hợp với SQLite và server nhỏ. Nhật ký lỗi nằm trong $LOG_DIR
ExecStart=$DU_AN/.venv/bin/gunicorn config.wsgi:application --bind 127.0.0.1:\${APP_PORT} --workers 2 --threads 4 --worker-class gthread --timeout 150 --max-requests 2000 --max-requests-jitter 200 --access-logfile $LOG_DIR/gunicorn-truy-cap.log --error-logfile $LOG_DIR/gunicorn-loi.log
Restart=on-failure
RestartSec=3
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOT

if [[ -n "$TOKEN" ]]; then
  if ! command -v cloudflared >/dev/null; then
    buoc "Cài cloudflared từ kho chính thức của Cloudflare (pkg.cloudflare.com)…"
    mkdir -p --mode=0755 /usr/share/keyrings
    curl -fsSL https://pkg.cloudflare.com/cloudflare-main.gpg -o /usr/share/keyrings/cloudflare-main.gpg
    echo 'deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared any main' > /etc/apt/sources.list.d/cloudflared.list
    apt-get update
    DEBIAN_FRONTEND=noninteractive apt-get install -y cloudflared
  fi
  cat > /etc/systemd/system/qlvb-tunnel.service <<EOT
[Unit]
Description=QLVB - Cloudflare Tunnel
After=network-online.target qlvb.service
Wants=network-online.target

[Service]
User=nobody
EnvironmentFile=$ENV_FILE
ExecStart=$(command -v cloudflared) --no-autoupdate tunnel run --token \${CLOUDFLARE_TUNNEL_TOKEN}
Restart=on-failure
RestartSec=5
NoNewPrivileges=true

[Install]
WantedBy=multi-user.target
EOT
fi

systemctl daemon-reload
systemctl enable qlvb >/dev/null
systemctl restart qlvb
if [[ -n "$TOKEN" ]]; then
  systemctl enable qlvb-tunnel >/dev/null
  systemctl restart qlvb-tunnel
else
  systemctl disable --now qlvb-tunnel >/dev/null 2>&1 || true
  rm -f /etc/systemd/system/qlvb-tunnel.service; systemctl daemon-reload
fi

buoc "Chờ ứng dụng sẵn sàng…"
SAN_SANG=0
for _ in $(seq 1 60); do
  if curl -fsS "http://127.0.0.1:$APP_PORT/healthz" >/dev/null 2>&1; then SAN_SANG=1; break; fi
  sleep 2
done
[[ $SAN_SANG == 1 ]] || loi "Ứng dụng chưa chạy sau 120 giây. Xem: journalctl -u qlvb -n 100 --no-pager  và  tail -n 60 $LOG_DIR/gunicorn-loi.log"

# ------------------------------------------------------------------ Sao lưu hằng ngày + xoay vòng log
cat > /etc/cron.d/qlvb <<EOT
# Sao lưu QLVB lúc 01:30 hằng ngày, giữ 30 bản CSDL. Log: $LOG_DIR/sao-luu.log
30 1 * * * $RUN_USER bash "$DU_AN/deploy/manage.sh" sao_luu --giu 30 >> "$LOG_DIR/sao-luu.log" 2>&1
EOT
chmod 644 /etc/cron.d/qlvb
# loi.log và canh-bao.log do Django tự xoay vòng; logrotate lo các log còn lại
cat > /etc/logrotate.d/qlvb <<EOT
$LOG_DIR/gunicorn-*.log $LOG_DIR/sao-luu.log $LOG_DIR/trien-khai.log {
    su $RUN_USER $RUN_USER
    weekly
    rotate 8
    compress
    missingok
    notifempty
    copytruncate
}
EOT

# ------------------------------------------------------------------ Tài khoản quản trị đầu tiên
if ! bash "$DU_AN/deploy/manage.sh" shell -c \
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
  printf '%s\n%s\n' "$TEN_QT" "$MK_QT" | bash "$DU_AN/deploy/manage.sh" shell -c \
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

chown -R "$RUN_USER:$RUN_USER" "$LOG_DIR"
TRANG_THAI_TUNNEL="KHÔNG bật"; [[ -z "$TOKEN" ]] || TRANG_THAI_TUNNEL="đang bật (dịch vụ qlvb-tunnel)"
cat <<EOT

$(buoc "Hoàn tất.")
  Truy cập:        https://$DOMAIN
  Chạy bằng:       tài khoản $RUN_USER, dịch vụ systemd 'qlvb' (systemctl status qlvb)
  CSDL:            $DB_PATH
  Tệp văn bản:     $FILES_PATH
  Sao lưu:         $BACKUP_PATH   (cron 01:30 hằng ngày)
  Nhật ký lỗi:     $LOG_DIR/loi.log (lỗi + traceback), canh-bao.log, gunicorn-loi.log
  Kiểm tra nội bộ: curl http://127.0.0.1:$APP_PORT/healthz
  Hermes CLI:      $HERMES_CLI_V   (kiểm tra: bash deploy/manage.sh kiem_tra_hermes)
  Cloudflare Tunnel: $TRANG_THAI_TUNNEL

Trong Cloudflare Zero Trust → Tunnels → Public Hostname, đặt:
  $DOMAIN  →  HTTP  →  localhost:$APP_PORT
EOT
echo "QLVB_KET_QUA=OK"
