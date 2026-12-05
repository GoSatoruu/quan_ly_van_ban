# Hướng dẫn cho AI agent (Hermes, v.v.): triển khai và vận hành QLVB

Tài liệu này dành cho agent chạy **trên chính server Ubuntu** để cài, cập nhật và kiểm tra ứng dụng. Người đọc xem [README.md](README.md).

## Tóm tắt

| Việc | Lệnh (chạy trong thư mục repo, cần sudo) | Kết quả thành công |
|---|---|---|
| Cài lần đầu / cấu hình lại | `sudo QLVB_DOMAIN=… bash deploy/install.sh --khong-hoi` | dòng cuối `QLVB_KET_QUA=OK` |
| Kiểm tra có bản mới | `sudo bash deploy/update.sh --kiem-tra` | `KHONG_CO_BAN_MOI` hoặc `CO_BAN_MOI` |
| Cập nhật | `sudo bash deploy/update.sh` | `OK` hoặc `KHONG_CO_BAN_MOI` |
| Ứng dụng còn sống? | `curl -fsS http://127.0.0.1:8000/healthz` | in ra `ok` |
| Kiểm tra kết nối Hermes | `sudo docker compose exec -T app python manage.py kiem_tra_hermes` | mã thoát 0 |
| Sao lưu ngay | `sudo docker compose exec -T app python manage.py sao_luu` | `Đã sao lưu CSDL …` |

Mọi script in dòng cuối `QLVB_KET_QUA=<trạng thái>` và trả mã thoát khác 0 khi lỗi. Hãy dựa vào hai thứ này để quyết định, đừng đoán từ phần log ở giữa.

## Quy tắc an toàn (bắt buộc)

1. **Không bao giờ xoá** các thư mục `DB_PATH`, `FILES_PATH`, `BACKUP_PATH` (xem trong `.env`) hoặc nội dung của chúng. Không chạy `docker compose down -v`, `docker volume prune`, `docker system prune -a`.
2. **Không in, gửi hay commit** nội dung `.env`, `CLOUDFLARE_TUNNEL_TOKEN`, `SECRET_KEY`, `HERMES_API_KEY` hoặc file `/root/qlvb-tai-khoan-quan-tri.txt`. Khi báo cáo cho người dùng, chỉ nói đường dẫn file, không nói mật khẩu.
3. **Không sửa code** trong repo trên server. Mọi thay đổi code đi qua GitHub; server chỉ `git pull` qua `deploy/update.sh`. Script sẽ từ chối cập nhật nếu repo có thay đổi local.
4. **Không tự khôi phục CSDL** từ bản sao lưu. Nếu `update.sh` báo `DA_QUAY_LUI` hoặc `LOI`, dừng lại và báo cho người dùng kèm 60 dòng log cuối (`docker compose logs --tail=60 app`).
5. **Không chạy** `manage.py tao_du_lieu_mau` trên server thật (đó là dữ liệu demo).
6. Không mở cổng ứng dụng ra Internet. Truy cập từ ngoài chỉ qua Cloudflare Tunnel.

## Cài lần đầu

Yêu cầu: Ubuntu 22.04/24.04, quyền sudo, có Internet. Script tự cài Docker nếu thiếu.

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
| `QLVB_DATA_ROOT` | Không | `/srv/qlvb` | Gốc chứa `db/`, `files/`, `backups/` |
| `DB_PATH`, `FILES_PATH`, `BACKUP_PATH` | Không | `<gốc>/db` … | Đặt riêng từng thư mục (đường dẫn tuyệt đối) |
| `APP_PORT` | Không | `8000` | Cổng nội bộ trên 127.0.0.1 |
| `QLVB_ADMIN_USER` | Không | `quantri` | Tên tài khoản quản trị đầu tiên |
| `QLVB_ADMIN_PASSWORD` | Không | ngẫu nhiên | Bỏ trống: tạo ngẫu nhiên, lưu ở `/root/qlvb-tai-khoan-quan-tri.txt` (chmod 600) |
| `HERMES_MODE`, `HERMES_API_URL`, `HERMES_API_KEY`, `HERMES_MODEL`, `HERMES_TIMEOUT` | Không | `auto`, trống, trống, `hermes`, `60` | Kết nối Hermes (mục dưới) |

