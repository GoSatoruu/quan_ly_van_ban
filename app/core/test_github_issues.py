"""Test tự động đẩy lỗi (ERROR+) lên GitHub Issue và lệnh kiem_tra_github."""

import io
import json
import logging
import urllib.error
from unittest.mock import MagicMock, patch

from django.core.cache import cache
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from core.github_issues import GitHubIssueHandler, che_du_lieu_nhay_cam


def _fake_http_resp(payload):
    resp = MagicMock()
    resp.read.return_value = json.dumps(payload).encode("utf-8")
    resp.__enter__.return_value = resp
    return resp


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    GITHUB_ISSUE_ENABLED=True,
    GITHUB_ISSUE_REPO="GoSatoruu/quan_ly_van_ban",
    GITHUB_ISSUE_TOKEN="ghp_testtoken1234567890abcdef",
    GITHUB_ISSUE_LABELS="auto-error,bug",
    GITHUB_ISSUE_COOLDOWN=3600,
    GITHUB_ISSUE_MAX_PER_HOUR=10,
)
class GitHubIssueReporterTests(TestCase):
    def setUp(self):
        cache.clear()
        self.handler = GitHubIssueHandler(dong_bo=True)
        self.logger = logging.getLogger("core.test_github_reporter")
        self.logger.handlers = [self.handler]
        self.logger.setLevel(logging.ERROR)
        self.logger.propagate = False

    def tearDown(self):
        self.logger.handlers = []
        self.logger.propagate = True

    def test_tao_issue_moi_va_chong_trung_cooldown(self):
        calls = []

        def fake_urlopen(req, timeout=8):
            calls.append((req.get_method(), req.full_url, req.data.decode("utf-8") if req.data else ""))
            if "/search/issues" in req.full_url:
                return _fake_http_resp({"total_count": 0, "items": []})
            return _fake_http_resp({"number": 42, "html_url": "https://github.com/GoSatoruu/quan_ly_van_ban/issues/42"})

        def _gay_loi():
            return 1 / 0

        with patch("core.github_issues.urllib.request.urlopen", side_effect=fake_urlopen):
            for _ in range(2):
                try:
                    _gay_loi()
                except ZeroDivisionError:
                    self.logger.exception("Lỗi chia 0 thử nghiệm")

        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][0], "GET")
        self.assertIn("/search/issues", calls[0][1])
        self.assertEqual(calls[1][0], "POST")
        self.assertTrue(calls[1][1].endswith("/repos/GoSatoruu/quan_ly_van_ban/issues"))
        body_sent = json.loads(calls[1][2])
        self.assertIn("[QLVB][ERROR]", body_sent["title"])
        self.assertIn("ZeroDivisionError", body_sent["body"])
        self.assertIn("fingerprint:", body_sent["body"])
        self.assertEqual(body_sent["labels"], ["auto-error", "bug"])

    @override_settings(GITHUB_ISSUE_COOLDOWN=0)
    def test_comment_vao_issue_dang_mo_neu_da_ton_tai(self):
        calls = []

        def fake_urlopen(req, timeout=8):
            calls.append((req.get_method(), req.full_url, req.data.decode("utf-8") if req.data else ""))
            if "/search/issues" in req.full_url:
                return _fake_http_resp({"total_count": 1, "items": [{"number": 77}]})
            return _fake_http_resp({"html_url": "https://github.com/GoSatoruu/quan_ly_van_ban/issues/77#issuecomment-1"})

        with patch("core.github_issues.urllib.request.urlopen", side_effect=fake_urlopen):
            self.logger.error("Lỗi kết nối Hermes CLI")

        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1][0], "POST")
        self.assertTrue(calls[1][1].endswith("/repos/GoSatoruu/quan_ly_van_ban/issues/77/comments"))

    @override_settings(GITHUB_ISSUE_COOLDOWN=0, GITHUB_ISSUE_MAX_PER_HOUR=2)
    def test_gioi_han_toi_da_moi_gio(self):
        def fake_urlopen(req, timeout=8):
            if "/search/issues" in req.full_url:
                return _fake_http_resp({"total_count": 0, "items": []})
            return _fake_http_resp({"number": 1, "html_url": "https://example.com/1"})

        with patch("core.github_issues.urllib.request.urlopen", side_effect=fake_urlopen) as m:
            self.logger.error("Loi mot")
            self.logger.error("Loi hai")
            self.logger.error("Loi ba vuot han muc")

        # 2 issue * (1 search + 1 create) = 4 lần gọi API
        self.assertEqual(m.call_count, 4)

    def test_che_du_lieu_nhay_cam(self):
        raw = (
            "Authorization: Bearer abcdef1234567890\n"
            "token=ghp_testtoken1234567890abcdef\n"
            "api_key=sk-openai-secret-9999999999\n"
            "password=MatKhauBiMat123\n"
        )
        sach = che_du_lieu_nhay_cam(raw)
        self.assertNotIn("abcdef1234567890", sach)
        self.assertNotIn("ghp_testtoken1234567890abcdef", sach)
        self.assertNotIn("sk-openai-secret-9999999999", sach)
        self.assertNotIn("MatKhauBiMat123", sach)
        self.assertIn("[REDACTED]", sach)

    def test_loi_mang_github_khong_gay_crash_hay_lap(self):
        with patch(
            "core.github_issues.urllib.request.urlopen",
            side_effect=urllib.error.URLError("network down"),
        ):
            self.logger.error("Lỗi khi gọi API ngoài")

    @override_settings(GITHUB_ISSUE_ENABLED=False)
    def test_tat_tinh_nang_thi_khong_gui(self):
        with patch("core.github_issues.urllib.request.urlopen") as m:
            self.logger.error("Không gửi khi tắt")
        m.assert_not_called()

    def test_lenh_kiem_tra_github(self):
        out = io.StringIO()
        with patch(
            "core.github_issues.urllib.request.urlopen",
            return_value=_fake_http_resp({"full_name": "GoSatoruu/quan_ly_van_ban", "private": True, "has_issues": True}),
        ):
            call_command("kiem_tra_github", stdout=out)
        self.assertIn("thành công", out.getvalue())
        self.assertNotIn("ghp_testtoken1234567890abcdef", out.getvalue())

        with self.settings(GITHUB_ISSUE_TOKEN=""):
            with self.assertRaises(CommandError):
                call_command("kiem_tra_github", stdout=io.StringIO())
