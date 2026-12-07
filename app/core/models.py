import base64
import hashlib
import hmac
import os
import secrets
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

SAP_DEN_HAN_NGAY = 3


def ten_nguoi(user):
    if not user:
        return ""
    return user.get_full_name() or user.username


# ---------------------------------------------------------------- Danh bạ cán bộ
class CanBo(models.Model):
    """Người được giao / chủ trì / phối hợp / duyệt. Không cần có tài khoản đăng nhập."""

    ho_ten = models.CharField("Họ tên", max_length=150)
    chuc_vu = models.CharField("Chức vụ", max_length=150, blank=True)
    don_vi = models.CharField("Đơn vị", max_length=200, blank=True)
    dien_thoai = models.CharField("Điện thoại", max_length=30, blank=True)
    email = models.EmailField("Email", blank=True)
    con_cong_tac = models.BooleanField("Còn công tác", default=True)

    class Meta:
        verbose_name = "Cán bộ"
        verbose_name_plural = "Danh bạ cán bộ"
        ordering = ["don_vi", "ho_ten"]

    def __str__(self):
        phu = ", ".join(x for x in (self.chuc_vu, self.don_vi) if x)
        return f"{self.ho_ten} ({phu})" if phu else self.ho_ten


# ---------------------------------------------------------------- Văn bản
class LoaiVanBan(models.TextChoices):
    CONG_VAN = "CV", "Công văn"
    QUYET_DINH = "QD", "Quyết định"
    KE_HOACH = "KH", "Kế hoạch"
    BAO_CAO = "BC", "Báo cáo"
    TO_TRINH = "TTr", "Tờ trình"
    THONG_BAO = "TB", "Thông báo"
    CHI_THI = "CT", "Chỉ thị"
    BIEN_BAN = "BB", "Biên bản"
    KHAC = "KHAC", "Khác"


def duong_dan_file(instance, filename):
    ext = os.path.splitext(filename)[1].lower()
    return f"van_ban/{timezone.now():%Y/%m}/{uuid.uuid4().hex}{ext}"


class VanBan(models.Model):
    class Chieu(models.TextChoices):
        DEN = "den", "Văn bản đến"
        DI = "di", "Văn bản đi"
        NOI_BO = "noi_bo", "Nội bộ"

    so_ky_hieu = models.CharField("Số, ký hiệu", max_length=100, blank=True)
    ngay_ban_hanh = models.DateField("Ngày ban hành", null=True, blank=True)
    trich_yeu = models.TextField("Trích yếu")
    co_quan_ban_hanh = models.CharField("Cơ quan ban hành", max_length=255, blank=True)
    loai = models.CharField("Loại", max_length=10, choices=LoaiVanBan.choices, default=LoaiVanBan.CONG_VAN)
    chieu = models.CharField("Chiều", max_length=10, choices=Chieu.choices, default=Chieu.DEN)
    file = models.FileField("Tệp đính kèm", upload_to=duong_dan_file, blank=True, max_length=255)
    ten_file_goc = models.CharField("Tên tệp gốc", max_length=255, blank=True, editable=False)
    ghi_chu = models.TextField("Ghi chú", blank=True)
    an = models.BooleanField("Đã ẩn", default=False)
    nguoi_tao = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    ngay_tao = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Văn bản"
        verbose_name_plural = "Văn bản"
        ordering = ["-ngay_ban_hanh", "-ngay_tao"]

    @property
    def ten_ngan(self):
        return self.so_ky_hieu or "Không số"

    @property
    def ext(self):
        if not self.file:
            return ""
        return os.path.splitext(self.ten_file_goc or self.file.name)[1].lower()

    @property
    def loai_xem_truoc(self):
        if not self.file:
            return ""
        ext = self.ext
        if ext == ".pdf":
            return "pdf"
        if ext in {".png", ".jpg", ".jpeg"}:
            return "image"
        if ext == ".docx":
            return "docx"
        return "other"

    def __str__(self):
        trich_yeu = self.trich_yeu if len(self.trich_yeu) <= 80 else self.trich_yeu[:77] + "…"
        return f"{self.ten_ngan} – {trich_yeu}"


