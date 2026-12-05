import io
import json
import tempfile
import zipfile
from datetime import timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import CanBo, DauRaYeuCau, NhiemVu, VanBan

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

    @override_settings(HERMES_MODE="heuristic", HERMES_API_URL="")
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

    @override_settings(HERMES_MODE="http", HERMES_API_URL="http://127.0.0.1:8642/v1/chat/completions", HERMES_MODEL="hermes-3")
    def test_trich_xuat_ai_hermes_http(self):
        fake_llm_json = {
            "van_ban": {
                "so_ky_hieu": "108/CT-UBND",
                "ngay_ban_hanh": "2026-12-05",
                "loai": "CT",
                "chieu": "den",
                "co_quan_ban_hanh": "UBND Tỉnh",
                "trich_yeu": "Chỉ thị tăng cường cải cách hành chính",
            },
            "nhiem_vu": {
                "tieu_de": "Tăng cường cải cách hành chính quý IV",
                "noi_dung": "Rà soát quy trình và lập báo cáo kết quả.",
                "chu_tri_id": self.chu_tri.pk,
                "phoi_hop_ids": [self.chu_tri.pk, self.giao.pk],
                "don_vi": "P1",
                "han_hoan_thanh": "20/12/2026",
                "uu_tien": 3,
                "nguoi_giao_id": self.giao.pk,
                "nguoi_duyet_id": self.duyet.pk,
                "dau_ra": [{"loai_van_ban": "BC", "mo_ta": "Báo cáo rà soát CCHC", "tieu_chi": "Đầy đủ số liệu"}],
            },
        }
        fake_resp = MagicMock()
        fake_resp.read.return_value = json.dumps(
            {"choices": [{"message": {"content": json.dumps(fake_llm_json)}}]}
        ).encode("utf-8")
        fake_resp.__enter__.return_value = fake_resp

        with patch("core.ai_extract.urllib.request.urlopen", return_value=fake_resp):
            r = self.client.post(
                reverse("nv_trich_xuat_ai"),
                {"file": SimpleUploadedFile("chi-thi.pdf", b"%PDF-1.4 test"), "yeu_cau": "Ưu tiên cao"},
            )
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertTrue(data["ok"])
        self.assertIn("Hermes HTTP", data["engine"])
        self.assertEqual(data["nhiem_vu"]["han_hoan_thanh"], "2026-12-20")
        self.assertEqual(data["nhiem_vu"]["chu_tri_id"], self.chu_tri.pk)
        self.assertEqual(data["nhiem_vu"]["phoi_hop_ids"], [self.giao.pk])
        self.assertEqual(len(data["nhiem_vu"]["dau_ra"]), 1)

    @override_settings(HERMES_MODE="cli", HERMES_CLI_CMD="hermes chat -q", HERMES_API_URL="")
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
        self.assertEqual(data["nhiem_vu"]["tieu_de"], "Tổ chức kiểm tra cuối năm")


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
