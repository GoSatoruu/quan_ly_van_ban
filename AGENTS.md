# Hướng dẫn cho AI agent (Hermes, v.v.): triển khai và vận hành QLVB

Tài liệu này dành cho agent chạy **trên chính server Ubuntu** để cài, cập nhật và kiểm tra ứng dụng. Người đọc xem [README.md](README.md).

## Tóm tắt

| Việc | Lệnh (chạy trong thư mục repo, cần sudo) | Kết quả thành công |
|---|---|---|
| Cài lần đầu / cấu hình lại | `sudo QLVB_DOMAIN=… bash deploy/install.sh --khong-hoi` | dòng cuối `QLVB_KET_QUA=OK` |
| Kiểm tra có bản mới | `sudo bash deploy/update.sh --kiem-tra` | `KHONG_CO_BAN_MOI` hoặc `CO_BAN_MOI` |
| Cập nhật | `sudo bash deploy/update.sh` | `OK` hoặc `KHONG_CO_BAN_MOI` |
| Ứng dụng còn sống? | `curl -fsS http://127.0.0.1:8000/healthz` | in ra `ok` |
| Kiểm tra kết nối Hermes (CLI) | `bash deploy/manage.sh kiem_tra_hermes` | mã thoát 0 |
| Kiểm tra đẩy GitHub Issue | `bash deploy/manage.sh kiem_tra_github` | mã thoát 0 |
| Sao lưu ngay | `bash deploy/manage.sh sao_luu` | `Đã sao lưu CSDL …` |
| Xem lỗi gần đây | `tail -n 60 logs/loi.log` | traceback / thông báo lỗi |

Ứng dụng **chạy trực tiếp trên server** (virtualenv + systemd `qlvb`, không Docker) và gọi Hermes qua **CLI**. Mọi script in dòng cuối `QLVB_KET_QUA=<trạng thái>` và trả mã thoát khác 0 khi lỗi. Hãy dựa vào hai thứ này để quyết định, đừng đoán từ phần log ở giữa.

## Quy tắc an toàn (bắt buộc)

1. **Không bao giờ xoá** các thư mục `DB_PATH`, `FILES_PATH`, `BACKUP_PATH` (xem trong `.env`) hoặc nội dung của chúng. Không chạy `rm -rf` trên các thư mục đó, không xoá `logs/` khi chưa báo người dùng.
2. **Không in, gửi hay commit** nội dung `.env`, `CLOUDFLARE_TUNNEL_TOKEN`, `GITHUB_ISSUE_TOKEN`, `SECRET_KEY` hoặc file `/root/qlvb-tai-khoan-quan-tri.txt`. Khi báo cáo cho người dùng, chỉ nói đường dẫn file, không nói mật khẩu.
3. **Không sửa code** trong repo trên server. Mọi thay đổi code đi qua GitHub; server chỉ `git pull` qua `deploy/update.sh`. Script sẽ từ chối cập nhật nếu repo có thay đổi local.
4. **Không tự khôi phục CSDL** từ bản sao lưu. Nếu `update.sh` báo `DA_QUAY_LUI` hoặc `LOI`, dừng lại và báo cho người dùng kèm 60 dòng log cuối (`tail -n 60 logs/loi.log logs/gunicorn-loi.log` và `journalctl -u qlvb -n 60 --no-pager`). Log có thể chứa nội dung văn bản: chỉ trích phần traceback/thông báo lỗi.
5. **Không chạy** `manage.py tao_du_lieu_mau` trên server thật (đó là dữ liệu demo).
6. Không mở cổng ứng dụng ra Internet. Truy cập từ ngoài chỉ qua Cloudflare Tunnel.

## Cài lần đầu

Yêu cầu: Ubuntu 22.04/24.04, Python 3.10+, quyền sudo, có Internet. Script tự cài python3-venv, curl, git nếu thiếu. Chạy lệnh bằng `sudo` từ tài khoản đã cài Hermes: dịch vụ sẽ chạy bằng tài khoản này (hoặc đặt `QLVB_USER`).

```bash
sudo git clone https://github.com/GoSatoruu/quan_ly_van_ban.git /opt/qlvb
cd /opt/qlvb
sudo QLVB_DOMAIN=vanban.example.com \
     CLOUDFLARE_TUNNEL_TOKEN='<token>' \
     bash deploy/install.sh --khong-hoi
```

Các biến môi trường mà `install.sh` đọc (thứ tự ưu tiên: biến môi trường → `.env` cũ → mặc định):