# ---------------------------------------------------------------- Nhiệm vụ
class NhiemVu(models.Model):
    class TrangThai(models.TextChoices):
        NHAP = "nhap", "Nháp"
        DANG_THUC_HIEN = "dang_th", "Đang thực hiện"
        CHO_DUYET = "cho_duyet", "Chờ duyệt"
        HOAN_THANH = "hoan_thanh", "Hoàn thành"
        TAM_DUNG = "tam_dung", "Tạm dừng"
        HUY = "huy", "Đã huỷ"

    class UuTien(models.IntegerChoices):
        THAP = 1, "Thấp"
        BINH_THUONG = 2, "Bình thường"
        CAO = 3, "Cao"
        KHAN = 4, "Khẩn"

    TRANG_THAI_DONG = (TrangThai.HOAN_THANH, TrangThai.HUY)

    ma = models.CharField("Mã", max_length=20, unique=True, editable=False)
    # Rõ việc
    tieu_de = models.CharField("Tên nhiệm vụ", max_length=300)
    noi_dung = models.TextField("Nội dung, yêu cầu", blank=True)
    pham_vi = models.TextField("Phạm vi", blank=True)
    dau_vao = models.ManyToManyField(
        VanBan, blank=True, related_name="la_dau_vao_cua", verbose_name="Văn bản đầu vào"
    )
    nguon_giao_viec = models.CharField(
        "Nguồn giao việc khác",
        max_length=300,
        blank=True,
        help_text="Khi không có văn bản đầu vào, ví dụ: Kết luận họp giao ban ngày 01/12.",
    )
    # Rõ người
    chu_tri = models.ForeignKey(
        CanBo,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="nhiem_vu_chu_tri",
        verbose_name="Người chủ trì",
    )
    phoi_hop = models.ManyToManyField(
        CanBo, blank=True, related_name="nhiem_vu_phoi_hop", verbose_name="Người phối hợp"
    )
    # Rõ trách nhiệm
    don_vi = models.CharField("Đơn vị chịu trách nhiệm", max_length=200, blank=True)
    # Rõ thẩm quyền
    nguoi_giao = models.ForeignKey(
        CanBo,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="nhiem_vu_da_giao",
        verbose_name="Người giao",
    )
    nguoi_duyet = models.ForeignKey(
        CanBo,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="nhiem_vu_duyet",
        verbose_name="Người duyệt, nghiệm thu",
    )
    quyen_quyet_dinh = models.TextField("Phạm vi được tự quyết", blank=True)
    # Rõ thời gian
    han_hoan_thanh = models.DateField("Hạn hoàn thành", null=True, blank=True)

    trang_thai = models.CharField("Trạng thái", max_length=20, choices=TrangThai.choices, default=TrangThai.NHAP)
    uu_tien = models.PositiveSmallIntegerField("Ưu tiên", choices=UuTien.choices, default=UuTien.BINH_THUONG)
    an = models.BooleanField("Đã ẩn", default=False)
    nguoi_tao = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    ngay_tao = models.DateTimeField(auto_now_add=True)
    ngay_cap_nhat = models.DateTimeField(auto_now=True)
    hoan_thanh_luc = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Nhiệm vụ"
        verbose_name_plural = "Nhiệm vụ"
        ordering = ["han_hoan_thanh", "ma"]

    def __str__(self):
        return f"{self.ma} – {self.tieu_de}"

    def save(self, *args, **kwargs):
        if not self.ma:
            tien_to = f"NV-{timezone.localdate().year}-"
            cuoi = (
                NhiemVu.objects.filter(ma__startswith=tien_to).order_by("-ma").values_list("ma", flat=True).first()
            )
            so = int(cuoi.rsplit("-", 1)[1]) + 1 if cuoi else 1
            self.ma = f"{tien_to}{so:04d}"
        super().save(*args, **kwargs)

    # ---- 6 rõ
    def thieu_6_ro(self):
        """Danh sách (nhóm, mô tả) còn thiếu. Rỗng = đủ 6 rõ."""
        thieu = []
        if not self.chu_tri_id:
            thieu.append(("Rõ người", "Chưa có người chủ trì"))
        if not self.noi_dung.strip():
            thieu.append(("Rõ việc", "Chưa có nội dung, yêu cầu"))
        if not self.nguon_giao_viec.strip() and not self.dau_vao.exists():
            thieu.append(("Rõ việc", "Chưa gắn văn bản đầu vào hoặc ghi nguồn giao việc"))
        if not self.han_hoan_thanh:
            thieu.append(("Rõ thời gian", "Chưa có hạn hoàn thành"))
        if not self.don_vi.strip():
            thieu.append(("Rõ trách nhiệm", "Chưa có đơn vị chịu trách nhiệm"))
        if not self.dau_ra.exists():
            thieu.append(("Rõ sản phẩm", "Chưa có văn bản đầu ra yêu cầu"))
        if not self.nguoi_giao_id:
            thieu.append(("Rõ thẩm quyền", "Chưa có người giao"))
        if not self.nguoi_duyet_id:
            thieu.append(("Rõ thẩm quyền", "Chưa có người duyệt, nghiệm thu"))
        return thieu

    # ---- Thời hạn
    @property
    def dang_mo(self):
        return self.trang_thai not in self.TRANG_THAI_DONG

    @property
    def so_ngay_con_lai(self):
        if not self.han_hoan_thanh:
            return None
        return (self.han_hoan_thanh - timezone.localdate()).days

    @property
    def qua_han(self):
        n = self.so_ngay_con_lai
        return self.dang_mo and n is not None and n < 0

    @property
    def sap_den_han(self):
        n = self.so_ngay_con_lai
        return self.dang_mo and n is not None and 0 <= n <= SAP_DEN_HAN_NGAY

    def tien_do_dau_ra(self):
        ds = list(self.dau_ra.all())
        return sum(1 for d in ds if d.van_ban_id), len(ds)


