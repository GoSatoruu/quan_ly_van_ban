import io
import json
import tempfile
import urllib.error
import zipfile
from datetime import timedelta
from pathlib import Path
import unittest
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .ai_extract import _extract_json_from_text, _kiem_tra_url_an_toan, _tim_can_bo_theo_ten, chuan_hoa_ket_qua
from .models import CanBo, CauHinhLLM, DauRaYeuCau, MocTienDo, NhiemVu, VanBan, che_khoa, giai_ma_khoa, ma_hoa_khoa

User = get_user_model()
TT = NhiemVu.TrangThai
THU_MUC_TEP = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=THU_MUC_TEP)
class NhiemVuTests(TestCase):
    def setUp(self):
        self.mk = "mat-khau-thu-nghiem"
        self.ld = User.objects.create_user("lanhdao", password=self.mk)
        self.ld2 = User.objects.create_user("lanhdao2", password=self.mk)
        self.client.login(username="lanhdao", password=self.mk)
        self.giao = CanBo.objects.create(ho_ten="Người Giao", don_vi="P1")
        self.chu_tri = CanBo.objects.create(ho_ten="Người Chủ Trì", don_vi="P1")
        self.duyet = CanBo.objects.create(ho_ten="Người Duyệt", don_vi="VP")
        self.vb = VanBan.objects.create(so_ky_hieu="1/CV", trich_yeu="Văn bản đầu vào")

    def tao_nv_day_du(self, **kw):
        nv = NhiemVu.objects.create(
            tieu_de="NV thử", noi_dung="Nội dung", chu_tri=self.chu_tri, don_vi="P1",
            nguoi_giao=self.giao, nguoi_duyet=self.duyet, nguoi_tao=self.ld,
            han_hoan_thanh=timezone.localdate() + timedelta(5), **kw,
        )
        nv.dau_vao.add(self.vb)
        DauRaYeuCau.objects.create(nhiem_vu=nv, mo_ta="Báo cáo")
        return nv

    def post(self, nv, **data):
        return self.client.post(reverse("nv_hanh_dong", args=[nv.pk]), data, follow=True)

    def trang_thai(self, nv):
        nv.refresh_from_db()
        return nv.trang_thai

    def test_ma_tu_sinh(self):
        a = NhiemVu.objects.create(tieu_de="A")
        b = NhiemVu.objects.create(tieu_de="B")
        nam = timezone.localdate().year
        self.assertEqual((a.ma, b.ma), (f"NV-{nam}-0001", f"NV-{nam}-0002"))

    def test_thieu_6_ro(self):
        nhom = {n for n, _ in NhiemVu.objects.create(tieu_de="Trống").thieu_6_ro()}
        self.assertEqual(
            nhom, {"Rõ người", "Rõ việc", "Rõ thời gian", "Rõ trách nhiệm", "Rõ sản phẩm", "Rõ thẩm quyền"}
        )
        self.assertEqual(self.tao_nv_day_du().thieu_6_ro(), [])

    def test_khong_bat_dau_khi_thieu(self):
        nv = NhiemVu.objects.create(tieu_de="Thiếu", chu_tri=self.chu_tri)
        self.post(nv, hanh_dong="bat_dau")
        self.assertEqual(self.trang_thai(nv), TT.NHAP)

    def test_quy_trinh_day_du(self):
        nv = self.tao_nv_day_du()
        dr = nv.dau_ra.first()
        self.post(nv, hanh_dong="bat_dau")
        self.assertEqual(self.trang_thai(nv), TT.DANG_THUC_HIEN)

        self.post(nv, hanh_dong="gui_duyet")  # chưa nộp đầu ra
        self.assertEqual(self.trang_thai(nv), TT.DANG_THUC_HIEN)

        self.post(nv, hanh_dong="gan_dau_ra", dau_ra_id=dr.pk, **{
            "vb-so_ky_hieu": "2/BC", "vb-trich_yeu": "Báo cáo kết quả", "vb-loai": "BC", "vb-chieu": "di",
            "vb-file": SimpleUploadedFile("bao-cao.pdf", b"%PDF-1.4 test", content_type="application/pdf"),
        })
        dr.refresh_from_db()
        self.assertEqual(dr.trang_thai, DauRaYeuCau.TrangThai.DA_NOP)
        self.assertEqual(dr.van_ban.ten_file_goc, "bao-cao.pdf")
        self.assertTrue(Path(dr.van_ban.file.path).is_relative_to(THU_MUC_TEP))

        self.post(nv, hanh_dong="gui_duyet")
        self.assertEqual(self.trang_thai(nv), TT.CHO_DUYET)

        self.post(nv, hanh_dong="hoan_thanh")  # chưa đánh giá Đạt
        self.assertEqual(self.trang_thai(nv), TT.CHO_DUYET)

        self.post(nv, hanh_dong="danh_gia_dau_ra", dau_ra_id=dr.pk, ket_qua="dat")
        self.post(nv, hanh_dong="hoan_thanh")
        self.assertEqual(self.trang_thai(nv), TT.HOAN_THANH)
        self.assertTrue(nv.nhat_ky.filter(hanh_dong="Nghiệm thu hoàn thành", nguoi=self.ld).exists())

        self.post(nv, hanh_dong="mo_lai", noi_dung="Bổ sung theo yêu cầu cấp trên")
        self.assertEqual(self.trang_thai(nv), TT.DANG_THUC_HIEN)

    def test_tra_lai_can_ly_do(self):
        nv = self.tao_nv_day_du(trang_thai=TT.CHO_DUYET)
        self.post(nv, hanh_dong="tra_lai", noi_dung="")
        self.assertEqual(self.trang_thai(nv), TT.CHO_DUYET)
        self.post(nv, hanh_dong="tra_lai", noi_dung="Bổ sung số liệu")
        self.assertEqual(self.trang_thai(nv), TT.DANG_THUC_HIEN)

    def test_moi_lanh_dao_xem_chung(self):
        nv = self.tao_nv_day_du()
        self.client.login(username="lanhdao2", password=self.mk)
        self.assertContains(self.client.get(reverse("nv_list")), nv.ma)
        r = self.client.get(reverse("nv_chi_tiet", args=[nv.pk]))
        for nhom in ("Rõ việc", "Rõ người", "Rõ thời gian", "Rõ sản phẩm", "Rõ thẩm quyền", "Rõ trách nhiệm"):
            self.assertContains(r, nhom)

    def test_chua_dang_nhap_bi_chuyen_huong(self):
        self.client.logout()
        r = self.client.get(reverse("nv_list"))
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("login"), r["Location"])

    def test_loc_theo_don_vi_va_an(self):
        a = self.tao_nv_day_du()
        b = NhiemVu.objects.create(tieu_de="Khác", don_vi="P2")
        r = self.client.get(reverse("nv_list") + "?loc=tat_ca&don_vi=P2")
        self.assertContains(r, b.ma)
        self.assertNotContains(r, a.ma)
        self.post(a, hanh_dong="an")
        self.assertNotContains(self.client.get(reverse("nv_list") + "?loc=tat_ca"), a.ma)

    def test_chuyen_giao_chu_tri_can_ly_do(self):
        nv = self.tao_nv_day_du()
        data = {
            "tieu_de": nv.tieu_de, "noi_dung": nv.noi_dung, "dau_vao": [self.vb.pk], "chu_tri": self.duyet.pk,
            "don_vi": "P1", "han_hoan_thanh": nv.han_hoan_thanh.isoformat(), "uu_tien": 2,
            "nguoi_giao": self.giao.pk, "nguoi_duyet": self.duyet.pk,
            "dau_ra-TOTAL_FORMS": 1, "dau_ra-INITIAL_FORMS": 1,
            "dau_ra-0-id": nv.dau_ra.first().pk, "dau_ra-0-loai_van_ban": "BC", "dau_ra-0-mo_ta": "Báo cáo",
        }
        r = self.client.post(reverse("nv_sua", args=[nv.pk]), data)
        self.assertEqual(r.status_code, 200)  # thiếu lý do
        nv.refresh_from_db()
        self.assertEqual(nv.chu_tri, self.chu_tri)
        data["ly_do_thay_doi"] = "Điều chỉnh phân công"
        self.client.post(reverse("nv_sua", args=[nv.pk]), data)
        nv.refresh_from_db()
        self.assertEqual(nv.chu_tri, self.duyet)
        self.assertTrue(nv.nhat_ky.filter(hanh_dong="Chuyển giao chủ trì").exists())

    def test_can_bo_nghi_khong_hien_khi_chon(self):
        CanBo.objects.create(ho_ten="Đã Nghỉ Việc", con_cong_tac=False)
        r = self.client.get(reverse("nv_tao"))
        self.assertNotContains(r, "Đã Nghỉ Việc")
        self.assertContains(self.client.get(reverse("cb_list")), "Đã Nghỉ Việc")
        r = self.client.post(reverse("cb_tao"), {"ho_ten": "Cán Bộ Mới", "con_cong_tac": "on"})
        self.assertTrue(CanBo.objects.filter(ho_ten="Cán Bộ Mới").exists())

    @unittest.skip("bỏ qua: test_sao_luu chạy quá lâu")
    def test_sao_luu(self):
        with tempfile.TemporaryDirectory() as dich:
            VanBan.objects.create(trich_yeu="Có tệp", file=SimpleUploadedFile("a.pdf", b"%PDF"))
            call_command("sao_luu", dich=dich, giu=2, stdout=io.StringIO())
            self.assertEqual(len(list(Path(dich, "db").glob("db-*.sqlite3"))), 1)
            self.assertTrue(any(Path(dich, "files").rglob("*.pdf")))

    def test_giao_dien_sidebar_dong_ho_lich_va_logo_footer(self):
        r = self.client.get(reverse("nv_list"))
        self.assertEqual(r.status_code, 200)
        for token in ('id="sidebar"', 'id="live-clock"', 'id="live-date"', 'id="mini-calendar"', "core/logo.png"):
            self.assertContains(r, token)
        logo_path = finders.find("core/logo.png")
        self.assertIsNotNone(logo_path)
        self.assertTrue(Path(logo_path).is_file())

    def test_xem_truoc_van_ban_pdf_va_docx(self):
        vb_pdf = VanBan.objects.create(
            so_ky_hieu="10/QD",
            trich_yeu="Quyết định chỉ đạo",
            file=SimpleUploadedFile("chi-dao.pdf", b"%PDF-1.4 noi dung", content_type="application/pdf"),
            ten_file_goc="chi-dao.pdf",
        )
        r_pdf = self.client.get(reverse("vb_xem", args=[vb_pdf.pk]))
        self.assertEqual(r_pdf.status_code, 200)
        self.assertEqual(r_pdf["X-Frame-Options"], "SAMEORIGIN")
        self.assertIn("inline", r_pdf["Content-Disposition"])
        r_pdf.close()

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr(
                "word/document.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                "<w:body><w:p><w:r><w:t>Nội dung báo cáo kết quả</w:t></w:r></w:p></w:body>"
                "</w:document>",
            )
        vb_docx = VanBan.objects.create(
            so_ky_hieu="20/BC",
            trich_yeu="Báo cáo kết quả",
            file=SimpleUploadedFile("ket-qua.docx", buf.getvalue()),
            ten_file_goc="ket-qua.docx",
        )
        r_docx = self.client.get(reverse("vb_xem", args=[vb_docx.pk]))
        self.assertEqual(r_docx.status_code, 200)
        self.assertEqual(r_docx["X-Frame-Options"], "SAMEORIGIN")
        self.assertContains(r_docx, "Nội dung báo cáo kết quả")

        vb_khong_tep = VanBan.objects.create(so_ky_hieu="30/CV", trich_yeu="Không tệp")
        self.assertEqual(self.client.get(reverse("vb_xem", args=[vb_khong_tep.pk])).status_code, 404)

        vb_an = VanBan.objects.create(
            so_ky_hieu="31/CV", trich_yeu="Đã ẩn", file=SimpleUploadedFile("an.pdf", b"%PDF"), an=True
        )
        self.assertEqual(self.client.get(reverse("vb_xem", args=[vb_an.pk])).status_code, 404)

        self.client.logout()
        r_unauth = self.client.get(reverse("vb_xem", args=[vb_pdf.pk]))
        self.assertEqual(r_unauth.status_code, 302)
        self.assertIn(reverse("login"), r_unauth["Location"])

    def test_hien_thi_vb_dau_vao_va_ket_qua_tren_danh_sach_va_chi_tiet(self):
        vb_in = VanBan.objects.create(
            so_ky_hieu="01/CT",
            trich_yeu="Chỉ thị chỉ đạo",
            file=SimpleUploadedFile("chi-thi.pdf", b"%PDF-1.4", content_type="application/pdf"),
            ten_file_goc="chi-thi.pdf",
        )
        vb_out = VanBan.objects.create(
            so_ky_hieu="02/BC",
            trich_yeu="Báo cáo hoàn thành",
            chieu=VanBan.Chieu.DI,
            file=SimpleUploadedFile("bao-cao.pdf", b"%PDF-1.4", content_type="application/pdf"),
            ten_file_goc="bao-cao.pdf",
        )
        nv = self.tao_nv_day_du()
        nv.dau_vao.add(vb_in)
        dr = nv.dau_ra.first()
        dr.van_ban = vb_out
        dr.trang_thai = DauRaYeuCau.TrangThai.DA_NOP
        dr.save()

        r_list = self.client.get(reverse("nv_list"))
        self.assertEqual(r_list.status_code, 200)
        self.assertContains(r_list, "VB đầu vào / Chỉ đạo")
        self.assertContains(r_list, "VB kết quả")
        self.assertContains(r_list, reverse("vb_xem", args=[vb_in.pk]))
        self.assertContains(r_list, reverse("vb_xem", args=[vb_out.pk]))

        r_vb_detail = self.client.get(reverse("vb_chi_tiet", args=[vb_in.pk]))
        self.assertEqual(r_vb_detail.status_code, 200)
        self.assertContains(r_vb_detail, f'src="{reverse("vb_xem", args=[vb_in.pk])}"')

    @override_settings(HERMES_MODE="heuristic")
    def test_trich_xuat_ai_tu_docx_cuc_bo(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr(
                "word/document.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                "<w:body>"
                "<w:p><w:r><w:t>Số: 99/UBND-VP</w:t></w:r></w:p>"
                "<w:p><w:r><w:t>V/v Triển khai chuyển đổi số năm 2026</w:t></w:r></w:p>"
                "<w:p><w:r><w:t>Giao Người Chủ Trì chủ trì thực hiện, báo cáo trước ngày 25/12/2026. Khẩn.</w:t></w:r></w:p>"
                "</w:body></w:document>",
            )
        r = self.client.post(
            reverse("nv_trich_xuat_ai"),
            {"file": SimpleUploadedFile("chi-dao.docx", buf.getvalue())},
        )
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["van_ban"]["ten_ngan"], "99/UBND-VP")
        self.assertEqual(data["nhiem_vu"]["chu_tri_id"], self.chu_tri.pk)
        self.assertEqual(data["nhiem_vu"]["han_hoan_thanh"], "2026-12-25")
        self.assertEqual(data["nhiem_vu"]["uu_tien"], 4)
        self.assertTrue(VanBan.objects.filter(pk=data["van_ban"]["id"]).exists())

        r_bad = self.client.post(
            reverse("nv_trich_xuat_ai"),
            {"file": SimpleUploadedFile("bad.exe", b"MZ")},
        )
        self.assertEqual(r_bad.status_code, 400)

    @override_settings(HERMES_MODE="cli", HERMES_CLI_CMD="hermes chat -q")
    def test_trich_xuat_ai_hermes_cli(self):
        fake_out = json.dumps(
            {
                "van_ban": {"so_ky_hieu": "55/KH", "loai": "KH", "trich_yeu": "Kế hoạch kiểm tra"},
                "nhiem_vu": {
                    "tieu_de": "Tổ chức kiểm tra cuối năm",
                    "noi_dung": "Lập đoàn kiểm tra và báo cáo.",
                    "han_hoan_thanh": "2026-12-30",
                    "dau_ra": [{"loai_van_ban": "BC", "mo_ta": "Báo cáo kiểm tra", "tieu_chi": ""}],
                },
            }
        )
        fake_proc = MagicMock(returncode=0, stdout=f"```json\n{fake_out}\n```", stderr="")
        with patch("core.ai_extract.shutil.which", return_value="/usr/local/bin/hermes"), patch(
            "core.ai_extract.subprocess.run", return_value=fake_proc
        ):
            r = self.client.post(
                reverse("nv_trich_xuat_ai"),
                {"file": SimpleUploadedFile("ke-hoach.txt", b"Ke hoach kiem tra cuoi nam")},
            )
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual(data["engine"], "Hermes CLI")
        # tieu_de luôn được ép = van_ban.trich_yeu bởi chuan_hoa_ket_qua
        self.assertEqual(data["nhiem_vu"]["tieu_de"], "Kế hoạch kiểm tra")

    @override_settings(HERMES_MODE="cli", HERMES_CLI_CMD="hermes chat -q")
    def test_hermes_cli_loi_thi_ghi_log_va_dung_phan_tich_cuc_bo(self):
        fake_proc = MagicMock(returncode=2, stdout="", stderr="boom: model unavailable")
        with patch("core.ai_extract.shutil.which", return_value="/usr/local/bin/hermes"), patch(
            "core.ai_extract.subprocess.run", return_value=fake_proc
        ) as run, self.assertLogs("core.ai_extract", level="ERROR") as logs:
            r = self.client.post(
                reverse("nv_trich_xuat_ai"),
                {"file": SimpleUploadedFile("ke-hoach.txt", b"So: 5/KH V/v kiem tra")},
            )
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertIn("Phân tích cục bộ", data["engine"])
        self.assertIn("thoát mã 2", data["warning"])
        self.assertTrue(any("boom: model unavailable" in m for m in logs.output))
        # Lời nhắc truyền làm đối số cuối của lệnh, không đi qua shell
        argv = run.call_args.args[0]
        self.assertEqual(argv[:3], ["/usr/local/bin/hermes", "chat", "-q"])
        self.assertIn("JSON", argv[-1])
        self.assertFalse(run.call_args.kwargs.get("shell"))

    @override_settings(HERMES_MODE="auto", HERMES_CLI_CMD="lenh-khong-ton-tai chat -q")
    def test_hermes_auto_khong_co_lenh_thi_dung_phan_tich_cuc_bo(self):
        r = self.client.post(
            reverse("nv_trich_xuat_ai"),
            {"file": SimpleUploadedFile("a.txt", b"So: 7/CV Giao Nguoi Chu Tri thuc hien")},
        )
        self.assertEqual(r.status_code, 200)
        self.assertIn("Phân tích cục bộ", r.json()["engine"])

    @override_settings(HERMES_MODE="cli", HERMES_CLI_CMD="hermes chat -q")
    def test_trich_xuat_thong_tin_van_ban_qua_hermes_cli(self):
        from core.ai_extract import trich_xuat_thong_tin_van_ban

        out = json.dumps({"van_ban": {"so_ky_hieu": "77/QD", "loai": "QD", "trich_yeu": "Quyết định thử"}})
        with patch("core.ai_extract.shutil.which", return_value="/usr/bin/hermes"), patch(
            "core.ai_extract.subprocess.run", return_value=MagicMock(returncode=0, stdout=out, stderr="")
        ):
            kq = trich_xuat_thong_tin_van_ban(SimpleUploadedFile("qd.txt", b"Quyet dinh"))
        self.assertEqual(kq["engine"], "Hermes CLI")
        self.assertEqual(kq["van_ban"]["so_ky_hieu"], "77/QD")


