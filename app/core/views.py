"""Mọi người dùng đăng nhập là lãnh đạo đơn vị: xem và thao tác trên toàn bộ nhiệm vụ chung.
Ai làm gì đều được ghi vào nhật ký."""

import io
import json
import mimetypes
import os
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, timedelta
from functools import wraps
from pathlib import Path
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.management import call_command
from django.core.paginator import Paginator
from django.db import connection, transaction
from django.db.models import Case, Count, F, IntegerField, Q, When
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_POST

from .ai_extract import (
    TEXT_EXTS,
    THONG_TIN_NHA_CUNG_CAP,
    kiem_tra_ket_noi_llm,
    lay_cau_hinh_llm_hieu_luc,
    trich_xuat_nhiem_vu_tu_tep,
    trich_xuat_thong_tin_van_ban,
)
from .dang_nhap import dang_bi_khoa_tai_khoan, xoa_khoa_dang_nhap
from .forms import (
    CanBoForm,
    CauHinhLLMForm,
    DatLaiMatKhauForm,
    DauRaFormSet,
    NhiemVuForm,
    TaiKhoanSuaForm,
    TaiKhoanTaoForm,
    VanBanForm,
)
from .models import (
    SAP_DEN_HAN_NGAY,
    CanBo,
    CauHinhLLM,
    DauRaYeuCau,
    LoaiVanBan,
    MocTienDo,
    NhatKy,
    NhiemVu,
    VanBan,
)

User = get_user_model()

TT = NhiemVu.TrangThai
DR = DauRaYeuCau.TrangThai

BO_LOC = [
    ("qua_han", "Quá hạn"),
    ("sap_den_han", "Sắp đến hạn"),
    ("cho_duyet", "Chờ duyệt"),
    ("dang_mo", "Đang mở"),
    ("nhap", "Nháp"),
    ("tat_ca", "Tất cả"),
]


def _url_mo(name, pk):
    return f"{reverse(name)}?{urlencode({'open': pk})}"


def _next(request, mac_dinh):
    nxt = request.POST.get("next") or request.GET.get("next")
    if nxt and url_has_allowed_host_and_scheme(nxt, {request.get_host()}, request.is_secure()):
        return nxt
    return mac_dinh


def _nhiem_vu():
    return NhiemVu.objects.filter(an=False)


def _loc_nhiem_vu(qs, loc):
    hom_nay = timezone.localdate()
    mo = ~Q(trang_thai__in=NhiemVu.TRANG_THAI_DONG)
    if loc == "qua_han":
        return qs.filter(mo, han_hoan_thanh__lt=hom_nay)
    if loc == "sap_den_han":
        return qs.filter(mo, han_hoan_thanh__gte=hom_nay, han_hoan_thanh__lte=hom_nay + timedelta(SAP_DEN_HAN_NGAY))
    if loc == "cho_duyet":
        return qs.filter(trang_thai=TT.CHO_DUYET)
    if loc == "nhap":
        return qs.filter(trang_thai=TT.NHAP)
    if loc == "dang_mo":
        return qs.filter(mo)
    return qs


# ====================================================================== Nhiệm vụ
@login_required
def nhiem_vu_list(request):
    loc = request.GET.get("loc", "dang_mo")
    if loc not in dict(BO_LOC):
        loc = "dang_mo"
    q = request.GET.get("q", "").strip()
    don_vi = request.GET.get("don_vi", "").strip()

    goc = _nhiem_vu()
    if don_vi:
        goc = goc.filter(don_vi=don_vi)
    dem = {k: _loc_nhiem_vu(goc, k).count() for k, _ in BO_LOC}

    qs = _loc_nhiem_vu(goc, loc)
    if q:
        qs = qs.filter(
            Q(ma__icontains=q)
            | Q(tieu_de__icontains=q)
            | Q(noi_dung__icontains=q)
            | Q(don_vi__icontains=q)
            | Q(dau_vao__so_ky_hieu__icontains=q)
            | Q(dau_vao__trich_yeu__icontains=q)
            | Q(chu_tri__ho_ten__icontains=q)
        ).distinct()
    qs = (
        qs.select_related("chu_tri")
        .prefetch_related("dau_vao", "dau_ra__van_ban")
        .annotate(
            _dong=Case(
                When(trang_thai__in=NhiemVu.TRANG_THAI_DONG, then=1), default=0, output_field=IntegerField()
            )
        )
        .order_by("_dong", F("han_hoan_thanh").asc(nulls_last=True), "-uu_tien", "ma")
    )
    ds_don_vi = (
        _nhiem_vu().exclude(don_vi="").values_list("don_vi", flat=True).distinct().order_by("don_vi")
    )
    trang = Paginator(qs, 50).get_page(request.GET.get("trang"))
    return render(
        request,
        "core/nhiem_vu_list.html",
        {"trang": trang, "loc": loc, "q": q, "bo_loc": BO_LOC, "dem": dem, "don_vi": don_vi,
         "ds_don_vi": ds_don_vi},
    )


@login_required
def nhiem_vu_chi_tiet(request, pk):
    nv = get_object_or_404(_nhiem_vu().select_related("chu_tri", "nguoi_giao", "nguoi_duyet"), pk=pk)
    tt = nv.trang_thai
    sua_dau_ra = tt in (TT.NHAP, TT.DANG_THUC_HIEN)
    ctx = {
        "nv": nv,
        "dau_vao": nv.dau_vao.all(),
        "phoi_hop": nv.phoi_hop.all(),
        "moc": nv.moc.all(),
        "dau_ra": list(nv.dau_ra.select_related("van_ban")),
        "nhat_ky": nv.nhat_ky.select_related("nguoi")[:50],
        "thieu": nv.thieu_6_ro(),
        "q_sua": nv.dang_mo,
        "q_moc": nv.dang_mo,
        "q_dau_ra": sua_dau_ra,
        "q_nop": sua_dau_ra,
        "q_danh_gia": tt in (TT.DANG_THUC_HIEN, TT.CHO_DUYET),
        "q_bat_dau": tt == TT.NHAP,
        "q_gui_duyet": tt == TT.DANG_THUC_HIEN,
        "q_nghiem_thu": tt in (TT.DANG_THUC_HIEN, TT.CHO_DUYET),
        "q_tra_lai": tt == TT.CHO_DUYET,
        "q_tam_dung": tt in (TT.NHAP, TT.DANG_THUC_HIEN),
        "q_tiep_tuc": tt == TT.TAM_DUNG,
        "q_huy": nv.dang_mo,
        "q_mo_lai": not nv.dang_mo,
        "van_ban_chon": VanBan.objects.filter(an=False)[:500],
        "loai_van_ban": LoaiVanBan.choices,
    }
    return render(request, "core/_nhiem_vu_chi_tiet.html", ctx)


