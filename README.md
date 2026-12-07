# Quản lý văn bản & nhiệm vụ

Web app để **lãnh đạo đơn vị** cùng theo dõi các nhiệm vụ chung theo phương châm **6 rõ**. Mỗi nhiệm vụ đi từ **văn bản đầu vào** đến **văn bản đầu ra**. Ứng dụng chạy trên Ubuntu Server và được truy cập qua **Cloudflare Tunnel**. Kế hoạch tổng thể nằm trong [PLAN.md](PLAN.md).

> **Triển khai bằng AI agent** (Hermes chạy trên server, v.v.): đọc [AGENTS.md](AGENTS.md). Các script `deploy/install.sh` và `deploy/update.sh` chạy được hoàn toàn không cần hỏi đáp và trả về trạng thái `QLVB_KET_QUA=…` để agent xử lý.

Giấy phép: [MIT](LICENSE).

## Cách dùng

- **Người đăng nhập** là lãnh đạo. Mọi người dùng xem và thao tác trên toàn bộ nhiệm vụ. Ai làm gì đều được ghi vào **nhật ký** kèm tên tài khoản.
- **Danh bạ cán bộ** (menu *Cán bộ*): đây là những người được chọn làm chủ trì, phối hợp, giao việc hoặc duyệt. Họ **không cần tài khoản**.
  - Khi cán bộ nghỉ hoặc chuyển công tác, bỏ chọn "Còn công tác". Lịch sử nhiệm vụ của họ vẫn được giữ.
- **Bảng nhiệm vụ** có các bộ lọc: Quá hạn, Sắp đến hạn, Chờ duyệt, Đang mở, Nháp, Tất cả. Có thể lọc theo **đơn vị** và tìm kiếm.
  - Bấm vào một hàng để mở **ngăn chi tiết** chia theo 6 khối "rõ".
- **Văn bản**: lưu văn bản đến, đi, nội bộ kèm tệp đính kèm. Từ một văn bản có thể bấm "Tạo nhiệm vụ", và xem văn bản đó là đầu vào hay đầu ra của nhiệm vụ nào.
- **Quy trình**: Nháp → Đang thực hiện → Chờ duyệt → Hoàn thành. Ngoài ra có Trả lại, Tạm dừng, Huỷ, Mở lại và Ẩn.
  - Thiếu mục nào trong 6 rõ thì không bắt đầu được.
  - Chỉ gửi duyệt được khi mọi đầu ra đã có văn bản.
  - Chỉ nghiệm thu được khi mọi đầu ra đã được đánh giá Đạt.
  - Chuyển giao chủ trì, trả lại, tạm dừng, huỷ hoặc mở lại đều bắt buộc ghi lý do.

## Triển khai trên Ubuntu Server + Cloudflare Tunnel

### 1. Tạo tunnel trên Cloudflare (làm một lần)

1. Vào Cloudflare Zero Trust → **Networks → Tunnels → Create a tunnel**. Chọn loại **Cloudflared** và đặt tên, ví dụ `qlvb`.
2. Ở bước cài connector, chọn **Docker** rồi copy **token**. Token là chuỗi dài nằm sau `--token`.
3. Vào tab **Public Hostname** và thêm một dòng:
   - Subdomain/Domain: ví dụ `vanban.tenmien.vn`
   - Service: `HTTP` → `app:8000`

### 2. Cài trên server

```bash
sudo apt-get install -y git        # nếu chưa có
sudo git clone https://github.com/GoSatoruu/quan_ly_van_ban.git /opt/qlvb
cd /opt/qlvb
sudo bash deploy/install.sh          # hỏi từng bước
```

Hoặc chạy không hỏi đáp (cho script / AI agent), danh sách biến đầy đủ trong [AGENTS.md](AGENTS.md):

```bash
sudo QLVB_DOMAIN=vanban.tenmien.vn CLOUDFLARE_TUNNEL_TOKEN='<token>' bash deploy/install.sh --khong-hoi
```

Khi chạy không hỏi đáp mà không truyền `QLVB_ADMIN_PASSWORD`, mật khẩu quản trị được tạo ngẫu nhiên và lưu ở `/root/qlvb-tai-khoan-quan-tri.txt`.

Script sẽ làm các việc sau:

1. Cài Docker từ kho Ubuntu nếu máy chưa có.
2. **Hỏi vị trí lưu trữ** (mục bên dưới).
3. Hỏi tên miền và token của tunnel.
4. Tạo file `.env` với quyền 600, trong đó có `SECRET_KEY` ngẫu nhiên.
5. Khởi động hai container `app` và `cloudflared`.
6. Đặt lịch sao lưu tự động hằng ngày.
7. Tạo tài khoản quản trị đầu tiên.