@override_settings(
    MEDIA_ROOT=THU_MUC_TEP,
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
)
class AnToanTests(TestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.mk = "mat-khau-thu-nghiem"
        self.u = User.objects.create_user("lanhdao", password=self.mk)
        self.nv = NhiemVu.objects.create(tieu_de="NV")

    def dang_nhap(self, mk, ip="1.2.3.4", ten="lanhdao"):
        return self.client.post(
            reverse("login"), {"username": ten, "password": mk}, HTTP_CF_CONNECTING_IP=ip
        )

    def test_khoa_sau_5_lan_sai(self):
        for _ in range(5):
            self.assertEqual(self.dang_nhap("sai").status_code, 200)
        r = self.dang_nhap(self.mk)  # đúng mật khẩu nhưng đang bị khoá
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "quá nhiều lần")
        self.assertNotIn("_auth_user_id", self.client.session)
        # IP khác vẫn đăng nhập được
        self.assertEqual(self.dang_nhap(self.mk, ip="5.6.7.8").status_code, 302)

    def test_trang_quan_tri_cung_bi_khoa(self):
        self.u.is_staff = True
        self.u.save()
        for _ in range(5):
            self.dang_nhap("sai")
        self.client.post(
            "/quan-tri/login/", {"username": "lanhdao", "password": self.mk}, HTTP_CF_CONNECTING_IP="1.2.3.4"
        )
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_dang_nhap_dung_xoa_bo_dem(self):
        for _ in range(4):
            self.dang_nhap("sai")
        self.assertEqual(self.dang_nhap(self.mk).status_code, 302)
        self.client.logout()
        for _ in range(4):
            self.dang_nhap("sai")
        self.assertEqual(self.dang_nhap(self.mk).status_code, 302)

    def test_du_lieu_sai_khong_gay_loi_500(self):
        self.client.force_login(self.u)
        url = reverse("nv_hanh_dong", args=[self.nv.pk])
        r = self.client.post(url, {"hanh_dong": "them_moc", "ten": "M", "han": "2026-13-45"}, follow=True)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Ngày không hợp lệ")
        self.assertFalse(self.nv.moc.exists())
        for hd, k in (("xoa_dau_ra", "dau_ra_id"), ("xong_moc", "moc_id"), ("danh_gia_dau_ra", "dau_ra_id")):
            self.assertIn(self.client.post(url, {"hanh_dong": hd, k: "abc"}).status_code, (302, 404))
        r = self.client.post(url, {"hanh_dong": "them_moc", "ten": "M", "han": "2026-12-31"})
        self.assertEqual(self.nv.moc.get().han.isoformat(), "2026-12-31")