| Biến | Bắt buộc | Mặc định | Ý nghĩa |
|---|---|---|---|
| `QLVB_DOMAIN` | Có (lần đầu) | — | Tên miền truy cập, ví dụ `vanban.example.com` |
| `CLOUDFLARE_TUNNEL_TOKEN` | Không | — | Token tunnel. Bỏ trống: chỉ chạy nội bộ tại 127.0.0.1 |
| `QLVB_USER` | Không | người chạy `sudo` | Tài khoản chạy dịch vụ; phải là tài khoản dùng được lệnh `hermes` |
| `LOG_DIR` | Không | `<repo>/logs` | Nơi lưu nhật ký lỗi (trong repo, đã `.gitignore`) |
| `QLVB_DATA_ROOT` | Không | `/srv/qlvb` | Gốc chứa `db/`, `files/`, `backups/` |
| `DB_PATH`, `FILES_PATH`, `BACKUP_PATH` | Không | `<gốc>/db` … | Đặt riêng từng thư mục (đường dẫn tuyệt đối) |
| `APP_PORT` | Không | `8000` | Cổng nội bộ trên 127.0.0.1 |
| `QLVB_ADMIN_USER` | Không | `quantri` | Tên tài khoản quản trị đầu tiên |
| `QLVB_ADMIN_PASSWORD` | Không | ngẫu nhiên | Bỏ trống: tạo ngẫu nhiên, lưu ở `/root/qlvb-tai-khoan-quan-tri.txt` (chmod 600) |
| `HERMES_MODE`, `HERMES_CLI_CMD`, `HERMES_TIMEOUT` | Không | `auto`, `<đường dẫn hermes> chat -q` (tự dò), `120` | Gọi Hermes qua CLI (mục dưới) |
| `GITHUB_ISSUE_ENABLED`, `GITHUB_ISSUE_REPO`, `GITHUB_ISSUE_TOKEN` | Không | `0`, `GoSatoruu/quan_ly_van_ban`, trống | Tự động tạo/cập nhật GitHub Issue khi ghi nhận lỗi `ERROR`+ |
| `GITHUB_ISSUE_LABELS`, `GITHUB_ISSUE_COOLDOWN`, `GITHUB_ISSUE_MAX_PER_HOUR` | Không | `auto-error,bug`, `3600`, `10` | Nhãn issue, thời gian chống trùng (giây) và giới hạn mỗi giờ |

Chạy lại `install.sh` bất cứ lúc nào là an toàn: giữ `SECRET_KEY`, token, cấu hình Hermes, tài khoản và dữ liệu. Chỉ những biến bạn truyền vào mới thay đổi.

Sau khi cài, nhắc người dùng làm phần việc trên Cloudflare (agent không làm được): **Zero Trust → Networks → Tunnels → Public Hostname**: `<QLVB_DOMAIN>` → `HTTP` → `localhost:8000`.

## Nối ứng dụng với Hermes trên cùng server (CLI)

Ứng dụng chạy thẳng trên server nên gọi lệnh `hermes` trực tiếp (`subprocess`, không shell, không API/HTTP). Không cần mở cổng hay đổi cấu hình mạng.

1. Kiểm tra Hermes chạy được bằng đúng tài khoản dịch vụ: `sudo -u <QLVB_USER> -H bash -lc 'command -v hermes && hermes chat -q "chào"'`.
2. Chạy (hoặc chạy lại) `install.sh`: script tự dò đường dẫn `hermes` và ghi `HERMES_CLI_CMD=<đường dẫn> chat -q` vào `.env`. Muốn lệnh khác thì truyền biến:
   ```bash
   cd /opt/qlvb
   sudo HERMES_MODE=auto HERMES_CLI_CMD='/home/<user>/.local/bin/hermes chat -q' \
        bash deploy/install.sh --khong-hoi
   bash deploy/manage.sh kiem_tra_hermes
   ```
3. `HERMES_MODE=auto`: Hermes lỗi/không có thì ứng dụng tự dùng phân tích cục bộ, người dùng không bị chặn. Dùng `cli` nếu muốn báo lỗi rõ khi Hermes hỏng.
4. CLI chỉ nhận văn bản (đã trích xuất, tối đa ~100 KB), không nhận tệp PDF/ảnh nhị phân. Mọi lỗi gọi Hermes (mã thoát, stderr, không phải JSON, quá thời gian) được ghi vào `logs/loi.log`.

## Nhật ký lỗi

