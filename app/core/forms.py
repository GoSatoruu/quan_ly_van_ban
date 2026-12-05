import os

from django import forms
from django.conf import settings
from django.db.models import Q
from django.forms import inlineformset_factory

from .models import CanBo, DauRaYeuCau, NhiemVu, VanBan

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