def _luu_nhiem_vu(request, nv, tao_moi, initial=None):
    form = NhiemVuForm(request.POST or None, instance=nv, initial=initial)
    formset = DauRaFormSet(request.POST or None, instance=nv, prefix="dau_ra")
    if request.method == "POST" and form.is_valid() and formset.is_valid():
        chu_tri_cu = None if tao_moi else nv.__class__.objects.get(pk=nv.pk).chu_tri
        with transaction.atomic():
            nv = form.save()
            formset.save()
            if tao_moi:
                moc_raw = request.POST.get("moc_json", "").strip()
                if moc_raw:
                    try:
                        moc_list = json.loads(moc_raw)
                    except json.JSONDecodeError:
                        moc_list = []
                    if isinstance(moc_list, list):
                        for item in moc_list[:10]:
                            if not isinstance(item, dict):
                                continue
                            ten_m = str(item.get("ten") or "").strip()[:300]
                            if not ten_m:
                                continue
                            han_m = None
                            han_str = str(item.get("han") or "").strip()
                            if han_str:
                                try:
                                    han_m = date.fromisoformat(han_str)
                                except ValueError:
                                    han_m = None
                            MocTienDo.objects.create(nhiem_vu=nv, ten=ten_m, han=han_m)
                NhatKy.ghi(nv, request.user, "Tạo nhiệm vụ")
            else:
                doi = [form.fields[f].label for f in form.changed_data if f != "ly_do_thay_doi"]
                if formset.has_changed():
                    doi.append("Đầu ra yêu cầu")
                if "chu_tri" in form.changed_data:
                    NhatKy.ghi(
                        nv,
                        request.user,
                        "Chuyển giao chủ trì",
                        f"{chu_tri_cu or '(trống)'} → {nv.chu_tri or '(trống)'}. "
                        f"Lý do: {form.cleaned_data.get('ly_do_thay_doi', '').strip() or '(không ghi)'}",
                    )
                if doi:
                    NhatKy.ghi(nv, request.user, "Cập nhật", ", ".join(str(x) for x in doi))
        thieu = nv.thieu_6_ro()
        if thieu:
            messages.warning(request, f"Đã lưu {nv.ma}, còn thiếu {len(thieu)} mục trong 6 rõ.")
        else:
            messages.success(request, f"Đã lưu {nv.ma}.")
        return redirect(_url_mo("nv_list", nv.pk))
    return render(
        request,
        "core/nhiem_vu_form.html",
        {
            "form": form,
            "formset": formset,
            "nv": nv,
            "tao_moi": tao_moi,
            "llm_cfg": lay_cau_hinh_llm_hieu_luc(),
            "van_ban_chon": VanBan.objects.filter(an=False)[:200],
        },
    )


@login_required
def nhiem_vu_tao(request):
    nv = NhiemVu(nguoi_tao=request.user)
    initial = {}
    ids = [i for i in request.GET.getlist("dau_vao") if i.isdigit()]
    if ids:
        initial["dau_vao"] = ids
        vb = VanBan.objects.filter(pk=ids[0]).first()
        if vb:
            initial["tieu_de"] = vb.trich_yeu[:300]
    return _luu_nhiem_vu(request, nv, True, initial)


def _kiem_tra_tep_tai_len(uploaded):
    ext = os.path.splitext(uploaded.name)[1].lower()
    allowed_exts = set(settings.FILE_UPLOAD_EXTS) | TEXT_EXTS
    if ext not in allowed_exts:
        return "Định dạng tệp không được hỗ trợ: " + ", ".join(sorted(allowed_exts))
    if uploaded.size > settings.FILE_UPLOAD_MAX_MB * 1024 * 1024:
        return f"Tệp vượt quá giới hạn {settings.FILE_UPLOAD_MAX_MB} MB."
    return ""


def _van_ban_json(vb):
    return {
        "id": vb.pk,
        "label": str(vb),
        "ten_ngan": vb.ten_ngan,
        "preview_url": reverse("vb_xem", args=[vb.pk]) if vb.file else "",
        "download_url": (reverse("vb_tai", args=[vb.pk]) + "?dl=1") if vb.file else "",
        "preview_type": vb.loai_xem_truoc,
    }