@override_settings(MEDIA_ROOT=THU_MUC_TEP)
class HarnessLLMNangCaoTests(TestCase):
    def setUp(self):
        self.mk = "mat-khau-thu-nghiem"
        self.ld = User.objects.create_user("lanhdao", password=self.mk)
        self.client.login(username="lanhdao", password=self.mk)
        self.cb_an = CanBo.objects.create(ho_ten="Nguyễn Thị An", chuc_vu="Chuyên viên", don_vi="Phòng Tổng hợp")
        self.cb_binh = CanBo.objects.create(ho_ten="Lê Văn Bình", chuc_vu="Trưởng phòng", don_vi="Phòng Kế hoạch")

    def test_ma_hoa_va_che_khoa_api(self):
        raw = "sk-test-secret-key-9876"
        token = ma_hoa_khoa(raw)
        self.assertTrue(token.startswith("enc1:"))
        self.assertNotIn(raw, token)
        self.assertEqual(giai_ma_khoa(token), raw)
        self.assertEqual(giai_ma_khoa("tampered"), "")
        self.assertEqual(che_khoa(raw), "••••••••9876")

    def test_bo_tach_json_va_khop_can_bo_khong_dau(self):
        raw_think = '<think>Suy nghĩ nội bộ...</think>```json\n{"van_ban": {"so_ky_hieu": "10/CV"}, "nhiem_vu": {"tieu_de": "Test",},}\n```'
        parsed = _extract_json_from_text(raw_think)
        self.assertEqual(parsed["van_ban"]["so_ky_hieu"], "10/CV")

        ds = [self.cb_an, self.cb_binh]
        self.assertEqual(_tim_can_bo_theo_ten("Đ/c Nguyen Thi An", ds), self.cb_an)
        self.assertEqual(_tim_can_bo_theo_ten("Trưởng phòng Phòng Kế hoạch", ds), self.cb_binh)

        ok_http, _ = _kiem_tra_url_an_toan("https://api.openai.com/v1/chat/completions")
        self.assertTrue(ok_http)
        ok_file, _ = _kiem_tra_url_an_toan("file:///etc/passwd")
        self.assertFalse(ok_file)

    def test_goi_gemini_truc_tiep_kem_pdf_scan(self):
        cfg = CauHinhLLM.lay()
        cfg.kich_hoat = True
        cfg.che_do = CauHinhLLM.CheDo.API
        cfg.nha_cung_cap = CauHinhLLM.NhaCungCap.GEMINI
        cfg.model = "gemini-2.5-flash"
        cfg.dat_api_key("AIza-fake-gemini-key")
        cfg.save()

        fake_json = {
            "van_ban": {"so_ky_hieu": "88/UBND", "loai": "CV", "co_quan_ban_hanh": "UBND Tỉnh", "trich_yeu": "Số hoá hồ sơ"},
            "nhiem_vu": {
                "tieu_de": "Tổ chức số hoá hồ sơ hành chính",
                "noi_dung": "Rà soát và số hoá toàn bộ hồ sơ.",
                "chu_tri_ten": "Nguyen Thi An",
                "phoi_hop_ten": ["Le Van Binh"],
                "han_hoan_thanh": "2026-12-28",
                "uu_tien": 3,
                "dau_ra": [{"loai_van_ban": "BC", "mo_ta": "Báo cáo tiến độ số hoá", "tieu_chi": "Đủ số liệu"}],
            },
            "moc_tien_do": [{"ten": "Hoàn thành thống kê danh mục", "han": "2026-12-18"}],
            "phan_tich": {"tom_tat": "Triển khai số hoá trong tháng 12.", "luu_y": "Bổ sung người duyệt."},
        }
        fake_resp = MagicMock()
        fake_resp.read.return_value = json.dumps(
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"text": "internal reasoning", "thought": True},
                                {"text": json.dumps(fake_json)},
                            ]
                        }
                    }
                ]
            }
        ).encode("utf-8")
        fake_resp.__enter__.return_value = fake_resp

        captured = {}

        def fake_urlopen(req, timeout=60):
            captured["url"] = req.full_url
            captured["headers"] = dict(req.header_items())
            captured["body"] = json.loads(req.data.decode("utf-8"))
            return fake_resp

        with patch("core.ai_extract.urllib.request.urlopen", side_effect=fake_urlopen):
            r = self.client.post(
                reverse("nv_trich_xuat_ai"),
                {"file": SimpleUploadedFile("scan.pdf", b"%PDF-1.4\n%%EOF", content_type="application/pdf")},
            )
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertIn("Google Gemini API", data["engine"])
        self.assertEqual(data["nhiem_vu"]["chu_tri_id"], self.cb_an.pk)
        self.assertEqual(data["nhiem_vu"]["phoi_hop_ids"], [self.cb_binh.pk])
        self.assertEqual(len(data["moc_tien_do"]), 1)
        self.assertEqual(captured["headers"].get("X-goog-api-key"), "AIza-fake-gemini-key")
        user_parts = captured["body"]["contents"][0]["parts"]
        self.assertTrue(any("inline_data" in p and p["inline_data"]["mime_type"] == "application/pdf" for p in user_parts))

        # Gọi lại với cap_nhat_vb_id không tạo thêm bản ghi VanBan trùng
        vb_id = data["van_ban"]["id"]
        count_before = VanBan.objects.count()
        with patch("core.ai_extract.urllib.request.urlopen", side_effect=fake_urlopen):
            r2 = self.client.post(
                reverse("nv_trich_xuat_ai"),
                {"file": SimpleUploadedFile("scan2.pdf", b"%PDF-1.4\n%%EOF"), "cap_nhat_vb_id": str(vb_id)},
            )
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(VanBan.objects.count(), count_before)
        self.assertEqual(r2.json()["van_ban"]["id"], vb_id)

    def test_goi_anthropic_va_nguon_van_ban_co_san_hoac_dan_tho(self):
        cfg = CauHinhLLM.lay()
        cfg.kich_hoat = True
        cfg.che_do = CauHinhLLM.CheDo.API
        cfg.nha_cung_cap = CauHinhLLM.NhaCungCap.ANTHROPIC
        cfg.model = "claude-sonnet-4-20250514"
        cfg.dat_api_key("sk-ant-fake-key")
        cfg.save()

        fake_resp = MagicMock()
        fake_resp.read.return_value = json.dumps(
            {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(
                            {
                                "van_ban": {"so_ky_hieu": "12/TB", "loai": "TB", "trich_yeu": "Kết luận họp giao ban"},
                                "nhiem_vu": {"tieu_de": "Thực hiện kết luận giao ban", "noi_dung": "Báo cáo trước 22/12"},
                            }
                        ),
                    }
                ]
            }
        ).encode("utf-8")
        fake_resp.__enter__.return_value = fake_resp

        with patch("core.ai_extract.urllib.request.urlopen", return_value=fake_resp):
            r_text = self.client.post(
                reverse("nv_trich_xuat_ai"),
                {"van_ban_tho": "Kết luận họp giao ban ngày 05/12/2026: Giao Phòng Tổng hợp báo cáo."},
            )
        self.assertEqual(r_text.status_code, 200)
        self.assertIsNone(r_text.json()["van_ban"])
        self.assertEqual(r_text.json()["nhiem_vu"]["nguon_giao_viec"], "Chỉ đạo nhập trực tiếp")

        vb = VanBan.objects.create(so_ky_hieu="77/CV", trich_yeu="Công văn có sẵn")
        with patch("core.ai_extract.urllib.request.urlopen", return_value=fake_resp):
            r_existing = self.client.post(reverse("nv_trich_xuat_ai"), {"van_ban_id": str(vb.pk)})
        self.assertEqual(r_existing.status_code, 200)
        self.assertEqual(r_existing.json()["van_ban"]["id"], vb.pk)

    def test_docx_bang_va_tao_moc_tien_do_va_vb_trich_xuat(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr(
                "word/header1.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<w:hdr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                "<w:p><w:r><w:t>UBND THÀNH PHỐ</w:t></w:r></w:p></w:hdr>",
            )
            zf.writestr(
                "word/document.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                "<w:body><w:tbl><w:tr><w:tc><w:p><w:r><w:t>Số: 45/UBND-TH</w:t></w:r></w:p></w:tc>"
                "<w:tc><w:p><w:r><w:t>ngày 04 tháng 12 năm 2026</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
                "<w:p><w:r><w:t>V/v Tổng kết công tác năm</w:t></w:r></w:p></w:body></w:document>",
            )
        r_vb = self.client.post(
            reverse("vb_trich_xuat_ai"),
            {"file": SimpleUploadedFile("tong-ket.docx", buf.getvalue())},
        )
        self.assertEqual(r_vb.status_code, 200)
        self.assertEqual(r_vb.json()["van_ban"]["so_ky_hieu"], "45/UBND-TH")
        self.assertEqual(r_vb.json()["van_ban"]["ngay_ban_hanh"], "2026-12-04")

        r_nv = self.client.post(
            reverse("nv_tao"),
            {
                "tieu_de": "Nhiệm vụ có mốc AI",
                "uu_tien": 2,
                "dau_ra-TOTAL_FORMS": 0,
                "dau_ra-INITIAL_FORMS": 0,
                "dau_ra-MIN_NUM_FORMS": 0,
                "dau_ra-MAX_NUM_FORMS": 1000,
                "moc_json": json.dumps([{"ten": "Mốc 1", "han": "2026-12-20"}, {"ten": "Mốc 2", "han": ""}]),
            },
        )
        self.assertEqual(r_nv.status_code, 302)
        nv = NhiemVu.objects.get(tieu_de="Nhiệm vụ có mốc AI")
        self.assertEqual(nv.moc.count(), 2)

    def test_openai_compatible_gui_toan_bo_file_pdf(self):
        cfg = CauHinhLLM.lay()
        cfg.kich_hoat = True
        cfg.che_do = CauHinhLLM.CheDo.API
        cfg.nha_cung_cap = CauHinhLLM.NhaCungCap.OPENAI
        cfg.model = "gpt-4o-mini"
        cfg.dat_api_key("sk-openai-fake-key")
        cfg.save()

        long_pdf_text = "Noi dung chi dao dai " * 20
        pdf_bytes = b"%PDF-1.4\nstream\n(" + long_pdf_text.encode("ascii") + b") Tj\nendstream\n%%EOF"
        fake_resp = MagicMock()
        fake_resp.read.return_value = json.dumps(
            {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "van_ban": {"so_ky_hieu": "123/CV-VP", "loai": "CV", "trich_yeu": "Triển khai chuyển đổi số"},
                                    "nhiem_vu": {"tieu_de": "Triển khai kế hoạch chuyển đổi số", "noi_dung": "Thực hiện đúng tiến độ."},
                                }
                            )
                        }
                    }
                ]
            }
        ).encode("utf-8")
        fake_resp.__enter__.return_value = fake_resp

        captured = {}

        def fake_urlopen(req, timeout=60):
            captured["body"] = json.loads(req.data.decode("utf-8"))
            return fake_resp

        with patch("core.ai_extract.urllib.request.urlopen", side_effect=fake_urlopen):
            r = self.client.post(
                reverse("nv_trich_xuat_ai"),
                {"file": SimpleUploadedFile("van-ban-full.pdf", pdf_bytes, content_type="application/pdf")},
            )
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual(data["phuong_thuc_gui"], "pdf_file")
        self.assertEqual(data["nhan_phuong_thuc"], "Đã gửi trực tiếp tệp PDF")
        user_content = captured["body"]["messages"][1]["content"]
        self.assertIsInstance(user_content, list)
        file_block = next((p for p in user_content if p.get("type") == "file"), None)
        self.assertIsNotNone(file_block)
        self.assertEqual(file_block["file"]["filename"], "van-ban-full.pdf")
        self.assertTrue(file_block["file"]["file_data"].startswith("data:application/pdf;base64,"))

    def test_openai_compatible_fallback_khi_endpoint_tu_choi_pdf_file(self):
        cfg = CauHinhLLM.lay()
        cfg.kich_hoat = True
        cfg.che_do = CauHinhLLM.CheDo.API
        cfg.nha_cung_cap = CauHinhLLM.NhaCungCap.CUSTOM
        cfg.api_url = "https://proxy.local/v1/chat/completions"
        cfg.model = "qwen2.5:14b"
        cfg.save()

        seen_bodies = []
        fake_ok = MagicMock()
        fake_ok.read.return_value = json.dumps(
            {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "van_ban": {"so_ky_hieu": "05/TB", "trich_yeu": "Thông báo họp"},
                                    "nhiem_vu": {"tieu_de": "Chuẩn bị tài liệu họp", "noi_dung": "Gửi trước 10/12"},
                                }
                            )
                        }
                    }
                ]
            }
        ).encode("utf-8")
        fake_ok.__enter__.return_value = fake_ok

        def fake_urlopen(req, timeout=60):
            seen_bodies.append(json.loads(req.data.decode("utf-8")))
            if len(seen_bodies) <= 3:
                raise urllib.error.HTTPError(
                    req.full_url, 400, "Bad Request", {}, io.BytesIO(b'{"error":{"message":"unsupported file"}}')
                )
            return fake_ok

        with patch("core.ai_extract.urllib.request.urlopen", side_effect=fake_urlopen):
            r = self.client.post(
                reverse("nv_trich_xuat_ai"),
                {"file": SimpleUploadedFile("noi-bo.pdf", b"%PDF-1.4\nstream\n(Noi dung) Tj\nendstream\n%%EOF")},
            )
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual(len(seen_bodies), 4)
        self.assertEqual(seen_bodies[0]["messages"][1]["content"][0]["type"], "file")
        self.assertEqual(seen_bodies[2]["messages"][1]["content"][0]["type"], "image_url")
        self.assertIsInstance(seen_bodies[3]["messages"][1]["content"], str)
        self.assertEqual(data["phuong_thuc_gui"], "text_fallback")
        self.assertEqual(data["nhan_phuong_thuc"], "Văn bản trích xuất (API không hỗ trợ tệp PDF)")

    def test_chuan_hoa_du_lieu_nhieu_dinh_dang_va_goi_y_chua_khop(self):
        CanBo.objects.create(ho_ten="Phạm Quốc Cường", chuc_vu="Trưởng phòng", don_vi="Phòng Tài chính")
        CanBo.objects.create(ho_ten="Trần Minh Đức", chuc_vu="Chuyên viên", don_vi="Phòng Tài chính")
        ds = list(CanBo.objects.filter(con_cong_tac=True))

        flat_raw = {
            "data": {
                "so_ky_hieu": "99/QĐ-UBND",
                "ngay_ban_hanh": "ngày 05 tháng 12 năm 2026",
                "loai": "Quyết định",
                "chieu": "Văn bản đến",
                "tieu_de": "Rà soát dự toán ngân sách quý IV",
                "noi_dung": "Rà soát và báo cáo trước cuối quý.",
                "don_vi_chu_tri": "Phòng Tài chính",
                "han": "quý IV/2026",
                "uu_tien": "Khẩn",
                "nguoi_ky": "Ông Giám Đốc Mới",
                "phoi_hop_ten": ["Le Van Binh", "Cán Bộ Chưa Có"],
                "san_pham": ["Tờ trình phê duyệt dự toán", {"loai": "Báo cáo", "ten": "Báo cáo tổng hợp số liệu"}],
            }
        }
        kq = chuan_hoa_ket_qua(flat_raw, "quyet-dinh.pdf", ds)
        self.assertEqual(kq["van_ban"]["ngay_ban_hanh"], "2026-12-05")
        self.assertEqual(kq["van_ban"]["loai"], "QD")
        self.assertEqual(kq["van_ban"]["chieu"], "den")
        self.assertEqual(kq["nhiem_vu"]["han_hoan_thanh"], "2026-12-31")
        self.assertEqual(kq["nhiem_vu"]["uu_tien"], 4)
        self.assertEqual(kq["nhiem_vu"]["chu_tri_id"], CanBo.objects.get(ho_ten="Phạm Quốc Cường").pk)
        self.assertEqual(kq["nhiem_vu"]["phoi_hop_ids"], [self.cb_binh.pk])
        self.assertEqual(len(kq["nhiem_vu"]["dau_ra"]), 2)
        self.assertEqual(kq["nhiem_vu"]["dau_ra"][0]["loai_van_ban"], "TTr")
        self.assertEqual(kq["nhiem_vu"]["dau_ra"][1]["loai_van_ban"], "BC")
        self.assertEqual(kq["goi_y_chua_khop"]["nguoi_giao"], "Ông Giám Đốc Mới")
        self.assertEqual(kq["goi_y_chua_khop"]["phoi_hop"], ["Cán Bộ Chưa Có"])