Chạy lại `install.sh` bất cứ lúc nào là an toàn: giữ `SECRET_KEY`, token, cấu hình Hermes, tài khoản và dữ liệu. Chỉ những biến bạn truyền vào mới thay đổi.

Sau khi cài, nhắc người dùng làm phần việc trên Cloudflare (agent không làm được): **Zero Trust → Networks → Tunnels → Public Hostname**: `<QLVB_DOMAIN>` → `HTTP` → `app:8000`.

## Nối ứng dụng với Hermes trên cùng server

Ứng dụng chạy trong Docker nên gọi Hermes qua **HTTP kiểu OpenAI** (`POST /v1/chat/completions`), không gọi lệnh `hermes`.

1. Bật API server của Hermes và xác định cổng (ví dụ `8642`). Kiểm tra trên host: `curl -fsS http://127.0.0.1:8642/v1/models`.
2. Hermes phải lắng nghe ở địa chỉ mà container tới được: `0.0.0.0` hoặc địa chỉ cầu nối Docker, không chỉ `127.0.0.1`. Nếu ufw đang bật:
   ```bash
   sudo ufw allow from 172.16.0.0/12 to any port 8642
   sudo ufw deny 8642
   ```
3. Ghi cấu hình vào `.env` bằng cách chạy lại install.sh (không sửa tay `.env`):
   ```bash
   cd /opt/qlvb
   sudo HERMES_MODE=auto \
        HERMES_API_URL=http://host.docker.internal:8642/v1/chat/completions \
        HERMES_MODEL=<tên model trong /v1/models> \
        HERMES_API_KEY='<khoá nếu có>' \
        bash deploy/install.sh --khong-hoi
   sudo docker compose exec -T app python manage.py kiem_tra_hermes
   ```
   Trong URL dùng `host.docker.internal`, **không** dùng `localhost`/`127.0.0.1` (đó là chính container).
4. `HERMES_MODE=auto`: Hermes lỗi thì ứng dụng tự dùng phân tích cục bộ, người dùng không bị chặn. Dùng `http` nếu muốn báo lỗi rõ khi Hermes hỏng.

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
sudo docker compose ps                       # app phải "healthy"; cloudflared "running" nếu có tunnel
sudo docker compose logs --tail=100 app
sudo docker compose logs --tail=50 cloudflared
grep -vE 'SECRET|TOKEN|KEY' .env             # xem cấu hình, che giá trị bí mật
df -h "$(grep ^FILES_PATH= .env | cut -d= -f2)"
tail -n 20 /var/log/qlvb-sao-luu.log         # sao lưu hằng ngày lúc 01:30
```

| Triệu chứng | Nguyên nhân thường gặp |
|---|---|
| `/healthz` lỗi, log có `DisallowedHost` | `ALLOWED_HOSTS` thiếu `localhost` → chạy lại install.sh |
| Truy cập tên miền báo 502/1033 | cloudflared không chạy hoặc Public Hostname chưa trỏ `app:8000` |
| Lỗi 403 CSRF khi đăng nhập | Tên miền đang dùng khác `QLVB_DOMAIN` → chạy lại install.sh với tên miền đúng |
| `kiem_tra_hermes`: Connection refused | Hermes chỉ nghe ở 127.0.0.1, sai cổng, hoặc ufw chặn (xem mục Hermes) |
| Ổ đĩa đầy | Kiểm tra `FILES_PATH`, `BACKUP_PATH`; báo người dùng, **không tự xoá** dữ liệu |

## Cấu trúc repo

```
app/                Django (config/, core/), Dockerfile, requirements.txt
deploy/install.sh   cài đặt / cấu hình lại (idempotent)
deploy/update.sh    cập nhật có sao lưu + quay lui
docker-compose.yml  app (gunicorn) + cloudflared (profile "tunnel")
.env                tạo bởi install.sh, chmod 600, KHÔNG commit
```

Chạy test (cần Python 3.12+): `cd app && pip install -r requirements.txt && python manage.py test core`.