Sau khi cài xong, đăng nhập rồi vào **Quản trị → Người dùng** để tạo tài khoản cho các lãnh đạo khác.

### Chọn vị trí lưu trữ

Có 3 thư mục, có thể đặt mỗi thư mục trên một ổ đĩa khác nhau:

| Biến trong `.env` | Chứa gì | Gợi ý |
|---|---|---|
| `DB_PATH` | CSDL SQLite (nhỏ) | SSD, ví dụ `/srv/qlvb/db` |
| `FILES_PATH` | Tệp văn bản (lớn dần) | Ổ dung lượng lớn, ví dụ `/mnt/data/qlvb/files` |
| `BACKUP_PATH` | Bản sao lưu | **Ổ đĩa khác** với hai thư mục trên, ví dụ `/mnt/backup/qlvb` |

**Đổi vị trí sau này:** chạy lại lệnh dưới đây và nhập đường dẫn mới.

```bash
sudo bash deploy/install.sh
```

Script sẽ dừng ứng dụng, dùng `rsync` chép dữ liệu sang chỗ mới, cập nhật `.env` rồi khởi động lại. Thư mục cũ được giữ nguyên để bạn kiểm tra rồi tự xoá.

Các thư mục phải thuộc uid 1000, vì container chạy với user này. Script đã tự cấp quyền. Nếu tự gắn ổ đĩa mới thì chạy:

```bash
sudo chown -R 1000:1000 <thư mục>
```

### Vận hành

```bash
cd /opt/qlvb
docker compose ps                                              # trạng thái
docker compose logs -f app                                     # log ứng dụng
docker compose logs -f cloudflared                             # log tunnel
sudo bash deploy/update.sh                                     # cập nhật: sao lưu → pull → build → kiểm tra → tự quay lui nếu hỏng
sudo bash deploy/update.sh --kiem-tra                          # chỉ xem có bản mới không
docker compose exec -T app python manage.py sao_luu            # sao lưu ngay
curl http://127.0.0.1:8000/healthz                             # kiểm tra nội bộ
```

### Nhúng trực tiếp API LLM hoặc dùng Hermes Agent

1. **Cách khuyến nghị (nhúng trực tiếp trên web, không cần cài thêm dịch vụ trên server):**
   Đăng nhập bằng tài khoản quản trị → mở **Quản trị → Cấu hình AI / LLM** (ngay trong màn hình chính), chọn nhà cung cấp (Google Gemini, OpenAI, Anthropic Claude, OpenRouter, DeepSeek, Groq hoặc endpoint OpenAI-compatible/Ollama), nhập API key (được mã hoá bằng `SECRET_KEY` trong CSDL), bấm **Kiểm tra kết nối API** rồi bật **Kích hoạt cấu hình API trực tiếp trên web**.
   - Với **Google Gemini** và **Anthropic Claude**, hệ thống gửi kèm trực tiếp tệp PDF scan hoặc ảnh văn bản để đọc mà không cần OCR riêng.

2. **Tuỳ chọn dùng Hermes Agent đang chạy sẵn trên server:**
   Khi chưa bật cấu hình trực tiếp trên web, nút "Phân tích & Điền tự động" đọc cấu hình `HERMES_*` trong `.env` và gọi Hermes qua HTTP (`/v1/chat/completions`). Ứng dụng chạy trong Docker nên **không gọi được lệnh `hermes` trên server**. Chỉ cách gọi HTTP dùng được.

1. Bật API HTTP của Hermes, kiểu tương thích OpenAI. Cấu hình bật API và cổng mặc định tuỳ phiên bản Hermes, xem tài liệu của Hermes. Thử ngay trên server:
   ```bash
   curl http://127.0.0.1:8642/v1/models      # đổi 8642 thành cổng Hermes đang dùng
   ```
2. Cho Hermes nhận kết nối từ Docker. Trong container, `localhost` là chính container, không phải server. Ứng dụng gọi server qua tên `host.docker.internal` (đã khai báo trong `docker-compose.yml`). Vì vậy Hermes phải lắng nghe trên địa chỉ cầu nối Docker (thường là `172.17.0.1`) hoặc `0.0.0.0`, không chỉ `127.0.0.1`. Nếu dùng `0.0.0.0`, chặn cổng đó từ Internet:
   ```bash
   sudo ufw allow from 172.16.0.0/12 to any port 8642   # cho các mạng Docker gọi vào
   sudo ufw deny 8642                                    # chặn mọi nơi khác
   ```
   Quy tắc `allow` phải đứng trước `deny` (ufw áp dụng quy tắc khớp đầu tiên). Nếu ufw đang bật mà thiếu dòng `allow`, container sẽ không gọi được Hermes.
   Hermes có hỗ trợ khoá API thì nên đặt, rồi điền vào `HERMES_API_KEY`.
