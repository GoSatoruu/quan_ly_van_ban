import os

from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.db.models import Q
from django.forms import inlineformset_factory

from .ai_extract import THONG_TIN_NHA_CUNG_CAP, _kiem_tra_url_an_toan
from .models import CanBo, CauHinhLLM, DauRaYeuCau, NhiemVu, VanBan

User = get_user_model()

DATE = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


def can_bo_chon_duoc(nv=None):
    """Cán bộ còn công tác + những người đang gắn với nhiệm vụ (kể cả đã nghỉ)."""
    dk = Q(con_cong_tac=True)
    if nv is not None and nv.pk:
        ids = {nv.chu_tri_id, nv.nguoi_giao_id, nv.nguoi_duyet_id, *nv.phoi_hop.values_list("pk", flat=True)}
        dk |= Q(pk__in=[i for i in ids if i])
    return CanBo.objects.filter(dk)


class NhiemVuForm(forms.ModelForm):
    ly_do_thay_doi = forms.CharField(
        label="Lý do chuyển giao chủ trì",
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="Bắt buộc khi đổi người chủ trì.",
    )

    class Meta:
        model = NhiemVu
        fields = [
            "tieu_de",
            "noi_dung",
            "pham_vi",
            "dau_vao",
            "nguon_giao_viec",
            "chu_tri",
            "phoi_hop",
            "don_vi",
            "han_hoan_thanh",
            "uu_tien",
            "nguoi_giao",
            "nguoi_duyet",
            "quyen_quyet_dinh",
        ]
        widgets = {
            "noi_dung": forms.Textarea(attrs={"rows": 4}),
            "pham_vi": forms.Textarea(attrs={"rows": 2}),
            "quyen_quyet_dinh": forms.Textarea(attrs={"rows": 2}),
            "han_hoan_thanh": DATE,
            "dau_vao": forms.SelectMultiple(attrs={"size": 8}),
            "phoi_hop": forms.SelectMultiple(attrs={"size": 6}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for f in ("chu_tri", "nguoi_giao", "nguoi_duyet", "phoi_hop"):
            self.fields[f].queryset = can_bo_chon_duoc(self.instance)
        self.fields["dau_vao"].queryset = VanBan.objects.filter(an=False)
        if not self.instance.pk:
            del self.fields["ly_do_thay_doi"]

    def clean(self):
        cd = super().clean()
        if (
            "ly_do_thay_doi" in self.fields
            and "chu_tri" in self.changed_data
            and self.instance.chu_tri_id
            and not cd.get("ly_do_thay_doi", "").strip()
        ):
            self.add_error("ly_do_thay_doi", "Phải ghi lý do khi chuyển giao người chủ trì.")
        chu_tri, phoi_hop = cd.get("chu_tri"), cd.get("phoi_hop")
        if chu_tri and phoi_hop and chu_tri in phoi_hop:
            self.add_error("phoi_hop", "Người chủ trì không đồng thời là người phối hợp.")
        return cd


DauRaFormSet = inlineformset_factory(
    NhiemVu,
    DauRaYeuCau,
    fields=["loai_van_ban", "mo_ta", "tieu_chi"],
    widgets={"tieu_chi": forms.Textarea(attrs={"rows": 1})},
    extra=1,
    can_delete=True,
)


class VanBanForm(forms.ModelForm):
    class Meta:
        model = VanBan
        fields = ["so_ky_hieu", "ngay_ban_hanh", "loai", "chieu", "co_quan_ban_hanh", "trich_yeu", "file", "ghi_chu"]
        widgets = {
            "ngay_ban_hanh": DATE,
            "trich_yeu": forms.Textarea(attrs={"rows": 3}),
            "ghi_chu": forms.Textarea(attrs={"rows": 2}),
        }

    def clean_file(self):
        f = self.cleaned_data.get("file")
        if f and hasattr(f, "size") and "file" in self.changed_data:
            ext = os.path.splitext(f.name)[1].lower()
            if ext not in settings.FILE_UPLOAD_EXTS:
                raise forms.ValidationError(
                    "Chỉ nhận: " + ", ".join(sorted(settings.FILE_UPLOAD_EXTS))
                )
            if f.size > settings.FILE_UPLOAD_MAX_MB * 1024 * 1024:
                raise forms.ValidationError(f"Tệp vượt quá {settings.FILE_UPLOAD_MAX_MB} MB.")
        return f

    def save(self, commit=True):
        vb = super().save(commit=False)
        if "file" in self.changed_data:
            f = self.cleaned_data.get("file")
            vb.ten_file_goc = os.path.basename(f.name) if f else ""
        if commit:
            vb.save()
        return vb


class CanBoForm(forms.ModelForm):
    class Meta:
        model = CanBo
        fields = ["ho_ten", "chuc_vu", "don_vi", "dien_thoai", "email", "con_cong_tac"]


class CauHinhLLMForm(forms.ModelForm):
    api_key_moi = forms.CharField(
        label="Khoá API (API Key)",
        required=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password", "placeholder": "Nhập khoá API mới (để trống nếu giữ nguyên)"}, render_value=False),
        help_text="Khoá được mã hoá bằng SECRET_KEY trước khi lưu vào CSDL và không bao giờ hiển thị lại.",
    )
    xoa_api_key = forms.BooleanField(
        label="Xoá khoá API đã lưu",
        required=False,
    )

    class Meta:
        model = CauHinhLLM
        fields = [
            "kich_hoat",
            "che_do",
            "nha_cung_cap",
            "api_url",
            "model",
            "timeout",
            "nhiet_do",
            "chi_dan_them",
        ]
        widgets = {
            "chi_dan_them": forms.Textarea(attrs={"rows": 3, "placeholder": "Ví dụ: Phòng Tổng hợp viết tắt là PTH; ưu tiên trích xuất hạn từ mục 'Thời gian hoàn thành'..."}),
            "api_url": forms.TextInput(attrs={"placeholder": "Để trống nếu dùng URL mặc định của nhà cung cấp"}),
            "model": forms.TextInput(attrs={"list": "llm-model-suggestions"}),
        }

    def clean_api_url(self):
        url = (self.cleaned_data.get("api_url") or "").strip()
        if url:
            ok, err = _kiem_tra_url_an_toan(url)
            if not ok:
                raise forms.ValidationError(err)
        return url

    def clean_timeout(self):
        t = self.cleaned_data.get("timeout")
        if t is None or t < 5 or t > 300:
            raise forms.ValidationError("Thời gian chờ phải từ 5 đến 300 giây.")
        return t

    def clean_nhiet_do(self):
        temp = self.cleaned_data.get("nhiet_do")
        if temp is None or temp < 0.0 or temp > 1.0:
            raise forms.ValidationError("Temperature phải nằm trong khoảng 0.0 đến 1.0.")
        return round(float(temp), 2)

    def clean(self):
        cd = super().clean()
        kich_hoat = cd.get("kich_hoat")
        che_do = cd.get("che_do")
        ncc = cd.get("nha_cung_cap")
        url = (cd.get("api_url") or "").strip()
        if kich_hoat and che_do in (CauHinhLLM.CheDo.AUTO, CauHinhLLM.CheDo.API):
            if ncc == CauHinhLLM.NhaCungCap.CUSTOM and not url:
                self.add_error("api_url", "Vui lòng nhập địa chỉ API khi chọn nhà cung cấp Tuỳ chỉnh.")
            if not (cd.get("model") or "").strip():
                info = THONG_TIN_NHA_CUNG_CAP.get(ncc, THONG_TIN_NHA_CUNG_CAP["custom"])
                cd["model"] = info["default_model"]
        return cd

    def save(self, commit=True, nguoi_cap_nhat=None):
        cfg = super().save(commit=False)
        if self.cleaned_data.get("xoa_api_key"):
            cfg.dat_api_key("")
        else:
            moi = (self.cleaned_data.get("api_key_moi") or "").strip()
            if moi:
                cfg.dat_api_key(moi)
        if nguoi_cap_nhat is not None:
            cfg.nguoi_cap_nhat = nguoi_cap_nhat
        if commit:
            cfg.save()
        return cfg


class TaiKhoanTaoForm(forms.Form):
    username = forms.CharField(label="Tên đăng nhập", max_length=150)
    first_name = forms.CharField(label="Họ và tên đệm", max_length=150, required=False)
    last_name = forms.CharField(label="Tên", max_length=150, required=False)
    email = forms.EmailField(label="Email", required=False)
    is_staff = forms.BooleanField(label="Quyền Quản trị", required=False)
    is_active = forms.BooleanField(label="Đang hoạt động", required=False, initial=True)
    password1 = forms.CharField(label="Mật khẩu", widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    password2 = forms.CharField(label="Nhập lại mật khẩu", widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    def clean_username(self):
        u = (self.cleaned_data.get("username") or "").strip()
        if not u:
            raise forms.ValidationError("Vui lòng nhập tên đăng nhập.")
        if User.objects.filter(username__iexact=u).exists():
            raise forms.ValidationError("Tên đăng nhập này đã tồn tại.")
        return u

    def clean(self):
        cd = super().clean()
        p1 = cd.get("password1")
        p2 = cd.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "Hai lần nhập mật khẩu chưa khớp.")
        elif p1:
            validate_password(p1)
        return cd

    def save(self):
        cd = self.cleaned_data
        user = User.objects.create_user(
            username=cd["username"],
            email=cd.get("email", ""),
            password=cd["password1"],
            first_name=cd.get("first_name", "").strip(),
            last_name=cd.get("last_name", "").strip(),
            is_staff=bool(cd.get("is_staff")),
            is_active=bool(cd.get("is_active")),
        )
        return user


class TaiKhoanSuaForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["first_name", "last_name", "email", "is_staff", "is_active"]
        labels = {
            "first_name": "Họ và tên đệm",
            "last_name": "Tên",
            "email": "Email",
            "is_staff": "Quyền Quản trị",
            "is_active": "Đang hoạt động",
        }


class DatLaiMatKhauForm(forms.Form):
    password1 = forms.CharField(label="Mật khẩu mới", widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    password2 = forms.CharField(label="Nhập lại mật khẩu mới", widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.target_user = user

    def clean(self):
        cd = super().clean()
        p1 = cd.get("password1")
        p2 = cd.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "Hai lần nhập mật khẩu chưa khớp.")
        elif p1:
            validate_password(p1, user=self.target_user)
        return cd

