"""Test upload văn bản kết quả từ giao diện (form gan_dau_ra)."""
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.contrib.auth.models import User
from django.urls import reverse

from core.models import CanBo, DauRaYeuCau, LoaiVanBan, NhiemVu, VanBan
from core.views import TT, DR


def _pdf():
    return SimpleUploadedFile("bao-cao.pdf", b"%PDF-1.4\n%%EOF", content_type="application/pdf")


def _docx():
    return SimpleUploadedFile("bao-cao.docx", b"PK\x03\x04" + b"0" * 100)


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

    def _post(self, data):
        data.setdefault("hanh_dong", "gan_dau_ra")
        data.setdefault("dau_ra_id", str(self.dr.pk))
        return self.client.post(self._url(), data)

    def _msgs(self, r):
        if hasattr(r, "context") and r.context:
            return [str(m) for m in r.context.get("messages", [])]
        return []

    # --- case 1: upload PDF đầy đủ ---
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
        print("PDF:", r.status_code, "van_ban:", self.dr.van_ban, "tt:", self.dr.trang_thai)
        print("  msgs:", self._msgs(r))
        self.assertEqual(r.status_code, 302, "Phải redirect sau upload")
        self.assertIsNotNone(self.dr.van_ban, "Phải gắn văn bản")
        self.assertEqual(self.dr.trang_thai, DR.DA_NOP)

    # --- case 2: không có file, chỉ metadata ---
    def test_upload_khong_co_file(self):
        r = self._post({
            "vb-so_ky_hieu": "124/BC",
            "vb-trich_yeu": "Bao cao khong kem tep",
            "vb-loai": "BC",
            "vb-chieu": "di",
        })
        self.dr.refresh_from_db()
        print("NO_FILE:", r.status_code, "van_ban:", self.dr.van_ban)
        print("  msgs:", self._msgs(r))
        # file là optional trong VanBan → phải cho phép
        self.assertEqual(r.status_code, 302)
        self.assertIsNotNone(self.dr.van_ban)

    # --- case 3: định dạng bị cấm ---
    def test_upload_dinh_dang_bi_cam(self):
        exe = SimpleUploadedFile("quai.exe", b"MZ...", content_type="application/octet-stream")
        r = self._post({
            "vb-so_ky_hieu": "125/BC",
            "vb-trich_yeu": "Tep cam",
            "vb-loai": "BC",
            "vb-chieu": "di",
            "vb-file": exe,
        })
        self.dr.refresh_from_db()
        print("EXE:", r.status_code, "van_ban:", self.dr.van_ban)
        print("  msgs:", self._msgs(r))
        # Phải báo lỗi, không gắn được
        self.assertIsNone(self.dr.van_ban)

    # --- case 4: chọn văn bản có sẵn ---
    def test_upload_chon_van_ban_co_san(self):
        vb = VanBan.objects.create(so_ky_hieu="99/CV", trich_yeu="VB co san", nguoi_tao=self.u)
        r = self._post({"van_ban_id": str(vb.pk)})
        self.dr.refresh_from_db()
        print("CO_SAN:", r.status_code, "van_ban:", self.dr.van_ban, "tt:", self.dr.trang_thai)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.dr.van_ban_id, vb.pk)
        self.assertEqual(self.dr.trang_thai, DR.DA_NOP)

    # --- case 5: upload docx ---
    def test_upload_docx(self):
        r = self._post({
            "vb-so_ky_hieu": "126/BC",
            "vb-trich_yeu": "Bao cao docx",
            "vb-loai": "BC",
            "vb-chieu": "di",
            "vb-file": _docx(),
        })
        self.dr.refresh_from_db()
        print("DOCX:", r.status_code, "van_ban:", self.dr.van_ban)
        print("  msgs:", self._msgs(r))
        self.assertEqual(r.status_code, 302)
        self.assertIsNotNone(self.dr.van_ban)