@login_required
@require_POST
def nhiem_vu_trich_xuat_ai(request):
    """Phân tích văn bản chỉ đạo từ tệp tải lên, văn bản có sẵn hoặc nội dung dán trực tiếp."""
    uploaded = request.FILES.get("file")
    van_ban_id = request.POST.get("van_ban_id", "").strip()
    van_ban_tho = request.POST.get("van_ban_tho", "").strip()
    yeu_cau = request.POST.get("yeu_cau", "").strip()

    if not uploaded and not van_ban_id and not van_ban_tho:
        return JsonResponse(
            {"ok": False, "error": "Vui lòng chọn tệp văn bản chỉ đạo, chọn văn bản có sẵn hoặc dán nội dung."},
            status=400,
        )

    vb_obj = None
    if uploaded is not None:
        err_file = _kiem_tra_tep_tai_len(uploaded)
        if err_file:
            return JsonResponse({"ok": False, "error": err_file}, status=400)
        kq = trich_xuat_nhiem_vu_tu_tep(uploaded_file=uploaded, yeu_cau=yeu_cau, has_dau_vao=True)
        if kq.get("api_failed"):
            return JsonResponse(
                {"ok": False, "error": kq["warning"] or "Không gọi được API LLM đã cấu hình."},
                status=502,
            )

        vb_data = kq["van_ban"]
        ngay_bh = None
        if vb_data.get("ngay_ban_hanh"):
            try:
                ngay_bh = date.fromisoformat(vb_data["ngay_ban_hanh"])
            except ValueError:
                ngay_bh = None

        uploaded.seek(0)
        cap_nhat_id = request.POST.get("cap_nhat_vb_id", "").strip()
        if cap_nhat_id.isdigit():
            vb_obj = VanBan.objects.filter(pk=int(cap_nhat_id), an=False, nguoi_tao=request.user).first()
        if vb_obj is not None:
            vb_obj.so_ky_hieu = vb_data.get("so_ky_hieu", "")
            vb_obj.ngay_ban_hanh = ngay_bh
            vb_obj.loai = vb_data.get("loai", LoaiVanBan.CONG_VAN)
            vb_obj.chieu = vb_data.get("chieu", VanBan.Chieu.DEN)
            vb_obj.co_quan_ban_hanh = vb_data.get("co_quan_ban_hanh", "")
            vb_obj.trich_yeu = vb_data.get("trich_yeu") or os.path.basename(uploaded.name)
            vb_obj.file = uploaded
            vb_obj.ten_file_goc = os.path.basename(uploaded.name)
            vb_obj.save()
        else:
            vb_obj = VanBan.objects.create(
                so_ky_hieu=vb_data.get("so_ky_hieu", ""),
                ngay_ban_hanh=ngay_bh,
                loai=vb_data.get("loai", LoaiVanBan.CONG_VAN),
                chieu=vb_data.get("chieu", VanBan.Chieu.DEN),
                co_quan_ban_hanh=vb_data.get("co_quan_ban_hanh", ""),
                trich_yeu=vb_data.get("trich_yeu") or os.path.basename(uploaded.name),
                file=uploaded,
                ten_file_goc=os.path.basename(uploaded.name),
                nguoi_tao=request.user,
            )
    elif van_ban_id:
        vb_obj = _lay(VanBan.objects.filter(an=False), van_ban_id)
        preamble = "\n".join(
            p
            for p in (
                f"Số, ký hiệu: {vb_obj.so_ky_hieu}" if vb_obj.so_ky_hieu else "",
                f"Ngày ban hành: {vb_obj.ngay_ban_hanh.isoformat()}" if vb_obj.ngay_ban_hanh else "",
                f"Loại: {vb_obj.get_loai_display()}",
                f"Cơ quan ban hành: {vb_obj.co_quan_ban_hanh}" if vb_obj.co_quan_ban_hanh else "",
                f"Trích yếu: {vb_obj.trich_yeu}",
                f"Ghi chú: {vb_obj.ghi_chu}" if vb_obj.ghi_chu else "",
            )
            if p
        )
        ten_tep = vb_obj.ten_file_goc or (os.path.basename(vb_obj.file.name) if vb_obj.file else "van-ban.txt")
        if vb_obj.file:
            try:
                with vb_obj.file.open("rb") as fh:
                    kq = trich_xuat_nhiem_vu_tu_tep(
                        uploaded_file=fh,
                        yeu_cau=yeu_cau,
                        text_input=preamble,
                        filename=ten_tep,
                        has_dau_vao=True,
                    )
            except FileNotFoundError:
                kq = trich_xuat_nhiem_vu_tu_tep(
                    yeu_cau=yeu_cau, text_input=preamble, filename=ten_tep, has_dau_vao=True
                )
        else:
            kq = trich_xuat_nhiem_vu_tu_tep(
                yeu_cau=yeu_cau, text_input=preamble, filename=ten_tep, has_dau_vao=True
            )
        if kq.get("api_failed"):
            return JsonResponse(
                {"ok": False, "error": kq["warning"] or "Không gọi được API LLM đã cấu hình."},
                status=502,
            )
    else:
        kq = trich_xuat_nhiem_vu_tu_tep(
            uploaded_file=None,
            yeu_cau=yeu_cau,
            text_input=van_ban_tho,
            filename="noi-dung-chi-dao.txt",
            has_dau_vao=False,
        )
        if kq.get("api_failed"):
            return JsonResponse(
                {"ok": False, "error": kq["warning"] or "Không gọi được API LLM đã cấu hình."},
                status=502,
            )
        if not kq["nhiem_vu"].get("nguon_giao_viec"):
            kq["nhiem_vu"]["nguon_giao_viec"] = "Chỉ đạo nhập trực tiếp"

    return JsonResponse(
        {
            "ok": True,
            "engine": kq["engine"],
            "warning": kq["warning"],
            "phuong_thuc_gui": kq.get("phuong_thuc_gui", ""),
            "nhan_phuong_thuc": kq.get("nhan_phuong_thuc", ""),
            "suy_nghi": kq.get("suy_nghi", ""),
            "thoi_gian_giay": kq["thoi_gian_giay"],
            "van_ban": _van_ban_json(vb_obj) if vb_obj is not None else None,
            "nhiem_vu": kq["nhiem_vu"],
            "moc_tien_do": kq["moc_tien_do"],
            "phan_tich": kq["phan_tich"],
            "danh_gia_6_ro": kq["danh_gia_6_ro"],
            "goi_y_chua_khop": kq.get("goi_y_chua_khop", {}),
        }
    )


@login_required
def nhiem_vu_sua(request, pk):
    nv = get_object_or_404(_nhiem_vu(), pk=pk)
    if not nv.dang_mo:
        messages.error(request, "Nhiệm vụ đã đóng. Bấm “Mở lại” trước khi sửa.")
        return redirect(_url_mo("nv_list", nv.pk))
    return _luu_nhiem_vu(request, nv, False)


# ---------------------------------------------------------------- Hành động
class LoiNghiepVu(Exception):
    pass


def _yeu_cau(dieu_kien, thong_bao="Thao tác không phù hợp với trạng thái hiện tại."):
    if not dieu_kien:
        raise LoiNghiepVu(thong_bao)


def _bat_buoc(request, ten, nhan):
    v = request.POST.get(ten, "").strip()
    _yeu_cau(v, f"Vui lòng nhập {nhan}.")
    return v


def _lay(qs, pk):
    """get_object_or_404 nhưng trả 404 (thay vì lỗi 500) khi mã không phải số."""
    pk = str(pk or "").strip()
    if not pk.isdigit():
        raise Http404("Mã không hợp lệ.")
    return get_object_or_404(qs, pk=int(pk))


def _ngay(gia_tri, nhan):
    """Đọc ngày dạng YYYY-MM-DD; rỗng → None; sai định dạng → báo lỗi nghiệp vụ."""
    gia_tri = (gia_tri or "").strip()
    if not gia_tri:
        return None
    try:
        return date.fromisoformat(gia_tri)
    except ValueError:
        raise LoiNghiepVu(f"Ngày không hợp lệ ở {nhan}: {gia_tri}.")


def _doi_trang_thai(nv, user, moi, hanh_dong, noi_dung=""):
    nv.trang_thai = moi
    nv.hoan_thanh_luc = timezone.now() if moi == TT.HOAN_THANH else None
    nv.save(update_fields=["trang_thai", "hoan_thanh_luc", "ngay_cap_nhat"])
    NhatKy.ghi(nv, user, hanh_dong, noi_dung)