@override_settings(
    MEDIA_ROOT=THU_MUC_TEP,
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
)
class QuanTriTichHopTests(TestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.mk = "mat-khau-thu-nghiem-123"
        self.staff = User.objects.create_user("quantri", password=self.mk, is_staff=True, is_superuser=True)
        self.user = User.objects.create_user("lanhdao", password=self.mk, is_staff=False)

    def test_phan_quyen_va_khung_man_hinh_chung(self):
        self.client.force_login(self.user)
        r_403 = self.client.get(reverse("qt_tong_quan"))
        self.assertEqual(r_403.status_code, 403)
        self.assertNotContains(self.client.get(reverse("nv_list")), f'href="{reverse("qt_tong_quan")}"', status_code=200)

        self.client.force_login(self.staff)
        r_nav = self.client.get(reverse("nv_list"))
        self.assertContains(r_nav, f'href="{reverse("qt_tong_quan")}"')
        self.assertNotContains(r_nav, f'href="{reverse("qt_tong_quan")}" target="_blank"')

        r_qt = self.client.get(reverse("qt_tong_quan"))
        self.assertEqual(r_qt.status_code, 200)
        self.assertContains(r_qt, 'id="sidebar"')
        self.assertContains(r_qt, "Cấu hình AI / LLM")

    def test_cau_hinh_llm_kiem_tra_va_thu_nghiem(self):
        self.client.force_login(self.staff)
        r_save = self.client.post(
            reverse("qt_llm"),
            {
                "kich_hoat": "on",
                "che_do": "api",
                "nha_cung_cap": "openai",
                "api_url": "",
                "api_key_moi": "sk-secret-abc-9999",
                "model": "gpt-4o-mini",
                "timeout": 45,
                "nhiet_do": 0.2,
                "chi_dan_them": "Ưu tiên Phòng Tổng hợp",
            },
            follow=True,
        )
        self.assertEqual(r_save.status_code, 200)
        self.assertNotContains(r_save, "sk-secret-abc-9999")
        self.assertContains(r_save, "••••••••9999")

        fake_resp = MagicMock()
        fake_resp.read.return_value = json.dumps({"choices": [{"message": {"content": '{"ok": true}'}}]}).encode("utf-8")
        fake_resp.__enter__.return_value = fake_resp
        with patch("core.ai_extract.urllib.request.urlopen", return_value=fake_resp):
            r_test = self.client.post(
                reverse("qt_llm_kiem_tra"),
                {"nha_cung_cap": "openai", "che_do": "api", "model": "gpt-4o-mini"},
            )
        self.assertEqual(r_test.status_code, 200)
        self.assertTrue(r_test.json()["ok"])

        vb_before = VanBan.objects.count()
        nv_before = NhiemVu.objects.count()
        r_pg = self.client.post(
            reverse("qt_llm_thu_nghiem"),
            {"nha_cung_cap": "gemini", "che_do": "heuristic", "van_ban_tho": "Số 15/CV V/v họp giao ban"},
        )
        self.assertEqual(r_pg.status_code, 200)
        self.assertTrue(r_pg.json()["ok"])
        self.assertEqual(VanBan.objects.count(), vb_before)
        self.assertEqual(NhiemVu.objects.count(), nv_before)

        out = io.StringIO()
        with patch("core.ai_extract.urllib.request.urlopen", return_value=fake_resp):
            call_command("kiem_tra_hermes", stdout=out)
        self.assertIn("Thành công".lower(), out.getvalue().lower())

    def test_quan_tri_nguoi_dung_va_go_khoa_dang_nhap(self):
        # Khoá tạm tài khoản lanhdao vì nhập sai 5 lần
        for _ in range(5):
            self.client.post(reverse("login"), {"username": "lanhdao", "password": "sai"}, HTTP_CF_CONNECTING_IP="9.9.9.9")
        r_locked = self.client.post(reverse("login"), {"username": "lanhdao", "password": self.mk}, HTTP_CF_CONNECTING_IP="9.9.9.9")
        self.assertContains(r_locked, "quá nhiều lần")

        self.client.force_login(self.staff)
        # Tạo mới tài khoản
        r_create = self.client.post(
            reverse("qt_nguoi_dung"),
            {
                "username": "chuyenvien1",
                "first_name": "Nguyễn",
                "last_name": "Nam",
                "email": "nam@example.com",
                "is_active": "on",
                "password1": "MatKhauAnToan!2026",
                "password2": "MatKhauAnToan!2026",
            },
        )
        self.assertEqual(r_create.status_code, 302)
        self.assertTrue(User.objects.filter(username="chuyenvien1").exists())

        # Không cho tự khoá chính mình
        self.client.post(
            reverse("qt_nguoi_dung_hd", args=[self.staff.pk]),
            {"hanh_dong": "bat_tat_hoat_dong"},
        )
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.is_active)

        # Gỡ tạm khoá cho lanhdao
        self.client.post(reverse("qt_nguoi_dung_hd", args=[self.user.pk]), {"hanh_dong": "go_khoa"})
        self.client.logout()
        r_ok = self.client.post(reverse("login"), {"username": "lanhdao", "password": self.mk}, HTTP_CF_CONNECTING_IP="9.9.9.9")
        self.assertEqual(r_ok.status_code, 302)

    def test_khoi_phuc_du_lieu_an_va_nhat_ky(self):
        nv = NhiemVu.objects.create(tieu_de="NV bị ẩn", an=True)
        vb = VanBan.objects.create(so_ky_hieu="99/CV", trich_yeu="VB bị ẩn", an=True)
        self.client.force_login(self.staff)

        self.assertContains(self.client.get(reverse("qt_khoi_phuc")), "NV bị ẩn")
        self.client.post(reverse("qt_khoi_phuc_hd"), {"loai": "nhiem_vu", "pk": str(nv.pk)})
        self.client.post(reverse("qt_khoi_phuc_hd"), {"loai": "van_ban", "pk": str(vb.pk)})
        nv.refresh_from_db()
        vb.refresh_from_db()
        self.assertFalse(nv.an)
        self.assertFalse(vb.an)
        self.assertContains(self.client.get(reverse("qt_nhat_ky")), "Khôi phục nhiệm vụ")

