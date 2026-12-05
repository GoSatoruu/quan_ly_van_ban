# Kế hoạch: Ứng dụng web Quản lý văn bản & nhiệm vụ ("6 rõ")

## 1. Mục tiêu

Web app tự host trên server cá nhân, dùng để:
- Theo dõi **nhiệm vụ** phát sinh từ **1 hoặc nhiều văn bản đầu vào**.
- Mỗi nhiệm vụ yêu cầu **1 hoặc nhiều văn bản đầu ra**; nhiệm vụ chỉ "xong" khi đủ đầu ra.
- Mỗi nhiệm vụ bắt buộc thể hiện đủ **6 rõ**: rõ người, rõ việc, rõ thời gian, rõ trách nhiệm, rõ sản phẩm, rõ thẩm quyền.
- Giao diện tối giản: **một bảng chính**, bấm vào hàng → **hiện chi tiết**.

## 2. Ánh xạ "6 rõ" vào dữ liệu

| Nguyên tắc | Trường dữ liệu trong Nhiệm vụ | Ràng buộc |
|---|---|---|
| **Rõ người** | `chu_tri` (1 người), `phoi_hop` (nhiều người/đơn vị) | Bắt buộc đúng 1 người chủ trì |
| **Rõ việc** | `tieu_de`, `noi_dung`, `pham_vi`, liên kết **văn bản đầu vào** | Bắt buộc ≥ 1 văn bản đầu vào (hoặc ghi rõ "giao miệng/họp") |
| **Rõ thời gian** | `han_hoan_thanh`, danh sách `moc_tien_do` (tên mốc, hạn, đã xong?) | Bắt buộc có hạn; tự đánh dấu **Quá hạn / Sắp đến hạn** |
| **Rõ trách nhiệm** | `don_vi_chiu_trach_nhiem`, nhật ký thay đổi (ai đổi gì, khi nào), lịch sử chuyển giao chủ trì | Mọi chuyển giao phải ghi lý do |
| **Rõ sản phẩm** | Danh sách **đầu ra yêu cầu**: loại văn bản, mô tả, tiêu chí đạt → gắn văn bản thực tế khi có | Bắt buộc ≥ 1 đầu ra yêu cầu |
| **Rõ thẩm quyền** | `nguoi_giao`, `nguoi_duyet` (nghiệm thu), `quyen_quyet_dinh` (ghi chú phạm vi được tự quyết) | Chỉ `nguoi_duyet` được chuyển trạng thái sang **Hoàn thành** |

> Nhiệm vụ thiếu bất kỳ "rõ" nào → lưu được dưới dạng **Nháp**, hiện cảnh báo, không cho chuyển sang "Đang thực hiện".

## 3. Mô hình dữ liệu

```
VanBan (văn bản)
  id, so_ky_hieu, ngay_ban_hanh, trich_yeu, co_quan_ban_hanh,
  loai (CV, QĐ, KH, BC, TTr...), chieu (đến / đi / nội bộ),
  file_dinh_kem (PDF/DOCX), ghi_chu, ngay_tao

NhiemVu (nhiệm vụ)
  id, ma (NV-2026-001), tieu_de, noi_dung, pham_vi,
  chu_tri_id, don_vi, nguoi_giao_id, nguoi_duyet_id, quyen_quyet_dinh,
  han_hoan_thanh, trang_thai, uu_tien, ngay_tao

NhiemVu_DauVao        (n–n)   nhiem_vu_id, van_ban_id
NhiemVu_PhoiHop       (n–n)   nhiem_vu_id, nguoi_dung_id
MocTienDo                     nhiem_vu_id, ten, han, hoan_thanh_luc
DauRaYeuCau                   nhiem_vu_id, loai_van_ban, mo_ta, tieu_chi,
                              van_ban_id (NULL đến khi nộp), trang_thai (chờ / đã nộp / đạt / trả lại)
NhatKy                        nhiem_vu_id, nguoi_dung_id, hanh_dong, noi_dung, thoi_gian
NguoiDung                     id, ho_ten, don_vi, email, vai_tro (admin / lãnh đạo / chuyên viên)
```

Một văn bản có thể vừa là **đầu ra** của nhiệm vụ A vừa là **đầu vào** của nhiệm vụ B → tạo được chuỗi truy vết.

### Vòng đời nhiệm vụ

```
Nháp → Đang thực hiện → Chờ duyệt → Hoàn thành
                ↑            │
                └── Trả lại ─┘          (+ Tạm dừng / Huỷ; "Quá hạn" là cờ tính tự động)
```

- **Chờ duyệt**: chỉ khi mọi đầu ra yêu cầu đã gắn văn bản.
- **Hoàn thành**: chỉ người duyệt bấm, sau khi đánh giá từng đầu ra "đạt".

## 4. Giao diện (tối giản)

### 4.1 Trang chính: Bảng nhiệm vụ

| Mã | Nhiệm vụ | VB đầu vào | Chủ trì | Hạn | Đầu ra | Trạng thái |
|---|---|---|---|---|---|---|
| NV-001 | Xây dựng KH chuyển đổi số | CV 123/UBND | Nguyễn A | 15/12 (còn 10 ngày) | 1/2 | Đang thực hiện |

- Thanh trên cùng: ô tìm kiếm, lọc nhanh (Của tôi · Quá hạn · Sắp đến hạn · Chờ duyệt · Tất cả), nút **+ Nhiệm vụ**.
- Màu cờ hạn: đỏ = quá hạn, cam = ≤ 3 ngày, xám = bình thường.
- Sắp xếp mặc định: quá hạn → hạn gần nhất.