def _xu_ly(request, nv, hd):
    u = request.user
    tt = nv.trang_thai
    P = request.POST

    if hd == "bat_dau":
        _yeu_cau(tt == TT.NHAP)
        thieu = nv.thieu_6_ro()
        _yeu_cau(not thieu, "Chưa đủ 6 rõ: " + "; ".join(m for _, m in thieu) + ".")
        _doi_trang_thai(nv, u, TT.DANG_THUC_HIEN, "Bắt đầu thực hiện")
        return "Đã chuyển sang Đang thực hiện."

    if hd == "gui_duyet":
        _yeu_cau(tt == TT.DANG_THUC_HIEN)
        ds = list(nv.dau_ra.all())
        _yeu_cau(ds, "Chưa có đầu ra yêu cầu.")
        chua = [d.mo_ta for d in ds if not d.van_ban_id or d.trang_thai not in (DR.DA_NOP, DR.DAT)]
        _yeu_cau(not chua, "Còn đầu ra chưa nộp văn bản: " + "; ".join(chua))
        _doi_trang_thai(nv, u, TT.CHO_DUYET, "Gửi duyệt", P.get("noi_dung", "").strip())
        return "Đã chuyển sang Chờ duyệt."

    if hd == "danh_gia_dau_ra":
        _yeu_cau(tt in (TT.DANG_THUC_HIEN, TT.CHO_DUYET), "Chỉ đánh giá đầu ra khi nhiệm vụ đang Thực hiện hoặc Chờ duyệt.")
        dr = _lay(nv.dau_ra, P.get("dau_ra_id"))
        ket_qua = P.get("ket_qua")
        _yeu_cau(ket_qua in (DR.DAT, DR.TRA_LAI), "Kết quả không hợp lệ.")
        nhan_xet = P.get("nhan_xet", "").strip()
        _yeu_cau(ket_qua == DR.DAT or nhan_xet, "Phải ghi nhận xét khi trả lại.")
        dr.trang_thai, dr.nhan_xet = ket_qua, nhan_xet
        dr.save(update_fields=["trang_thai", "nhan_xet"])
        NhatKy.ghi(nv, u, f"Đánh giá đầu ra: {dr.get_trang_thai_display()}", f"{dr.mo_ta}. {nhan_xet}".strip())
        return "Đã ghi đánh giá."

    if hd == "hoan_thanh":
        _yeu_cau(tt in (TT.DANG_THUC_HIEN, TT.CHO_DUYET))
        chua = [d.mo_ta for d in nv.dau_ra.all() if d.trang_thai != DR.DAT]
        _yeu_cau(not chua, "Còn đầu ra chưa được đánh giá Đạt: " + "; ".join(chua))
        ghi_chu = f"Người duyệt: {nv.nguoi_duyet}. {P.get('noi_dung', '').strip()}".strip()
        if tt == TT.DANG_THUC_HIEN:
            ghi_chu = "[Nghiệm thu trực tiếp, không qua gửi duyệt] " + ghi_chu
        _doi_trang_thai(nv, u, TT.HOAN_THANH, "Nghiệm thu hoàn thành", ghi_chu)
        return "Nhiệm vụ đã hoàn thành."

    if hd == "tra_lai":
        _yeu_cau(tt == TT.CHO_DUYET)
        _doi_trang_thai(nv, u, TT.DANG_THUC_HIEN, "Trả lại", _bat_buoc(request, "noi_dung", "lý do trả lại"))
        return "Đã trả lại, nhiệm vụ về Đang thực hiện."

    if hd == "tam_dung":
        _yeu_cau(tt in (TT.NHAP, TT.DANG_THUC_HIEN))
        _doi_trang_thai(nv, u, TT.TAM_DUNG, "Tạm dừng", _bat_buoc(request, "noi_dung", "lý do tạm dừng"))
        return "Đã tạm dừng."

    if hd == "tiep_tuc":
        _yeu_cau(tt == TT.TAM_DUNG)
        moi = TT.NHAP if nv.thieu_6_ro() else TT.DANG_THUC_HIEN
        _doi_trang_thai(nv, u, moi, "Tiếp tục")
        return "Đã tiếp tục nhiệm vụ."

    if hd == "huy":
        _yeu_cau(nv.dang_mo)
        _doi_trang_thai(nv, u, TT.HUY, "Huỷ nhiệm vụ", _bat_buoc(request, "noi_dung", "lý do huỷ"))
        return "Đã huỷ nhiệm vụ."

    if hd == "mo_lai":
        _yeu_cau(not nv.dang_mo)
        _doi_trang_thai(nv, u, TT.DANG_THUC_HIEN, "Mở lại", _bat_buoc(request, "noi_dung", "lý do mở lại"))
        return "Đã mở lại nhiệm vụ."

    if hd == "an":
        nv.an = True
        nv.save(update_fields=["an", "ngay_cap_nhat"])
        NhatKy.ghi(nv, u, "Ẩn nhiệm vụ")
        return f"Đã ẩn {nv.ma} (khôi phục được trong trang Quản trị)."

    if hd == "ghi_chu":
        NhatKy.ghi(nv, u, "Ghi chú", _bat_buoc(request, "noi_dung", "nội dung ghi chú"))
        return "Đã thêm ghi chú."

    if hd == "them_moc":
        _yeu_cau(nv.dang_mo)
        ten = _bat_buoc(request, "ten", "tên mốc")
        han = _ngay(P.get("han"), "hạn mốc")
        MocTienDo.objects.create(nhiem_vu=nv, ten=ten, han=han)
        NhatKy.ghi(nv, u, "Thêm mốc tiến độ", ten + (f" (hạn {han})" if han else ""))
        return "Đã thêm mốc."

    if hd in ("xong_moc", "xoa_moc"):
        _yeu_cau(nv.dang_mo)
        moc = _lay(nv.moc, P.get("moc_id"))
        if hd == "xoa_moc":
            moc.delete()
            NhatKy.ghi(nv, u, "Xoá mốc tiến độ", moc.ten)
            return "Đã xoá mốc."
        moc.hoan_thanh_luc = None if moc.hoan_thanh_luc else timezone.now()
        moc.save(update_fields=["hoan_thanh_luc"])
        NhatKy.ghi(nv, u, "Hoàn thành mốc" if moc.hoan_thanh_luc else "Bỏ đánh dấu mốc", moc.ten)
        return "Đã cập nhật mốc."

    if hd == "them_dau_ra":
        _yeu_cau(tt in (TT.NHAP, TT.DANG_THUC_HIEN))
        mo_ta = _bat_buoc(request, "mo_ta", "sản phẩm yêu cầu")
        loai = P.get("loai_van_ban") if P.get("loai_van_ban") in LoaiVanBan.values else LoaiVanBan.BAO_CAO
        DauRaYeuCau.objects.create(nhiem_vu=nv, mo_ta=mo_ta, loai_van_ban=loai, tieu_chi=P.get("tieu_chi", ""))
        NhatKy.ghi(nv, u, "Thêm đầu ra yêu cầu", mo_ta)
        return "Đã thêm đầu ra."

    if hd == "xoa_dau_ra":
        _yeu_cau(tt in (TT.NHAP, TT.DANG_THUC_HIEN))
        dr = _lay(nv.dau_ra, P.get("dau_ra_id"))
        dr.delete()
        NhatKy.ghi(nv, u, "Xoá đầu ra yêu cầu", dr.mo_ta)
        return "Đã xoá đầu ra."

    if hd == "gan_dau_ra":
        _yeu_cau(tt in (TT.NHAP, TT.DANG_THUC_HIEN))
        dr = _lay(nv.dau_ra, P.get("dau_ra_id"))
        _yeu_cau(dr.trang_thai != DR.DAT, "Đầu ra đã được đánh giá Đạt.")
        vb_id = P.get("van_ban_id")
        if vb_id:
            vb = _lay(VanBan.objects.filter(an=False), vb_id)
        else:
            f = VanBanForm(P, request.FILES, prefix="vb")
            if not f.is_valid():
                loi = "; ".join(f"{f.fields[k].label}: {' '.join(v)}" for k, v in f.errors.items() if k in f.fields)
                raise LoiNghiepVu("Văn bản mới chưa hợp lệ – " + (loi or "kiểm tra lại thông tin."))
            vb = f.save(commit=False)
            vb.nguoi_tao = u
            vb.save()
        dr.van_ban, dr.trang_thai = vb, DR.DA_NOP
        dr.save(update_fields=["van_ban", "trang_thai"])
        NhatKy.ghi(nv, u, "Nộp văn bản đầu ra", f"{dr.mo_ta} ← {vb}")
        return "Đã gắn văn bản đầu ra."

    if hd == "go_dau_ra":
        _yeu_cau(tt in (TT.NHAP, TT.DANG_THUC_HIEN))
        dr = _lay(nv.dau_ra, P.get("dau_ra_id"))
        _yeu_cau(dr.trang_thai != DR.DAT, "Đầu ra đã được đánh giá Đạt.")
        cu = dr.van_ban
        dr.van_ban, dr.trang_thai = None, DR.CHUA_NOP
        dr.save(update_fields=["van_ban", "trang_thai"])
        NhatKy.ghi(nv, u, "Gỡ văn bản đầu ra", f"{dr.mo_ta} ✕ {cu}")
        return "Đã gỡ văn bản."

    raise LoiNghiepVu("Thao tác không hợp lệ.")


