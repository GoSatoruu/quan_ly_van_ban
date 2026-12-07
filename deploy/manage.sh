#!/usr/bin/env bash
# Chạy lệnh manage.py của QLVB với đúng cấu hình (.env), đúng tài khoản và đúng virtualenv.
#   bash deploy/manage.sh kiem_tra_hermes
#   bash deploy/manage.sh sao_luu --giu 30
#   bash deploy/manage.sh shell
# Có thể chạy bằng sudo hoặc bằng chính tài khoản chạy dịch vụ (QLVB_USER trong .env).
set -euo pipefail

DU_AN="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="$DU_AN/.env"
[[ -f "$ENV_FILE" ]] || { echo "Chưa cài đặt (thiếu .env). Chạy: sudo bash deploy/install.sh" >&2; exit 1; }

# Đọc .env (KEY=VALUE từng dòng, không cần đặt trong dấu nháy; không chạy như mã shell)
while IFS= read -r dong || [[ -n "$dong" ]]; do
  [[ "$dong" =~ ^[A-Za-z_][A-Za-z0-9_]*= ]] || continue
  export "${dong%%=*}=${dong#*=}"
done < "$ENV_FILE"

# Chạy bằng tài khoản dịch vụ để tệp sinh ra (CSDL, log, sao lưu) đúng chủ sở hữu
if [[ $EUID -eq 0 && -n "${QLVB_USER:-}" && "$QLVB_USER" != root ]]; then
  exec sudo -u "$QLVB_USER" -H bash "$0" "$@"
fi

PY="$DU_AN/.venv/bin/python"
[[ -x "$PY" ]] || { echo "Chưa có virtualenv ($DU_AN/.venv). Chạy: sudo bash deploy/install.sh" >&2; exit 1; }
cd "$DU_AN/app"
exec "$PY" manage.py "$@"