### 4.2 Bấm vào hàng → Ngăn chi tiết (trượt từ phải, không rời trang)

Chia theo 6 khối "rõ":
1. **Rõ việc** – nội dung, phạm vi, danh sách văn bản đầu vào (bấm mở file).
2. **Rõ người** – chủ trì, phối hợp.
3. **Rõ thời gian** – hạn, các mốc tiến độ (tick hoàn thành).
4. **Rõ sản phẩm** – danh sách đầu ra yêu cầu, mỗi dòng có nút "Gắn/Tải văn bản" và trạng thái đạt/trả lại.
5. **Rõ thẩm quyền** – người giao, người duyệt, phạm vi tự quyết; nút Gửi duyệt / Duyệt / Trả lại.
6. **Rõ trách nhiệm** – đơn vị chịu trách nhiệm + nhật ký hoạt động.

### 4.3 Trang phụ: Bảng văn bản

Cùng kiểu bảng + ngăn chi tiết. Chi tiết văn bản hiển thị: "Là đầu vào của nhiệm vụ…", "Là đầu ra của nhiệm vụ…".

## 5. Công nghệ đề xuất

| Thành phần | Lựa chọn | Lý do |
|---|---|---|
| Backend | **Python + Django** | Có sẵn đăng nhập, phân quyền, ORM, trang admin để nhập liệu nhanh |
| Giao diện | Django templates + **HTMX** (+ chút Alpine.js) | Bảng + ngăn chi tiết không cần SPA, ít code JS |
| CSDL | **SQLite** (đủ cho < 50 người dùng); chuyển PostgreSQL khi cần | Không phải vận hành DB riêng |
| Lưu file | Thư mục trên đĩa (`/data/files`), tên file theo UUID | Đơn giản, dễ backup |
| Triển khai | **Docker Compose**: app (gunicorn) + **Caddy** (reverse proxy, HTTPS tự động) | Một lệnh để chạy/cập nhật |
| Truy cập | Nếu chỉ dùng nội bộ: **Tailscale** / VPN, không mở cổng ra Internet | An toàn nhất cho văn bản công vụ |
| Sao lưu | Cron hằng ngày: dump SQLite + nén thư mục file → ổ khác / rclone lên cloud, giữ 30 bản | |

## 6. Bảo mật & vận hành

- Đăng nhập bắt buộc; mật khẩu băm (mặc định Django); tuỳ chọn 2FA (TOTP).
- Phân quyền: chuyên viên thấy nhiệm vụ mình chủ trì/phối hợp; lãnh đạo thấy theo đơn vị; admin thấy tất cả.
- File tải về qua view có kiểm quyền (không public thư mục file).
- Nhật ký mọi thay đổi (không xoá cứng nhiệm vụ/văn bản, chỉ ẩn).
- Giới hạn loại file (PDF, DOCX, XLSX, ảnh) và dung lượng (vd. 25 MB).

## 7. Lộ trình

| Giai đoạn | Nội dung | Ước lượng |
|---|---|---|
| **0. Chuẩn bị** | Chốt danh mục loại văn bản, đơn vị, người dùng; chuẩn bị server (Docker, domain/Tailscale) | 1–2 ngày |
| **1. MVP** | Model dữ liệu; CRUD văn bản + upload file; CRUD nhiệm vụ với 6 rõ; bảng chính + ngăn chi tiết; gắn đầu vào/đầu ra; trạng thái & cờ quá hạn | 1–2 tuần |
| **2. Quy trình** | Gửi duyệt / duyệt / trả lại; mốc tiến độ; nhật ký; phân quyền theo vai trò | 1 tuần |
| **3. Triển khai** | Docker Compose + Caddy; backup tự động; nhập dữ liệu ban đầu (import từ Excel) | 2–3 ngày |
| **4. Tiện ích (tuỳ chọn)** | Nhắc hạn qua email/Telegram; xuất Excel báo cáo tình hình thực hiện; thống kê theo người/đơn vị; tìm kiếm toàn văn trong PDF (OCR) | theo nhu cầu |

## 8. Tiêu chí nghiệm thu MVP

- [ ] Tạo nhiệm vụ gắn ≥ 1 văn bản đầu vào và ≥ 1 đầu ra yêu cầu; thiếu "rõ" nào thì báo rõ thiếu gì.
- [ ] Bảng chính tải < 1 giây với 1.000 nhiệm vụ; bấm hàng mở chi tiết không tải lại trang.
- [ ] Không thể chuyển "Hoàn thành" khi còn đầu ra chưa gắn văn bản hoặc không phải người duyệt.
- [ ] Từ một văn bản, xem được các nhiệm vụ liên quan (đầu vào và đầu ra).
- [ ] Backup chạy tự động và khôi phục thử thành công.

## 9. Câu hỏi cần chốt

1. Số người dùng dự kiến? Chỉ mình bạn hay cả đơn vị (có cần phân quyền nhiều cấp)?
2. Truy cập từ Internet hay chỉ nội bộ/VPN?
3. Server cá nhân chạy hệ điều hành gì (Linux/Windows/NAS)?
4. Có cần nhập dữ liệu cũ từ Excel/sổ theo dõi hiện có không?
5. Có cần nhắc hạn tự động (email, Zalo, Telegram) ngay từ MVP không?