Nằm trong repo tại `logs/` (đã `.gitignore`): `loi.log` (ERROR + traceback), `canh-bao.log`, `gunicorn-loi.log`, `gunicorn-truy-cap.log`, `sao-luu.log`, `trien-khai.log` (install/update). Khi người dùng báo "ứng dụng lỗi", đọc `tail -n 60 logs/loi.log` trước. Nếu bật `GITHUB_ISSUE_ENABLED=1` và đặt `GITHUB_ISSUE_TOKEN`, mọi lỗi `ERROR`+ cũng được đẩy bất đồng bộ lên GitHub Issue (có gộp lỗi trùng theo fingerprint và che bí mật); kiểm tra bằng `bash deploy/manage.sh kiem_tra_github`.

## Cập nhật định kỳ

```bash
cd /opt/qlvb
sudo bash deploy/update.sh
```

`update.sh`: kiểm tra repo sạch → sao lưu CSDL + tệp → `git pull --ff-only` → build → chờ `/healthz` → nếu hỏng thì tự quay code về commit cũ.

| `QLVB_KET_QUA` | Ý nghĩa | Agent nên làm |
|---|---|---|
| `OK` | Đã cập nhật và chạy tốt | Báo người dùng commit mới (`git log -1 --oneline`) |
| `KHONG_CO_BAN_MOI` | Không có gì để làm | Không cần báo |
| `CO_BAN_MOI` | (chỉ với `--kiem-tra`) có bản mới | Hỏi người dùng hoặc chạy cập nhật theo lịch đã thống nhất |
| `DA_QUAY_LUI` | Bản mới hỏng, đã về bản cũ và chạy lại được | Báo người dùng kèm log; không thử lại cho tới khi có commit mới |
| `LOI` | Lỗi cần người xử lý | Dừng, báo người dùng kèm thông báo lỗi và log |

Có thể chạy `--kiem-tra` theo lịch rồi chỉ cập nhật trong giờ thấp điểm (ví dụ 22:00–05:00), vì build lại mất 1–3 phút và có vài giây gián đoạn.

## Chẩn đoán nhanh

```bash
cd /opt/qlvb
systemctl is-active qlvb qlvb-tunnel         # qlvb phải "active"; qlvb-tunnel "active" nếu có tunnel
tail -n 100 logs/loi.log                     # lỗi ứng dụng (kèm traceback)
tail -n 60 logs/gunicorn-loi.log
sudo journalctl -u qlvb -n 100 --no-pager
sudo journalctl -u qlvb-tunnel -n 50 --no-pager
grep -vE 'SECRET|TOKEN|KEY' .env             # xem cấu hình, che giá trị bí mật
df -h "$(grep ^FILES_PATH= .env | cut -d= -f2)"
tail -n 20 logs/sao-luu.log                  # sao lưu hằng ngày lúc 01:30
```

| Triệu chứng | Nguyên nhân thường gặp |
|---|---|
| `/healthz` lỗi, log có `DisallowedHost` | `ALLOWED_HOSTS` thiếu `localhost` → chạy lại install.sh |
| `systemctl status qlvb` báo `failed` | Xem `journalctl -u qlvb` và `logs/gunicorn-loi.log` (thiếu thư viện, `.env` sai, không ghi được CSDL) |
| Truy cập tên miền báo 502/1033 | `qlvb-tunnel` không chạy hoặc Public Hostname chưa trỏ `localhost:8000` |
| Lỗi 403 CSRF khi đăng nhập | Tên miền đang dùng khác `QLVB_DOMAIN` → chạy lại install.sh với tên miền đúng |
| `kiem_tra_hermes`: không tìm thấy lệnh / thoát mã ≠ 0 | `HERMES_CLI_CMD` sai đường dẫn, tài khoản `QLVB_USER` chưa cài/đăng nhập Hermes; xem `logs/loi.log` |
| Ổ đĩa đầy | Kiểm tra `FILES_PATH`, `BACKUP_PATH`; báo người dùng, **không tự xoá** dữ liệu |

## Cấu trúc repo

```
app/                Django (config/, core/), requirements.txt
deploy/install.sh   cài đặt / cấu hình lại (idempotent): venv + systemd qlvb (+ qlvb-tunnel)
deploy/update.sh    cập nhật có sao lưu + quay lui
deploy/manage.sh    chạy manage.py với đúng .env, tài khoản và virtualenv
logs/               nhật ký lỗi (không commit)
.venv/              virtualenv, tạo bởi install.sh (không commit)
.env                tạo bởi install.sh, chmod 600, KHÔNG commit
```

Chạy test (cần Python 3.12+): `cd app && pip install -r requirements.txt && python manage.py test core`.