class MocTienDo(models.Model):
    nhiem_vu = models.ForeignKey(NhiemVu, on_delete=models.CASCADE, related_name="moc")
    ten = models.CharField("Tên mốc", max_length=300)
    han = models.DateField("Hạn", null=True, blank=True)
    hoan_thanh_luc = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Mốc tiến độ"
        verbose_name_plural = "Mốc tiến độ"
        ordering = ["han", "id"]

    def __str__(self):
        return self.ten

    @property
    def qua_han(self):
        return not self.hoan_thanh_luc and self.han and self.han < timezone.localdate()


class DauRaYeuCau(models.Model):
    class TrangThai(models.TextChoices):
        CHUA_NOP = "chua_nop", "Chưa nộp"
        DA_NOP = "da_nop", "Đã nộp"
        DAT = "dat", "Đạt"
        TRA_LAI = "tra_lai", "Trả lại"

    nhiem_vu = models.ForeignKey(NhiemVu, on_delete=models.CASCADE, related_name="dau_ra")
    loai_van_ban = models.CharField(
        "Loại văn bản", max_length=10, choices=LoaiVanBan.choices, default=LoaiVanBan.BAO_CAO
    )
    mo_ta = models.CharField("Sản phẩm yêu cầu", max_length=300)
    tieu_chi = models.TextField("Tiêu chí đạt", blank=True)
    van_ban = models.ForeignKey(
        VanBan,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="la_dau_ra_cua",
        verbose_name="Văn bản đã nộp",
    )
    trang_thai = models.CharField(max_length=20, choices=TrangThai.choices, default=TrangThai.CHUA_NOP)
    nhan_xet = models.TextField("Nhận xét của người duyệt", blank=True)

    class Meta:
        verbose_name = "Đầu ra yêu cầu"
        verbose_name_plural = "Đầu ra yêu cầu"
        ordering = ["id"]

    def __str__(self):
        return f"{self.get_loai_van_ban_display()}: {self.mo_ta}"


class NhatKy(models.Model):
    nhiem_vu = models.ForeignKey(NhiemVu, on_delete=models.CASCADE, related_name="nhat_ky")
    nguoi = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    hanh_dong = models.CharField(max_length=100)
    noi_dung = models.TextField(blank=True)
    thoi_gian = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Nhật ký"
        verbose_name_plural = "Nhật ký"
        ordering = ["-thoi_gian", "-id"]

    @classmethod
    def ghi(cls, nhiem_vu, nguoi, hanh_dong, noi_dung=""):
        return cls.objects.create(nhiem_vu=nhiem_vu, nguoi=nguoi, hanh_dong=hanh_dong, noi_dung=noi_dung)


# ---------------------------------------------------------------- Cấu hình AI / LLM
_ENC_PREFIX = "enc1:"


def ma_hoa_khoa(plaintext):
    """Mã hoá có xác thực (PBKDF2 + stream XOR + HMAC-SHA256) bằng stdlib."""
    raw = (plaintext or "").strip()
    if not raw:
        return ""
    pt = raw.encode("utf-8")
    nonce = secrets.token_bytes(16)
    secret = (settings.SECRET_KEY or "dev").encode("utf-8")
    dk = hashlib.pbkdf2_hmac("sha256", secret, nonce, 10000, len(pt) + 32)
    enc_key, mac_key = dk[: len(pt)], dk[len(pt) :]
    ct = bytes(a ^ b for a, b in zip(pt, enc_key))
    tag = hmac.new(mac_key, nonce + ct, hashlib.sha256).digest()
    return _ENC_PREFIX + base64.urlsafe_b64encode(nonce + tag + ct).decode("ascii")