3. Sửa `/opt/qlvb/.env`:
   ```
   HERMES_MODE=http
   HERMES_API_URL=http://host.docker.internal:8642/v1/chat/completions
   HERMES_API_KEY=            # nếu Hermes yêu cầu
   HERMES_MODEL=hermes        # tên model Hermes trả về ở /v1/models
   HERMES_TIMEOUT=60
   ```
   Chạy lại `install.sh` vẫn giữ nguyên các dòng này.
4. Khởi động lại và kiểm tra:
   ```bash
   docker compose up -d
   docker compose exec app python manage.py kiem_tra_hermes
   ```
   Nếu báo lỗi kết nối, kiểm tra lại bước 2. Để `HERMES_MODE=auto` thì khi Hermes lỗi, ứng dụng tự chuyển sang phân tích cục bộ thay vì báo lỗi.

### Sao lưu và khôi phục

**Cron:** file `/etc/cron.d/qlvb` chạy sao lưu lúc 01:30 mỗi ngày. Log ghi vào `/var/log/qlvb-sao-luu.log`.

**Nội dung sao lưu:**
- `BACKUP_PATH/db/db-YYYYmmdd-HHMMSS.sqlite3`: giữ 30 bản CSDL gần nhất.
- `BACKUP_PATH/files/`: bản sao **tăng dần** của tệp văn bản, mỗi lần chỉ chép tệp mới.

**Khôi phục:**
1. Dừng ứng dụng:
   ```bash
   docker compose stop app
   ```
2. Chép bản CSDL muốn khôi phục thành `DB_PATH/db.sqlite3`, rồi xoá hai file `db.sqlite3-wal` và `db.sqlite3-shm` nếu có.
3. Chép lại tệp văn bản:
   ```bash
   rsync -a BACKUP_PATH/files/ FILES_PATH/
   ```
4. Khởi động lại:
   ```bash
   docker compose start app
   ```

Nên đồng bộ thêm `BACKUP_PATH` ra một nơi ngoài server, ví dụ dùng rclone lên Google Drive hoặc OneDrive.

### Bảo mật

- Trong Cloudflare, vào **SSL/TLS → Edge Certificates** và bật **Always Use HTTPS** cùng **HSTS**. Hai việc này làm ở phía Cloudflare thay cho Django; nếu để Django tự chuyển hướng sang HTTPS thì kiểm tra `/healthz` nội bộ sẽ hỏng.
- Server **không mở cổng nào** ra Internet. `cloudflared` tự kết nối ra ngoài tới Cloudflare.
- Cổng 8000 chỉ mở trên `127.0.0.1` để quản trị viên kiểm tra từ chính server.
- Cookie đăng nhập chỉ gửi qua HTTPS, phiên đăng nhập hết hạn sau 12 giờ.
- Tệp văn bản chỉ tải được sau khi đăng nhập.
- Đăng nhập sai 5 lần (cùng tài khoản, cùng IP) thì bị tạm khoá 15 phút; một IP sai quá 30 lần cũng bị khoá. Áp dụng cho cả trang `/quan-tri/`.
- Không dùng Cloudflare Access: ứng dụng tự kiểm tra đăng nhập. Mọi người dùng đã đăng nhập đều xem được văn bản (kể cả PDF) mà không cần qua bước xác thực nào của Cloudflare.
- Log Docker được giới hạn (3 × 10 MB mỗi container) để không làm đầy ổ đĩa.

## Chạy thử trên máy Windows

```powershell
python -m venv $HOME\.venvs\qlvb
& $HOME\.venvs\qlvb\Scripts\python -m pip install -r app\requirements.txt
cd app
& $HOME\.venvs\qlvb\Scripts\python manage.py migrate
& $HOME\.venvs\qlvb\Scripts\python manage.py tao_du_lieu_mau
& $HOME\.venvs\qlvb\Scripts\python manage.py runserver
```

Tài khoản demo là `quantri` và `lanhdao`. Mật khẩu ghi trong `app/core/management/commands/tao_du_lieu_mau.py`.

Chạy test:

```powershell
& $HOME\.venvs\qlvb\Scripts\python manage.py test core
```

## Giới hạn hiện tại

- Tìm kiếm không phân biệt hoa thường chỉ đúng với chữ không dấu. Ví dụ "Đ" và "đ" được coi là khác nhau (do SQLite).
- Chưa có nhắc hạn tự động, báo cáo Excel, nhập dữ liệu từ Excel.
