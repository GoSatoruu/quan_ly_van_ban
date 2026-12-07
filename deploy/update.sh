#!/usr/bin/env bash
# Cập nhật QLVB (chạy trực tiếp, không Docker) lên phiên bản mới nhất từ git, an toàn cho chạy tự động (AI agent, cron):
#   1. Kiểm tra thư mục dự án sạch, đã cài (.env + .venv có sẵn)
#   2. Sao lưu CSDL + tệp
#   3. git merge --ff-only → cài thư viện → migrate → khởi động lại → chờ /healthz
#   4. Nếu hỏng: quay code về commit cũ, cài lại thư viện, khởi động lại, báo lỗi (KHÔNG tự khôi phục CSDL)
#
#   sudo bash deploy/update.sh                # cập nhật nhánh đang dùng
#   sudo bash deploy/update.sh --kiem-tra     # chỉ báo có bản mới hay không (không thay đổi gì)
#
# Dòng cuối luôn là QLVB_KET_QUA=OK | KHONG_CO_BAN_MOI | CO_BAN_MOI | LOI | DA_QUAY_LUI.
# Nhật ký: <repo>/logs/trien-khai.log
set -euo pipefail

cd "$(dirname "$0")/.."
DU_AN="$(pwd)"
ENV_FILE="$DU_AN/.env"

buoc() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
canh() { printf '\033[1;33m[!]\033[0m %s\n' "$*"; }
ket_thuc() { echo "QLVB_KET_QUA=$1"; exit "${2:-0}"; }
loi() { printf '\033[1;31m[x]\033[0m %s\n' "$*" >&2; ket_thuc LOI 1; }

CHI_KIEM_TRA=0
for a in "$@"; do
  case "$a" in
    --kiem-tra|--check) CHI_KIEM_TRA=1 ;;
    -h|--help) sed -n '2,13p' "$0"; exit 0 ;;
    *) loi "Tham số không hợp lệ: $a" ;;
  esac
done

[[ $EUID -eq 0 ]] || loi "Cần chạy bằng sudo: sudo bash deploy/update.sh"
[[ -f "$ENV_FILE" ]] || loi "Chưa cài đặt (thiếu .env). Chạy trước: sudo bash deploy/install.sh"
env_cu() { grep -E "^$1=" "$ENV_FILE" | tail -1 | cut -d= -f2- || true; }
RUN_USER="$(env_cu QLVB_USER)"
[[ -n "$RUN_USER" && -x "$DU_AN/.venv/bin/python" ]] || loi "Bản cài này còn kiểu Docker cũ (chưa có .venv / QLVB_USER). Chạy: sudo bash deploy/install.sh --khong-hoi"
LOG_DIR="$(env_cu LOG_DIR)"; LOG_DIR="${LOG_DIR:-$DU_AN/logs}"
mkdir -p "$LOG_DIR"
exec > >(tee -a "$LOG_DIR/trien-khai.log") 2>&1
printf '\n===== update.sh %s =====\n' "$(date '+%F %T')"

command -v git >/dev/null || loi "Thiếu git."
git -C "$DU_AN" rev-parse --is-inside-work-tree >/dev/null 2>&1 || loi "$DU_AN không phải git clone."
# Cho phép root thao tác trên repo do user khác sở hữu
git config --global --get-all safe.directory 2>/dev/null | grep -qxF "$DU_AN" || git config --global --add safe.directory "$DU_AN"

as_user() { sudo -u "$RUN_USER" -H "$@"; }
manage() { bash "$DU_AN/deploy/manage.sh" "$@"; }
APP_PORT="$(env_cu APP_PORT)"; APP_PORT="${APP_PORT:-8000}"
cho_san_sang() {
  for _ in $(seq 1 60); do
    curl -fsS "http://127.0.0.1:$APP_PORT/healthz" >/dev/null 2>&1 && return 0
    sleep 2
  done
  return 1
}
# Cài thư viện, tệp tĩnh rồi khởi động lại dịch vụ (migrate chạy trong ExecStartPre của qlvb.service)
trien_khai() {
  chown -R "$RUN_USER:$RUN_USER" "$DU_AN" || return 1
  as_user "$DU_AN/.venv/bin/pip" install --quiet -r "$DU_AN/app/requirements.txt" || return 1
  manage collectstatic --noinput >/dev/null || return 1
  systemctl restart qlvb || return 1
  cho_san_sang
}

# ------------------------------------------------------------------ Có bản mới không?
[[ -z "$(git status --porcelain --untracked-files=no)" ]] || loi "Có thay đổi chưa commit trong $DU_AN (git status). Không cập nhật để tránh mất sửa đổi."
NHANH="$(git rev-parse --abbrev-ref HEAD)"
[[ "$NHANH" != HEAD ]] || loi "Đang ở trạng thái detached HEAD. Chuyển về nhánh (vd. git checkout main) rồi chạy lại."
buoc "Lấy thông tin từ remote (nhánh $NHANH)…"
git fetch --quiet origin "$NHANH"
CU="$(git rev-parse HEAD)"; MOI="$(git rev-parse "origin/$NHANH")"
if [[ "$CU" == "$MOI" ]]; then
  echo "Đang ở bản mới nhất ($(git log -1 --format='%h %s'))."
  ket_thuc KHONG_CO_BAN_MOI
fi
git merge-base --is-ancestor "$CU" "$MOI" || loi "Lịch sử local và origin/$NHANH đã tách nhau; cần người xử lý."
echo "Các thay đổi sẽ cập nhật:"
git log --oneline "$CU..$MOI"
[[ $CHI_KIEM_TRA == 0 ]] || ket_thuc CO_BAN_MOI

# ------------------------------------------------------------------ Sao lưu trước khi cập nhật
if systemctl is-active --quiet qlvb; then
  buoc "Sao lưu CSDL + tệp trước khi cập nhật…"
  manage sao_luu --giu 30 || loi "Sao lưu thất bại — dừng cập nhật."
else
  canh "Ứng dụng đang không chạy, bỏ qua sao lưu tự động."
fi

# ------------------------------------------------------------------ Cập nhật
buoc "Cập nhật code: $(git rev-parse --short "$CU") → $(git rev-parse --short "$MOI")"
git merge --ff-only --quiet "origin/$NHANH"
buoc "Cài thư viện và khởi động lại dịch vụ…"
if trien_khai; then
  buoc "Hoàn tất. Đang chạy $(git log -1 --format='%h %s')."
  ket_thuc OK
fi

# ------------------------------------------------------------------ Quay lui
canh "Bản mới không chạy được. Log gần nhất:"
journalctl -u qlvb -n 40 --no-pager 2>/dev/null || true
tail -n 40 "$LOG_DIR/gunicorn-loi.log" "$LOG_DIR/loi.log" 2>/dev/null || true
canh "Quay code về $(git rev-parse --short "$CU")…"
git reset --hard --quiet "$CU"
if trien_khai; then
  canh "Đã quay lui về bản cũ và ứng dụng chạy lại bình thường."
  canh "Nếu bản mới đã kịp migrate CSDL mà bản cũ lỗi, khôi phục CSDL từ bản sao lưu vừa tạo (README → Sao lưu và khôi phục)."
  echo "QLVB_KET_QUA=DA_QUAY_LUI"; exit 1
fi
loi "Quay lui cũng không chạy được — cần người xử lý. Xem: journalctl -u qlvb -n 100 và $LOG_DIR/gunicorn-loi.log"