def _la_xhr_upload(request):
    return (
        request.headers.get("X-Requested-With") == "fetch"
        and request.headers.get("X-Upload-Xhr") == "1"
    )


@login_required
@require_POST
def nhiem_vu_hanh_dong(request, pk):
    nv = get_object_or_404(_nhiem_vu(), pk=pk)
    hd = request.POST.get("hanh_dong", "")
    thanh_cong = False
    try:
        with transaction.atomic():
            thong_bao = _xu_ly(request, nv, hd)
    except LoiNghiepVu as e:
        messages.error(request, str(e))
    else:
        thanh_cong = True
        messages.success(request, thong_bao)
    dest = reverse("nv_list") if (thanh_cong and hd == "an") else _next(request, _url_mo("nv_list", nv.pk))
    if _la_xhr_upload(request):
        return JsonResponse({"ok": thanh_cong, "redirect": dest})
    return redirect(dest)


# ====================================================================== Văn bản
@login_required
def van_ban_list(request):
    q = request.GET.get("q", "").strip()
    chieu = request.GET.get("chieu", "")
    qs = VanBan.objects.filter(an=False)
    if chieu in VanBan.Chieu.values:
        qs = qs.filter(chieu=chieu)
    if q:
        qs = qs.filter(
            Q(so_ky_hieu__icontains=q) | Q(trich_yeu__icontains=q) | Q(co_quan_ban_hanh__icontains=q)
        )
    trang = Paginator(qs, 50).get_page(request.GET.get("trang"))
    return render(
        request,
        "core/van_ban_list.html",
        {"trang": trang, "q": q, "chieu": chieu, "ds_chieu": VanBan.Chieu.choices},
    )


@login_required
def van_ban_chi_tiet(request, pk):
    vb = get_object_or_404(VanBan, pk=pk, an=False)
    return render(
        request,
        "core/_van_ban_chi_tiet.html",
        {
            "vb": vb,
            "dau_vao_cua": _nhiem_vu().filter(dau_vao=vb).select_related("chu_tri"),
            "dau_ra_cua": DauRaYeuCau.objects.filter(van_ban=vb, nhiem_vu__an=False).select_related("nhiem_vu"),
        },
    )


@login_required
def van_ban_tao(request):
    return _luu_van_ban(request, VanBan(nguoi_tao=request.user))


@login_required
@require_POST
def van_ban_trich_xuat_ai(request):
    """Trích xuất nhanh metadata văn bản từ tệp tải lên để điền sẵn form Văn bản mới."""
    uploaded = request.FILES.get("file")
    if not uploaded:
        return JsonResponse({"ok": False, "error": "Vui lòng chọn tệp đính kèm trước."}, status=400)
    err_file = _kiem_tra_tep_tai_len(uploaded)
    if err_file:
        return JsonResponse({"ok": False, "error": err_file}, status=400)
    kq = trich_xuat_thong_tin_van_ban(uploaded)
    if kq.get("api_failed"):
        return JsonResponse(
            {"ok": False, "error": kq["warning"] or "Không gọi được API LLM đã cấu hình."},
            status=502,
        )
    return JsonResponse(
        {
            "ok": True,
            "engine": kq["engine"],
            "warning": kq["warning"],
            "phuong_thuc_gui": kq.get("phuong_thuc_gui", ""),
            "nhan_phuong_thuc": kq.get("nhan_phuong_thuc", ""),
            "thoi_gian_giay": kq.get("thoi_gian_giay", 0),
            "van_ban": kq["van_ban"],
        }
    )


@login_required
def van_ban_sua(request, pk):
    return _luu_van_ban(request, get_object_or_404(VanBan, pk=pk, an=False))


