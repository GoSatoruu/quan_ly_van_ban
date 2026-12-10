# Quản lý văn bản & nhiệm vụ

Web app để **lãnh đạo đơn vị** cùng theo dõi các nhiệm vụ chung theo phương châm **6 rõ**. Mỗi nhiệm vụ đi từ **văn bản đầu vào** đến **văn bản đầu ra**. Ứng dụng chạy trên Ubuntu Server và được truy cập qua **Cloudflare Tunnel**. Kế hoạch tổng thể nằm trong [PLAN.md](PLAN.md).

> **Triển khai bằng AI agent** (Hermes chạy trên server, v.v.): đọc [AGENTS.md](AGENTS.md). Các script `deploy/install.sh`, `deploy/update.sh` và `deploy/manage.sh` chạy được hoàn toàn không cần hỏi đáp và trả về trạng thái `QLVB_KET_QUA=…` để agent xử lý.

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
2. Ở bước cài connector, chọn bất kỳ hệ điều hành nào rồi copy **token**. Token là chuỗi dài nằm sau `--token` (script cài `cloudflared` và dùng token này, không cần chạy lệnh Cloudflare đưa ra).
3. Vào tab **Public Hostname** và thêm một dòng:
   - Subdomain/Domain: ví dụ `vanban.tenmien.vn`
   - Service: `HTTP` → `localhost:8000`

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

1. Cài gói còn thiếu (python3, venv, curl, git) bằng apt.
2. **Hỏi vị trí lưu trữ** (mục bên dưới).
3. Hỏi tên miền và token của tunnel.
4. Tạo file `.env` với quyền 600, trong đó có `SECRET_KEY` ngẫu nhiên.
5. Tạo virtualenv `.venv`, cài thư viện, chạy `migrate` và `collectstatic`.
6. Cài dịch vụ systemd `qlvb` (gunicorn, chạy bằng tài khoản `QLVB_USER`, mặc định là người chạy `sudo`) và `qlvb-tunnel` (cloudflared, nếu có token).
7. Đặt lịch sao lưu tự động hằng ngày và xoay vòng log.
8. Tạo tài khoản quản trị đầu tiên.

Ứng dụng **không chạy trong Docker**. Nếu server đang chạy bản Docker cũ của dự án này, `install.sh` tự dừng container cũ (không xoá dữ liệu) rồi chuyển sang chạy trực tiếp.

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

Các thư mục phải thuộc tài khoản chạy dịch vụ (`QLVB_USER` trong `.env`). Script đã tự cấp quyền. Nếu tự gắn ổ đĩa mới thì chạy:

```bash
sudo chown -R <QLVB_USER>: <thư mục>
```

### Vận hành

```bash
cd /opt/qlvb
systemctl status qlvb qlvb-tunnel                              # trạng thái dịch vụ
journalctl -u qlvb -f                                          # log dịch vụ (systemd)
sudo bash deploy/update.sh                                     # cập nhật: sao lưu → pull → cài thư viện → khởi động lại → tự quay lui nếu hỏng
sudo bash deploy/update.sh --kiem-tra                          # chỉ xem có bản mới không
bash deploy/manage.sh sao_luu                                  # sao lưu ngay (manage.sh = manage.py với đúng .env và virtualenv)
curl http://127.0.0.1:8000/healthz                             # kiểm tra nội bộ
```

### Nhật ký lỗi (lưu ngay trong repo)

Mọi log nằm ở `<repo>/logs/` (đổi bằng `LOG_DIR` trong `.env`). Thư mục này đã được `.gitignore`, không bị commit.

| Tệp | Nội dung |
|---|---|
| `logs/loi.log` | Mọi lỗi mức ERROR kèm traceback: lỗi 500, ngoại lệ chưa bắt, lỗi gọi Hermes CLI (mã thoát, stderr, đầu ra không phải JSON, quá thời gian) |
| `logs/canh-bao.log` | Từ WARNING trở lên: cảnh báo gọi API LLM, cảnh báo của Django |
| `logs/gunicorn-loi.log` | Lỗi khởi động/worker của gunicorn |
| `logs/gunicorn-truy-cap.log` | Nhật ký truy cập |
| `logs/sao-luu.log` | Kết quả sao lưu hằng ngày |
| `logs/trien-khai.log` | Mọi lần chạy `install.sh` / `update.sh` |

`loi.log` và `canh-bao.log` tự xoay vòng (5 MB × 5 tệp); các tệp còn lại xoay vòng bằng logrotate hằng tuần. Xem nhanh: `tail -n 50 logs/loi.log`.

Nếu muốn hệ thống tự động đẩy lỗi `ERROR`+ lên GitHub Issue (có gộp lỗi trùng và che dữ liệu nhạy cảm), đặt `GITHUB_ISSUE_ENABLED=1`, `GITHUB_ISSUE_TOKEN=<fine-grained PAT>` (quyền `Issues: Read and write`, nên dùng repo private) trong `.env`, rồi chạy `bash deploy/manage.sh kiem_tra_github` để kiểm tra.

### Nhúng trực tiếp API LLM hoặc dùng Hermes Agent

