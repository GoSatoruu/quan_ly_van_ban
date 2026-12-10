"""Test upload văn bản kết quả từ giao diện (form gan_dau_ra và luồng XHR)."""
import tempfile

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from core.models import CanBo, DauRaYeuCau, LoaiVanBan, NhiemVu, VanBan
from core.views import DR, TT

THU_MUC_UPLOAD_TEST = tempfile.mkdtemp(prefix="qlvb-upload-test-")


def _pdf():
    return SimpleUploadedFile("bao-cao.pdf", b"%PDF-1.4\n%%EOF", content_type="application/pdf")


def _docx():
    return SimpleUploadedFile("bao-cao.docx", b"PK\x03\x04" + b"0" * 100)


def _exe():
    return SimpleUploadedFile("quai.exe", b"MZ...", content_type="application/octet-stream")


@override_settings(MEDIA_ROOT=THU_MUC_UPLOAD_TEST)
class UploadDauRaTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("test_upload", password="x12345678")
        self.client.force_login(self.u)
        cb = CanBo.objects.create(ho_ten="CB Test", con_cong_tac=True)
        self.nv = NhiemVu.objects.create(
            tieu_de="NV upload test", trang_thai=TT.DANG_THUC_HIEN,
            chu_tri=cb, nguoi_giao=cb, nguoi_duyet=cb,
            han_hoan_thanh="2026-12-31", don_vi="Test",
            nguon_giao_viec="Hop", nguoi_tao=self.u,
        )
        self.dr = DauRaYeuCau.objects.create(
            nhiem_vu=self.nv, mo_ta="Bao cao tong ket",
            loai_van_ban=LoaiVanBan.BAO_CAO,
        )

    def _url(self):
        return reverse("nv_hanh_dong", args=[self.nv.pk])

    def _post(self, data, **extra):
        data.setdefault("hanh_dong", "gan_dau_ra")
        data.setdefault("dau_ra_id", str(self.dr.pk))
        return self.client.post(self._url(), data, **extra)

    def test_upload_pdf_day_du(self):
        r = self._post({
            "vb-so_ky_hieu": "123/BC",
            "vb-ngay_ban_hanh": "2026-12-08",
            "vb-loai": "BC",
            "vb-chieu": "di",
            "vb-trich_yeu": "Bao cao tong ket nam",
            "vb-file": _pdf(),
        })
        self.dr.refresh_from_db()
        self.assertEqual(r.status_code, 302, "Phải redirect sau upload")
        self.assertIsNotNone(self.dr.van_ban, "Phải gắn văn bản")
        self.assertEqual(self.dr.trang_thai, DR.DA_NOP)

    def test_upload_khong_co_file(self):
        r = self._post({
            "vb-so_ky_hieu": "124/BC",
            "vb-trich_yeu": "Bao cao khong kem tep",
            "vb-loai": "BC",
            "vb-chieu": "di",
        })
        self.dr.refresh_from_db()
        self.assertEqual(r.status_code, 302)
        self.assertIsNotNone(self.dr.van_ban)

    def test_upload_dinh_dang_bi_cam(self):
        r = self._post({
            "vb-so_ky_hieu": "125/BC",
            "vb-trich_yeu": "Tep cam",
            "vb-loai": "BC",
            "vb-chieu": "di",
            "vb-file": _exe(),
        })
        self.dr.refresh_from_db()
        self.assertIsNone(self.dr.van_ban)

    def test_upload_chon_van_ban_co_san(self):
        vb = VanBan.objects.create(so_ky_hieu="99/CV", trich_yeu="VB co san", nguoi_tao=self.u)
        r = self._post({"van_ban_id": str(vb.pk)})
        self.dr.refresh_from_db()
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.dr.van_ban_id, vb.pk)
        self.assertEqual(self.dr.trang_thai, DR.DA_NOP)

    def test_upload_docx(self):
        r = self._post({
            "vb-so_ky_hieu": "126/BC",
            "vb-trich_yeu": "Bao cao docx",
            "vb-loai": "BC",
            "vb-chieu": "di",
            "vb-file": _docx(),
        })
        self.dr.refresh_from_db()
        self.assertEqual(r.status_code, 302)
        self.assertIsNotNone(self.dr.van_ban)

    def test_xhr_van_ban_tao_hop_le_giu_message(self):
        r = self.client.post(
            reverse("vb_tao"),
            {
                "so_ky_hieu": "200/CV",
                "loai": "CV",
                "chieu": "den",
                "trich_yeu": "Van ban hop le qua XHR",
                "file": _pdf(),
            },
            HTTP_X_REQUESTED_WITH="fetch",
            HTTP_X_UPLOAD_XHR="1",
        )
        self.assertEqual(r.status_code, 200)
        payload = r.json()
        self.assertTrue(payload["ok"])
        self.assertIn("/van-ban/?open=", payload["redirect"])

        r_dest = self.client.get(payload["redirect"])
        self.assertContains(r_dest, "Đã lưu văn bản", status_code=200)

    def test_xhr_van_ban_tao_loi_tra_422_giu_du_lieu(self):
        r = self.client.post(
            reverse("vb_tao"),
            {
                "so_ky_hieu": "99/TEST",
                "loai": "CV",
                "chieu": "den",
                "trich_yeu": "Noi dung giu lai",
                "file": _exe(),
            },
            HTTP_X_REQUESTED_WITH="fetch",
            HTTP_X_UPLOAD_XHR="1",
        )
        self.assertEqual(r.status_code, 422)
        self.assertContains(r, "Chỉ nhận:", status_code=422)
        self.assertContains(r, "99/TEST", status_code=422)
        self.assertContains(r, "Noi dung giu lai", status_code=422)

    def test_xhr_gan_dau_ra_hop_le_va_loi_giu_message(self):
        r_ok = self._post(
            {
                "vb-so_ky_hieu": "201/BC",
                "vb-loai": "BC",
                "vb-chieu": "di",
                "vb-trich_yeu": "Bao cao XHR",
                "vb-file": _pdf(),
            },
            HTTP_X_REQUESTED_WITH="fetch",
            HTTP_X_UPLOAD_XHR="1",
        )
        self.assertEqual(r_ok.status_code, 200)
        p_ok = r_ok.json()
        self.assertTrue(p_ok["ok"])
        r_dest_ok = self.client.get(p_ok["redirect"])
        self.assertContains(r_dest_ok, "Đã gắn văn bản đầu ra.")

        dr2 = DauRaYeuCau.objects.create(
            nhiem_vu=self.nv, mo_ta="Bao cao 2", loai_van_ban=LoaiVanBan.BAO_CAO
        )
        r_err = self._post(
            {
                "dau_ra_id": str(dr2.pk),
                "vb-so_ky_hieu": "202/BC",
                "vb-loai": "BC",
                "vb-chieu": "di",
                "vb-trich_yeu": "Tep cam XHR",
                "vb-file": _exe(),
            },
            HTTP_X_REQUESTED_WITH="fetch",
            HTTP_X_UPLOAD_XHR="1",
        )
        self.assertEqual(r_err.status_code, 200)
        p_err = r_err.json()
        self.assertFalse(p_err["ok"])
        r_dest_err = self.client.get(p_err["redirect"])
        self.assertContains(r_dest_err, "Văn bản mới chưa hợp lệ")