def _luu_van_ban(request, vb):
    form = VanBanForm(request.POST or None, request.FILES or None, instance=vb)
    if request.method == "POST" and form.is_valid():
        vb = form.save()
        messages.success(request, f"Đã lưu văn bản {vb.ten_ngan}.")
        if request.POST.get("tao_nhiem_vu"):
            dest = f"{reverse('nv_tao')}?{urlencode({'dau_vao': vb.pk})}"
        else:
            dest = _url_mo("vb_list", vb.pk)
        if _la_xhr_upload(request):
            return JsonResponse({"ok": True, "redirect": dest})
        return redirect(dest)
    status_code = 422 if (request.method == "POST" and _la_xhr_upload(request)) else 200
    return render(request, "core/van_ban_form.html", {"form": form, "vb": vb}, status=status_code)


@login_required
def van_ban_tai(request, pk):
    vb = get_object_or_404(VanBan, pk=pk, an=False)
    if not vb.file:
        raise Http404("Văn bản không có tệp đính kèm.")
    try:
        fh = vb.file.open("rb")
    except FileNotFoundError:
        raise Http404("Không tìm thấy tệp trên máy chủ (kiểm tra thư mục lưu trữ FILES_PATH).")
    ten = vb.ten_file_goc or os.path.basename(vb.file.name)
    ep_tai = request.GET.get("dl") == "1"
    return FileResponse(fh, filename=ten, as_attachment=ep_tai or not ten.lower().endswith(".pdf"))


def _local_tag(el):
    return el.tag.rsplit("}", 1)[-1]


def _docx_paragraph_text(p_el):
    parts = []
    for node in p_el.iter():
        tag = _local_tag(node)
        if tag == "t" and node.text:
            parts.append(node.text)
        elif tag == "tab":
            parts.append("\t")
        elif tag == "br":
            parts.append("\n")
    return "".join(parts).strip()


def _doc_docx(fh):
    """Trích xuất các đoạn văn và bảng từ tệp .docx để xem trước an toàn."""
    try:
        fh.seek(0, os.SEEK_END)
        if fh.tell() > 10 * 1024 * 1024:
            return None
        fh.seek(0)
        with zipfile.ZipFile(fh) as zf:
            xml_bytes = zf.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
    except (zipfile.BadZipFile, KeyError, ET.ParseError, OSError, ValueError):
        return None

    body = next((el for el in root if _local_tag(el) == "body"), None)
    if body is None:
        return None

    blocks = []
    for child in body:
        tag = _local_tag(child)
        if tag == "p":
            text = _docx_paragraph_text(child)
            if text:
                blocks.append({"type": "p", "text": text})
        elif tag == "tbl":
            rows = []
            for tr in child:
                if _local_tag(tr) != "tr":
                    continue
                row = []
                for tc in tr:
                    if _local_tag(tc) != "tc":
                        continue
                    cell_lines = [
                        _docx_paragraph_text(p)
                        for p in tc
                        if _local_tag(p) == "p"
                    ]
                    row.append("\n".join(line for line in cell_lines if line))
                if row:
                    rows.append(row)
            if rows:
                blocks.append({"type": "table", "rows": rows})
    return blocks


@login_required
@xframe_options_sameorigin
def van_ban_xem(request, pk):
    vb = get_object_or_404(VanBan, pk=pk, an=False)
    if not vb.file:
        raise Http404("Văn bản không có tệp đính kèm.")
    ten = vb.ten_file_goc or os.path.basename(vb.file.name)
    loai = vb.loai_xem_truoc

    if loai in ("pdf", "image"):
        try:
            fh = vb.file.open("rb")
        except FileNotFoundError:
            raise Http404("Không tìm thấy tệp trên máy chủ (kiểm tra thư mục lưu trữ FILES_PATH).")
        ctype = mimetypes.guess_type(ten)[0] or "application/octet-stream"
        return FileResponse(fh, filename=ten, as_attachment=False, content_type=ctype)

    if loai == "docx":
        try:
            with vb.file.open("rb") as fh:
                blocks = _doc_docx(fh)
        except FileNotFoundError:
            raise Http404("Không tìm thấy tệp trên máy chủ (kiểm tra thư mục lưu trữ FILES_PATH).")
        if blocks is not None:
            return render(request, "core/_docx_preview.html", {"vb": vb, "ten": ten, "blocks": blocks})

    return render(request, "core/_file_preview_fallback.html", {"vb": vb, "ten": ten})


# ====================================================================== Danh bạ cán bộ
@login_required
def can_bo_list(request):
    q = request.GET.get("q", "").strip()
    qs = CanBo.objects.annotate(
        so_chu_tri=Count(
            "nhiem_vu_chu_tri",
            filter=Q(nhiem_vu_chu_tri__an=False) & ~Q(nhiem_vu_chu_tri__trang_thai__in=NhiemVu.TRANG_THAI_DONG),
        )
    )
    if q:
        qs = qs.filter(Q(ho_ten__icontains=q) | Q(don_vi__icontains=q) | Q(chuc_vu__icontains=q))
    return render(request, "core/can_bo_list.html", {"ds": qs.order_by("-con_cong_tac", "don_vi", "ho_ten"), "q": q})


@login_required
def can_bo_sua(request, pk=None):
    cb = get_object_or_404(CanBo, pk=pk) if pk else CanBo()
    form = CanBoForm(request.POST or None, instance=cb)
    if request.method == "POST" and form.is_valid():
        cb = form.save()
        messages.success(request, f"Đã lưu {cb.ho_ten}.")
        return redirect(_next(request, reverse("cb_list")))
    return render(request, "core/can_bo_form.html", {"form": form, "cb": cb, "next": request.GET.get("next", "")})


# ====================================================================== Quản trị tích hợp trong màn hình
def staff_required(view_func):
    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_staff:
            return render(request, "core/403.html", status=403)
        return view_func(request, *args, **kwargs)

    return _wrapped


def _qt_ctx(tab, **extra):
    ctx = {
        "qt_tab": tab,
        "llm_cfg": lay_cau_hinh_llm_hieu_luc(),
        "so_an_nv": NhiemVu.objects.filter(an=True).count(),
        "so_an_vb": VanBan.objects.filter(an=True).count(),
    }
    ctx.update(extra)
    return ctx


