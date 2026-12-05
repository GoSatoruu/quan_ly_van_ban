from django import template

from core.models import ten_nguoi

register = template.Library()


@register.filter
def ten(nguoi):
    """Tên ngắn: cán bộ → họ tên; tài khoản → họ tên hoặc username."""
    if nguoi is None:
        return ""
    if hasattr(nguoi, "ho_ten"):
        return nguoi.ho_ten
    return ten_nguoi(nguoi)


@register.filter
def nhan_han(nv):
    """Chuỗi mô tả hạn: 'quá 3 ngày', 'hôm nay', 'còn 5 ngày'."""
    n = nv.so_ngay_con_lai
    if n is None or not nv.dang_mo:
        return ""
    if n < 0:
        return f"quá {-n} ngày"
    if n == 0:
        return "hôm nay"
    return f"còn {n} ngày"


@register.filter
def lop_han(nv):
    if nv.qua_han:
        return "han-qua"
    if nv.sap_den_han:
        return "han-sap"
    return ""


@register.simple_tag(takes_context=True)
def url_loc(context, **kwargs):
    """Giữ các tham số hiện tại, thay các khoá được truyền vào, bỏ 'open' và 'trang'."""
    params = context["request"].GET.copy()
    for k in ("open", "trang"):
        params.pop(k, None)
    for k, v in kwargs.items():
        if v in (None, ""):
            params.pop(k, None)
        else:
            params[k] = v
    s = params.urlencode()
    return f"?{s}" if s else "?"


@register.filter
def sau_ro(nv):
    """6 rõ của một nhiệm vụ: [(tên, đạt?)]. Dùng dữ liệu đã prefetch (dau_vao, dau_ra) — không tốn thêm truy vấn."""
    dau_vao = list(nv.dau_vao.all())
    dau_ra = list(nv.dau_ra.all())
    return [
        ("Rõ việc", bool(nv.noi_dung.strip()) and (bool(nv.nguon_giao_viec.strip()) or bool(dau_vao))),
        ("Rõ người", bool(nv.chu_tri_id)),
        ("Rõ thời gian", bool(nv.han_hoan_thanh)),
        ("Rõ trách nhiệm", bool(nv.don_vi.strip())),
        ("Rõ sản phẩm", bool(dau_ra)),
        ("Rõ thẩm quyền", bool(nv.nguoi_giao_id and nv.nguoi_duyet_id)),
    ]


@register.filter
def so_dat(ds):
    return sum(1 for _, ok in ds if ok)
