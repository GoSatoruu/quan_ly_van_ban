"""Tạo dữ liệu mẫu để dùng thử. KHÔNG chạy trên máy chủ thật."""

import os
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from core.models import CanBo, DauRaYeuCau, MocTienDo, NhatKy, NhiemVu, VanBan

User = get_user_model()
MAT_KHAU_MAC_DINH = "demo-12345"  # chỉ dùng thử trên máy cá nhân

TAI_KHOAN = [  # lãnh đạo đơn vị đăng nhập
    ("quantri", "Quản", "Trị", True),
    ("lanhdao", "Trần Văn", "Lãnh", False),
]
CAN_BO = [  # danh bạ, không cần tài khoản
    ("lanh", "Trần Văn Lãnh", "Chánh Văn phòng", "Văn phòng"),
    ("an", "Nguyễn Thị An", "Chuyên viên", "Phòng Tổng hợp"),
    ("binh", "Lê Văn Bình", "Phó Trưởng phòng", "Phòng Tổng hợp"),
    ("cuong", "Phạm Quốc Cường", "Trưởng phòng", "Phòng Kế hoạch"),
]


class Command(BaseCommand):
    help = "Tạo tài khoản, danh bạ và dữ liệu mẫu (mật khẩu lấy từ --mat-khau hoặc biến DEMO_PASSWORD)."

    def add_arguments(self, parser):
        parser.add_argument("--mat-khau", default=os.environ.get("DEMO_PASSWORD", MAT_KHAU_MAC_DINH))

    @transaction.atomic
    def handle(self, *args, **opts):
        if NhiemVu.objects.exists():
            self.stdout.write("Đã có dữ liệu, bỏ qua.")
            return
        tk = {}
        for username, ho, ten, sup in TAI_KHOAN:
            user, created = User.objects.get_or_create(
                username=username, defaults={"first_name": ho, "last_name": ten, "is_staff": sup, "is_superuser": sup}
            )
            if created:
                user.set_password(opts["mat_khau"])
                user.save()
            tk[username] = user
        cb = {k: CanBo.objects.create(ho_ten=t, chuc_vu=cv, don_vi=dv) for k, t, cv, dv in CAN_BO}
        ld = tk["lanhdao"]

        hom_nay = timezone.localdate()

        def vb(so, ngay, loai, chieu, cq, ty):
            return VanBan.objects.create(
                so_ky_hieu=so, ngay_ban_hanh=hom_nay - timedelta(ngay), loai=loai, chieu=chieu,
                co_quan_ban_hanh=cq, trich_yeu=ty, nguoi_tao=ld,
            )

        vb1 = vb("1234/UBND-VP", 20, "CV", "den", "UBND Thành phố", "Về việc triển khai kế hoạch chuyển đổi số năm 2027")
        vb2 = vb("56/KH-UBND", 40, "KH", "den", "UBND Thành phố", "Kế hoạch cải cách hành chính giai đoạn 2026–2030")
        vb3 = vb("789/STTTT", 5, "CV", "den", "Sở Thông tin và Truyền thông",
                 "Đề nghị báo cáo tình hình ứng dụng CNTT quý IV")
        vb_bc = vb("12/BC-PTH", 2, "BC", "di", "Phòng Tổng hợp", "Báo cáo tình hình ứng dụng CNTT quý IV")

        def nv(tieu_de, dau_vao, chu_tri, han, trang_thai, dau_ra, phoi_hop=(), uu_tien=2):
            x = NhiemVu.objects.create(
                tieu_de=tieu_de, noi_dung=f"Tổ chức thực hiện: {tieu_de.lower()}.",
                chu_tri=chu_tri, don_vi=chu_tri.don_vi, nguoi_giao=cb["lanh"], nguoi_duyet=cb["lanh"],
                han_hoan_thanh=hom_nay + timedelta(han), trang_thai=trang_thai, uu_tien=uu_tien, nguoi_tao=ld,
                quyen_quyet_dinh="Được chủ động làm việc với các phòng chuyên môn; nội dung chi ngân sách trình lãnh đạo.",
            )
            x.dau_vao.set(dau_vao)
            x.phoi_hop.set(phoi_hop)
            for loai, mo_ta, tieu_chi in dau_ra:
                DauRaYeuCau.objects.create(nhiem_vu=x, loai_van_ban=loai, mo_ta=mo_ta, tieu_chi=tieu_chi)
            NhatKy.ghi(x, ld, "Tạo nhiệm vụ")
            return x

        a = nv(
            "Xây dựng kế hoạch chuyển đổi số năm 2027", [vb1], cb["an"], 10, NhiemVu.TrangThai.DANG_THUC_HIEN,
            [("KH", "Dự thảo kế hoạch chuyển đổi số 2027", "Có mục tiêu, chỉ tiêu định lượng, phân công cụ thể"),
             ("TTr", "Tờ trình ban hành kế hoạch", "Đúng thể thức Nghị định 30/2020")],
            phoi_hop=[cb["binh"]], uu_tien=3,
        )
        MocTienDo.objects.create(nhiem_vu=a, ten="Thu thập số liệu hiện trạng", han=hom_nay - timedelta(3),
                                 hoan_thanh_luc=timezone.now())
        MocTienDo.objects.create(nhiem_vu=a, ten="Hoàn thiện dự thảo xin ý kiến", han=hom_nay + timedelta(5))

        nv("Rà soát thủ tục hành chính theo kế hoạch CCHC", [vb2], cb["cuong"], -4,
           NhiemVu.TrangThai.DANG_THUC_HIEN,
           [("BC", "Báo cáo kết quả rà soát TTHC", "Liệt kê TTHC đề xuất cắt giảm, đơn giản hoá")])

        c = nv("Báo cáo tình hình ứng dụng CNTT quý IV", [vb3], cb["an"], 2, NhiemVu.TrangThai.CHO_DUYET,
               [("BC", "Báo cáo gửi Sở TT&TT", "Đủ số liệu theo biểu mẫu kèm theo")], uu_tien=4)
        d = c.dau_ra.first()
        d.van_ban, d.trang_thai = vb_bc, DauRaYeuCau.TrangThai.DA_NOP
        d.save()
        NhatKy.ghi(c, ld, "Nộp văn bản đầu ra", str(vb_bc))
        NhatKy.ghi(c, ld, "Gửi duyệt")

        NhiemVu.objects.create(
            tieu_de="Chuẩn bị nội dung họp giao ban tháng 12", nguon_giao_viec="Kết luận giao ban ngày 01/12",
            nguoi_tao=ld, nguoi_giao=cb["lanh"],
        )
        self.stdout.write(self.style.SUCCESS(
            "Đã tạo dữ liệu mẫu. Tài khoản: quantri, lanhdao (mật khẩu theo --mat-khau / DEMO_PASSWORD)."
        ))