def _dinh_dang_dung_luong(num_bytes):
    val = float(num_bytes or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if val < 1024 or unit == "GB":
            return f"{int(val)} {unit}" if unit == "B" else f"{val:.1f} {unit}"
        val /= 1024
    return f"{val:.1f} GB"


def _thong_tin_luu_tru():
    db_path = Path(settings.DATABASES["default"]["NAME"])
    db_size = db_path.stat().st_size if db_path.exists() else 0

    files_dir = Path(settings.FILES_DIR)
    so_tep = 0
    tong_tep = 0
    if files_dir.exists():
        for p in files_dir.rglob("*"):
            if p.is_file():
                so_tep += 1
                tong_tep += p.stat().st_size

    backup_db_dir = Path(settings.BACKUP_DIR) / "db"
    ban_sao_luu = sorted(backup_db_dir.glob("db-*.sqlite3")) if backup_db_dir.exists() else []
    moi_nhat = ban_sao_luu[-1] if ban_sao_luu else None
    return {
        "db_path": str(db_path),
        "db_size": _dinh_dang_dung_luong(db_size),
        "files_dir": str(files_dir),
        "so_tep": so_tep,
        "files_size": _dinh_dang_dung_luong(tong_tep),
        "backup_dir": str(settings.BACKUP_DIR),
        "so_ban_sao_luu": len(ban_sao_luu),
        "sao_luu_moi_nhat": moi_nhat.name if moi_nhat else "Chưa có bản sao lưu",
    }


@staff_required
def quan_tri_tong_quan(request):
    hom_nay = timezone.localdate()
    mo = ~Q(trang_thai__in=NhiemVu.TRANG_THAI_DONG)
    thong_ke = {
        "nv_tong": NhiemVu.objects.filter(an=False).count(),
        "nv_mo": NhiemVu.objects.filter(an=False).filter(mo).count(),
        "nv_qua_han": NhiemVu.objects.filter(an=False).filter(mo, han_hoan_thanh__lt=hom_nay).count(),
        "vb_tong": VanBan.objects.filter(an=False).count(),
        "cb_cong_tac": CanBo.objects.filter(con_cong_tac=True).count(),
        "user_hoat_dong": User.objects.filter(is_active=True).count(),
        "user_tong": User.objects.count(),
    }
    nhat_ky_gan_day = NhatKy.objects.select_related("nhiem_vu", "nguoi")[:12]
    return render(
        request,
        "core/quan_tri_tong_quan.html",
        _qt_ctx(
            "tong_quan",
            thong_ke=thong_ke,
            luu_tru=_thong_tin_luu_tru(),
            nhat_ky_gan_day=nhat_ky_gan_day,
            cfg_obj=CauHinhLLM.lay(),
        ),
    )


def _llm_override_tu_post(post):
    return {
        "nha_cung_cap": post.get("nha_cung_cap", "").strip(),
        "che_do": post.get("che_do", "").strip() or "auto",
        "api_url": post.get("api_url", "").strip(),
        "api_key": post.get("api_key_moi", "").strip(),
        "xoa_api_key": post.get("xoa_api_key") in ("on", "true", "1"),
        "model": post.get("model", "").strip(),
        "timeout": post.get("timeout", "").strip() or "60",
        "nhiet_do": post.get("nhiet_do", "").strip() or "0.1",
        "chi_dan_them": post.get("chi_dan_them", "").strip(),
    }


@staff_required
def quan_tri_llm(request):
    cfg_obj = CauHinhLLM.lay()
    form = CauHinhLLMForm(request.POST or None, instance=cfg_obj)
    if request.method == "POST" and form.is_valid():
        form.save(nguoi_cap_nhat=request.user)
        messages.success(request, "Đã lưu cấu hình AI / LLM.")
        return redirect("qt_llm")

    return render(
        request,
        "core/quan_tri_llm.html",
        _qt_ctx(
            "llm",
            form=form,
            cfg_obj=cfg_obj,
            provider_list=list(THONG_TIN_NHA_CUNG_CAP.items()),
            provider_info=THONG_TIN_NHA_CUNG_CAP,
            hermes_env_cmd=getattr(settings, "HERMES_CLI_CMD", ""),
            hermes_env_mode=getattr(settings, "HERMES_MODE", "auto"),
        ),
    )


@staff_required
@require_POST
def quan_tri_llm_kiem_tra(request):
    ghi_de = _llm_override_tu_post(request.POST)
    kq = kiem_tra_ket_noi_llm(ghi_de=ghi_de)
    return JsonResponse(kq)


@staff_required
@require_POST
def quan_tri_llm_thu_nghiem(request):
    """Thử nghiệm Harness phân tích 6 rõ (chỉ đọc, không ghi Văn bản/Nhiệm vụ vào CSDL)."""
    uploaded = request.FILES.get("file")
    van_ban_tho = request.POST.get("van_ban_tho", "").strip()
    yeu_cau = request.POST.get("yeu_cau", "").strip()

    if not uploaded and not van_ban_tho:
        return JsonResponse({"ok": False, "error": "Vui lòng chọn tệp hoặc nhập nội dung văn bản thử nghiệm."}, status=400)
    if uploaded is not None:
        err_file = _kiem_tra_tep_tai_len(uploaded)
        if err_file:
            return JsonResponse({"ok": False, "error": err_file}, status=400)

    ghi_de = _llm_override_tu_post(request.POST) if request.POST.get("nha_cung_cap") else None
    kq = trich_xuat_nhiem_vu_tu_tep(
        uploaded_file=uploaded,
        yeu_cau=yeu_cau,
        text_input=van_ban_tho,
        filename=uploaded.name if uploaded else "thu-nghiem.txt",
        ghi_de_llm=ghi_de,
        has_dau_vao=True,
    )
    if kq.get("api_failed"):
        return JsonResponse(
            {"ok": False, "error": kq["warning"] or "Không gọi được API LLM."},
            status=502,
        )
    return JsonResponse({"ok": True, "result": kq})


@staff_required
def quan_tri_nguoi_dung(request):
    q = request.GET.get("q", "").strip()
    form = TaiKhoanTaoForm(request.POST or None)
    mo_form_tao = False
    if request.method == "POST":
        if form.is_valid():
            u = form.save()
            messages.success(request, f"Đã tạo tài khoản {u.username}.")
            return redirect(_url_mo("qt_nguoi_dung", u.pk))
        mo_form_tao = True

    qs = User.objects.all()
    if q:
        qs = qs.filter(
            Q(username__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q) | Q(email__icontains=q)
        )
    ds = list(qs.order_by("-is_active", "-is_staff", "username"))
    for u in ds:
        u.dang_bi_khoa = dang_bi_khoa_tai_khoan(u.username)

    return render(
        request,
        "core/quan_tri_nguoi_dung.html",
        _qt_ctx("nguoi_dung", ds=ds, q=q, form=form, mo_form_tao=mo_form_tao),
    )


@staff_required
def quan_tri_nguoi_dung_tao(request):
    form = TaiKhoanTaoForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        u = form.save()
        messages.success(request, f"Đã tạo tài khoản {u.username}.")
        return redirect(_url_mo("qt_nguoi_dung", u.pk))
    return render(
        request,
        "core/quan_tri_nguoi_dung_form.html",
        _qt_ctx("nguoi_dung", form=form, target=None, mk_form=None),
    )


@staff_required
def quan_tri_nguoi_dung_sua(request, pk):
    target = get_object_or_404(User, pk=pk)
    form = TaiKhoanSuaForm(request.POST if request.POST.get("hanh_dong") == "cap_nhat" else None, instance=target)
    mk_form = DatLaiMatKhauForm(
        request.POST if request.POST.get("hanh_dong") == "doi_mat_khau" else None,
        user=target,
        prefix="mk",
    )

    if request.method == "POST":
        hd = request.POST.get("hanh_dong") or "cap_nhat"
        if hd == "doi_mat_khau":
            if mk_form.is_valid():
                target.set_password(mk_form.cleaned_data["password1"])
                target.save(update_fields=["password"])
                messages.success(request, f"Đã đặt lại mật khẩu cho {target.username}.")
                return redirect(_url_mo("qt_nguoi_dung", target.pk))
        else:
            if form.is_valid():
                updated = form.save(commit=False)
                if target.pk == request.user.pk and (not updated.is_staff or not updated.is_active):
                    messages.error(request, "Không thể tự khoá hoặc tự bỏ quyền Quản trị của chính mình.")
                else:
                    updated.save()
                    messages.success(request, f"Đã cập nhật tài khoản {target.username}.")
                    return redirect(_url_mo("qt_nguoi_dung", target.pk))

    target.dang_bi_khoa = dang_bi_khoa_tai_khoan(target.username)
    ctx = _qt_ctx("nguoi_dung", target=target, form=form, mk_form=mk_form)
    if request.headers.get("X-Requested-With") == "fetch":
        return render(request, "core/_quan_tri_nguoi_dung_chi_tiet.html", ctx)
    return render(request, "core/quan_tri_nguoi_dung_form.html", ctx)


@staff_required
@require_POST
def quan_tri_nguoi_dung_hanh_dong(request, pk):
    target = get_object_or_404(User, pk=pk)
    hd = request.POST.get("hanh_dong", "")
    if hd == "go_khoa":
        xoa_khoa_dang_nhap(target.username)
        messages.success(request, f"Đã gỡ tạm khoá đăng nhập sai cho {target.username}.")
    elif hd == "bat_tat_hoat_dong":
        if target.pk == request.user.pk:
            messages.error(request, "Không thể tự khoá tài khoản của chính mình.")
        else:
            target.is_active = not target.is_active
            target.save(update_fields=["is_active"])
            messages.success(
                request,
                f"Đã {'mở lại' if target.is_active else 'tạm ngưng'} tài khoản {target.username}.",
            )
    elif hd == "bat_tat_quan_tri":
        if target.pk == request.user.pk:
            messages.error(request, "Không thể tự bỏ quyền Quản trị của chính mình.")
        else:
            target.is_staff = not target.is_staff
            target.save(update_fields=["is_staff"])
            messages.success(
                request,
                f"Đã {'cấp' if target.is_staff else 'gỡ'} quyền Quản trị cho {target.username}.",
            )
    else:
        messages.error(request, "Thao tác không hợp lệ.")
    return redirect(_next(request, _url_mo("qt_nguoi_dung", target.pk)))


@staff_required
def quan_tri_khoi_phuc(request):
    nv_an = NhiemVu.objects.filter(an=True).select_related("chu_tri").order_by("-ngay_cap_nhat")
    vb_an = VanBan.objects.filter(an=True).order_by("-ngay_tao")
    return render(
        request,
        "core/quan_tri_khoi_phuc.html",
        _qt_ctx("khoi_phuc", nv_an=nv_an, vb_an=vb_an),
    )


@staff_required
@require_POST
def quan_tri_khoi_phuc_hanh_dong(request):
    loai = request.POST.get("loai", "")
    pk = request.POST.get("pk", "")
    if loai == "nhiem_vu":
        nv = _lay(NhiemVu.objects.filter(an=True), pk)
        nv.an = False
        nv.save(update_fields=["an", "ngay_cap_nhat"])
        NhatKy.ghi(nv, request.user, "Khôi phục nhiệm vụ")
        messages.success(request, f"Đã khôi phục nhiệm vụ {nv.ma}.")
    elif loai == "van_ban":
        vb = _lay(VanBan.objects.filter(an=True), pk)
        vb.an = False
        vb.save(update_fields=["an"])
        messages.success(request, f"Đã khôi phục văn bản {vb.ten_ngan}.")
    else:
        messages.error(request, "Dữ liệu khôi phục không hợp lệ.")
    return redirect("qt_khoi_phuc")


@staff_required
def quan_tri_nhat_ky(request):
    q = request.GET.get("q", "").strip()
    nguoi_id = request.GET.get("nguoi", "").strip()
    qs = NhatKy.objects.select_related("nhiem_vu", "nguoi")
    if nguoi_id.isdigit():
        qs = qs.filter(nguoi_id=int(nguoi_id))
    if q:
        qs = qs.filter(
            Q(hanh_dong__icontains=q)
            | Q(noi_dung__icontains=q)
            | Q(nhiem_vu__ma__icontains=q)
            | Q(nhiem_vu__tieu_de__icontains=q)
        )
    trang = Paginator(qs, 50).get_page(request.GET.get("trang"))
    ds_nguoi = User.objects.order_by("username")
    return render(
        request,
        "core/quan_tri_nhat_ky.html",
        _qt_ctx("nhat_ky", trang=trang, q=q, nguoi_id=nguoi_id, ds_nguoi=ds_nguoi),
    )


@staff_required
@require_POST
def quan_tri_sao_luu(request):
    buf = io.StringIO()
    try:
        call_command("sao_luu", dich=str(settings.BACKUP_DIR), stdout=buf)
    except Exception as exc:
        messages.error(request, f"Sao lưu thất bại: {exc}")
    else:
        msg = buf.getvalue().strip() or "Đã sao lưu CSDL và tệp văn bản."
        messages.success(request, msg)
    return redirect("qt_tong_quan")


# ====================================================================== Kiểm tra sống (systemd / giám sát)
def healthz(request):
    with connection.cursor() as c:
        c.execute("SELECT 1")
    return HttpResponse("ok", content_type="text/plain")