def giai_ma_khoa(token):
    """Giải mã khoá API đã lưu; trả chuỗi rỗng nếu hỏng hoặc sai SECRET_KEY."""
    if not token or not isinstance(token, str) or not token.startswith(_ENC_PREFIX):
        return ""
    try:
        blob = base64.urlsafe_b64decode(token[len(_ENC_PREFIX) :].encode("ascii"))
    except Exception:
        return ""
    if len(blob) < 48:
        return ""
    nonce, tag, ct = blob[:16], blob[16:48], blob[48:]
    secret = (settings.SECRET_KEY or "dev").encode("utf-8")
    dk = hashlib.pbkdf2_hmac("sha256", secret, nonce, 10000, len(ct) + 32)
    enc_key, mac_key = dk[: len(ct)], dk[len(ct) :]
    expected = hmac.new(mac_key, nonce + ct, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected):
        return ""
    try:
        return bytes(a ^ b for a, b in zip(ct, enc_key)).decode("utf-8")
    except UnicodeDecodeError:
        return ""


def che_khoa(plaintext):
    raw = (plaintext or "").strip()
    if not raw:
        return ""
    if len(raw) <= 8:
        return "••••••••"
    return f"••••••••{raw[-4:]}"


class CauHinhLLM(models.Model):
    """Cấu hình API LLM nhúng trực tiếp trong hệ thống (bản ghi đơn pk=1)."""

    class CheDo(models.TextChoices):
        AUTO = "auto", "Tự động (API trực tiếp → Hermes → Cục bộ)"
        API = "api", "Chỉ dùng API LLM nhúng trực tiếp"
        HERMES = "hermes", "Dùng Hermes Agent (.env)"
        HEURISTIC = "heuristic", "Chỉ phân tích quy tắc cục bộ"

    class NhaCungCap(models.TextChoices):
        GEMINI = "gemini", "Google Gemini API"
        OPENAI = "openai", "OpenAI API"
        ANTHROPIC = "anthropic", "Anthropic Claude API"
        OPENROUTER = "openrouter", "OpenRouter"
        DEEPSEEK = "deepseek", "DeepSeek API"
        GROQ = "groq", "Groq Cloud"
        CUSTOM = "custom", "Tuỳ chỉnh (OpenAI-compatible / Ollama / vLLM)"

    kich_hoat = models.BooleanField("Bật cấu hình trực tiếp trên web", default=False)
    che_do = models.CharField("Chế độ chạy", max_length=20, choices=CheDo.choices, default=CheDo.AUTO)
    nha_cung_cap = models.CharField(
        "Nhà cung cấp", max_length=30, choices=NhaCungCap.choices, default=NhaCungCap.GEMINI
    )
    api_url = models.CharField(
        "Địa chỉ API (Endpoint)",
        max_length=500,
        blank=True,
        help_text="Để trống để dùng URL mặc định của nhà cung cấp; bắt buộc khi chọn Tuỳ chỉnh.",
    )
    api_key_ma_hoa = models.TextField("Khoá API (đã mã hoá)", blank=True, editable=False)
    model = models.CharField("Tên model", max_length=150, blank=True, default="gemini-2.5-flash")
    timeout = models.PositiveSmallIntegerField("Thời gian chờ (giây)", default=60)
    nhiet_do = models.FloatField("Temperature (0.0 – 1.0)", default=0.1)
    chi_dan_them = models.TextField(
        "Chỉ dẫn nghiệp vụ bổ sung cho cơ quan",
        blank=True,
        help_text="Ví dụ: quy ước viết tắt phòng ban, định dạng số ký hiệu hoặc tiêu chí đầu ra riêng.",
    )
    nguoi_cap_nhat = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    cap_nhat_luc = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Cấu hình AI / LLM"
        verbose_name_plural = "Cấu hình AI / LLM"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def lay(cls):
        return cls.objects.filter(pk=1).first() or cls(pk=1)

    def dat_api_key(self, raw):
        self.api_key_ma_hoa = ma_hoa_khoa(raw)

    def lay_api_key(self):
        return giai_ma_khoa(self.api_key_ma_hoa)

    @property
    def co_api_key(self):
        return bool(self.lay_api_key())

    @property
    def api_key_che(self):
        return che_khoa(self.lay_api_key())

    def __str__(self):
        return f"{self.get_nha_cung_cap_display()} ({self.model or 'mặc định'})"