1. **API LLM nhúng trên web (không cần cài thêm gì trên server):**
   Đăng nhập bằng tài khoản quản trị → mở **Quản trị → Cấu hình AI / LLM**, chọn nhà cung cấp (Google Gemini, OpenAI, Anthropic Claude, OpenRouter, DeepSeek, Groq hoặc endpoint OpenAI-compatible/Ollama), nhập API key (được mã hoá bằng `SECRET_KEY` trong CSDL), bấm **Kiểm tra kết nối API** rồi bật **Kích hoạt cấu hình API trực tiếp trên web**.
   - Với **Google Gemini** và **Anthropic Claude**, hệ thống gửi kèm trực tiếp tệp PDF scan hoặc ảnh văn bản để đọc mà không cần OCR riêng.

2. **Hermes Agent chạy sẵn trên server, gọi trực tiếp qua CLI:**
   Khi chưa bật cấu hình trên web, nút "Phân tích & Điền tự động" chạy lệnh `hermes` trên server (qua `subprocess`, không qua API/HTTP, không qua shell) và đọc JSON từ đầu ra. Vì ứng dụng chạy trực tiếp trên server nên không cần mở cổng hay cấu hình mạng nào.
   - Dịch vụ chạy bằng đúng tài khoản đã cài Hermes (`QLVB_USER`) nên dùng chung cấu hình/khoá của Hermes (`~/.hermes`). `install.sh` tự dò lệnh `hermes` của tài khoản đó và ghi đường dẫn đầy đủ vào `HERMES_CLI_CMD`.
   - Cấu hình trong `/opt/qlvb/.env` (chạy lại `install.sh` giữ nguyên các dòng này):
     ```
     HERMES_MODE=auto                   # auto | cli | heuristic
     HERMES_CLI_CMD=/home/ubuntu/.local/bin/hermes chat -q
     HERMES_TIMEOUT=120
     ```
     Nội dung yêu cầu được thêm vào cuối lệnh làm một đối số; nếu lệnh có `{prompt}` thì thay vào đúng chỗ đó. `HERMES_MODE=auto`: có lệnh thì dùng Hermes, lỗi hoặc không có thì tự dùng phân tích cục bộ. `cli`: luôn dùng Hermes và báo lỗi rõ khi hỏng.
   - Hạn chế: CLI không đính kèm được tệp PDF/ảnh nhị phân, nên Hermes chỉ nhận **văn bản đã trích xuất** (tối đa ~100 KB). PDF scan/ảnh cần cấu hình API ở mục 1.
   - Kiểm tra:
     ```bash
     bash deploy/manage.sh kiem_tra_hermes
     ```
     Khi lỗi, xem `logs/loi.log`.

### Sao lưu và khôi phục

**Cron:** file `/etc/cron.d/qlvb` chạy sao lưu lúc 01:30 mỗi ngày. Log ghi vào `logs/sao-luu.log` trong repo.

**Nội dung sao lưu:**
- `BACKUP_PATH/db/db-YYYYmmdd-HHMMSS.sqlite3`: giữ 30 bản CSDL gần nhất.
- `BACKUP_PATH/files/`: bản sao **tăng dần** của tệp văn bản, mỗi lần chỉ chép tệp mới.

**Khôi phục:**
1. Dừng ứng dụng:
   ```bash
   sudo systemctl stop qlvb
   ```
2. Chép bản CSDL muốn khôi phục thành `DB_PATH/db.sqlite3`, rồi xoá hai file `db.sqlite3-wal` và `db.sqlite3-shm` nếu có.
3. Chép lại tệp văn bản:
   ```bash
   rsync -a BACKUP_PATH/files/ FILES_PATH/
   ```
4. Khởi động lại:
   ```bash
   sudo chown -R <QLVB_USER>: DB_PATH FILES_PATH
   sudo systemctl start qlvb
   ```

Nên đồng bộ thêm `BACKUP_PATH` ra một nơi ngoài server, ví dụ dùng rclone lên Google Drive hoặc OneDrive.

### Bảo mật

- Trong Cloudflare, vào **SSL/TLS → Edge Certificates** và bật **Always Use HTTPS** cùng **HSTS**. Hai việc này làm ở phía Cloudflare thay cho Django; nếu để Django tự chuyển hướng sang HTTPS thì kiểm tra `/healthz` nội bộ sẽ hỏng.
- Server **không mở cổng nào** ra Internet. `cloudflared` tự kết nối ra ngoài tới Cloudflare.
- Gunicorn chỉ lắng nghe trên `127.0.0.1:8000`.
- Cookie đăng nhập chỉ gửi qua HTTPS, phiên đăng nhập hết hạn sau 12 giờ.
- Tệp văn bản chỉ tải được sau khi đăng nhập.
- Đăng nhập sai 5 lần (cùng tài khoản, cùng IP) thì bị tạm khoá 15 phút; một IP sai quá 30 lần cũng bị khoá. Áp dụng cho cả trang `/quan-tri/`.
- Không dùng Cloudflare Access: ứng dụng tự kiểm tra đăng nhập. Mọi người dùng đã đăng nhập đều xem được văn bản (kể cả PDF) mà không cần qua bước xác thực nào của Cloudflare.
- Log được xoay vòng và giới hạn dung lượng để không làm đầy ổ đĩa. Log có thể chứa đoạn văn bản/traceback nên thư mục `logs/` thuộc `QLVB_USER`, đừng commit hay gửi ra ngoài.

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
