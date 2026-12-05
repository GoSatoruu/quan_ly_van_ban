"""Kiểm tra ứng dụng có gọi được Hermes Agent / LLM theo cấu hình HERMES_* hay không.

Chạy trên server:  docker compose exec app python manage.py kiem_tra_hermes
"""

import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core.ai_extract import _goi_hermes_http


class Command(BaseCommand):
    help = "Gửi một yêu cầu thử tới Hermes (HERMES_API_URL) và báo kết quả."

    def handle(self, *args, **opts):
        url = settings.HERMES_API_URL
        self.stdout.write(f"HERMES_MODE    = {settings.HERMES_MODE}")
        self.stdout.write(f"HERMES_API_URL = {url or '(trống)'}")
        self.stdout.write(f"HERMES_MODEL   = {settings.HERMES_MODEL}")
        self.stdout.write(f"HERMES_API_KEY = {'(đã đặt)' if settings.HERMES_API_KEY else '(trống)'}")
        if not url:
            raise CommandError("Chưa đặt HERMES_API_URL trong .env — ứng dụng đang dùng phân tích cục bộ.")
        if "://localhost" in url or "://127.0.0.1" in url:
            self.stdout.write(self.style.WARNING(
                "Lưu ý: trong container, localhost là chính container. "
                "Hermes chạy trên server thì dùng http://host.docker.internal:<cổng>/..."
            ))

        bat_dau = time.monotonic()
        kq, loi = _goi_hermes_http('Trả về đúng JSON sau, không thêm gì: {"ok": true}')
        giay = time.monotonic() - bat_dau
        if loi:
            raise CommandError(f"{loi} (sau {giay:.1f} giây)")
        self.stdout.write(self.style.SUCCESS(f"Kết nối Hermes thành công sau {giay:.1f} giây. Phản hồi: {kq}"))
