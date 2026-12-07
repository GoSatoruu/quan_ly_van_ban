from django.contrib import admin

from .models import CanBo, CauHinhLLM, DauRaYeuCau, MocTienDo, NhatKy, NhiemVu, VanBan


@admin.register(CanBo)
class CanBoAdmin(admin.ModelAdmin):
    list_display = ("ho_ten", "chuc_vu", "don_vi", "dien_thoai", "con_cong_tac")
    list_filter = ("con_cong_tac", "don_vi")
    search_fields = ("ho_ten", "don_vi")


@admin.register(VanBan)
class VanBanAdmin(admin.ModelAdmin):
    list_display = ("so_ky_hieu", "ngay_ban_hanh", "loai", "chieu", "trich_yeu", "an")
    list_filter = ("chieu", "loai", "an")
    search_fields = ("so_ky_hieu", "trich_yeu", "co_quan_ban_hanh")


class DauRaInline(admin.TabularInline):
    model = DauRaYeuCau
    extra = 0


class MocInline(admin.TabularInline):
    model = MocTienDo
    extra = 0


@admin.register(NhiemVu)
class NhiemVuAdmin(admin.ModelAdmin):
    list_display = ("ma", "tieu_de", "chu_tri", "han_hoan_thanh", "trang_thai", "an")
    list_filter = ("trang_thai", "an", "don_vi")
    search_fields = ("ma", "tieu_de", "noi_dung")
    filter_horizontal = ("dau_vao", "phoi_hop")
    inlines = [DauRaInline, MocInline]


@admin.register(NhatKy)
class NhatKyAdmin(admin.ModelAdmin):
    list_display = ("thoi_gian", "nhiem_vu", "nguoi", "hanh_dong")
    readonly_fields = ("nhiem_vu", "nguoi", "hanh_dong", "noi_dung", "thoi_gian")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CauHinhLLM)
class CauHinhLLMAdmin(admin.ModelAdmin):
    list_display = ("nha_cung_cap", "model", "che_do", "kich_hoat", "cap_nhat_luc")
    exclude = ("api_key_ma_hoa",)
