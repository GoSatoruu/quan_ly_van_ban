"""Kiểm tra ứng dụng có gọi được API LLM nhúng hoặc Hermes Agent theo cấu hình hiện tại hay không.

Chạy trên server:  docker compose exec app python manage.py kiem_tra_hermes
"""

from django.core.management.base import BaseCommand, CommandError

from core.ai_extract import _endpoint_hieu_luc, kiem_tra_ket_noi_llm, lay_cau_hinh_llm_hieu_luc


class Command(BaseCommand):
    help = "Kiểm tra kết nối API LLM nhúng (trong Quản trị) hoặc Hermes Agent (.env)."

    def handle(self, *args, **opts):
        cfg = lay_cau_hinh_llm_hieu_luc()
        url = _endpoint_hieu_luc(cfg)
        self.stdout.write(f"NGUON_CAU_HINH = {cfg['source']}")
        self.stdout.write(f"CHE_DO         = {cfg['mode']}")
        self.stdout.write(f"NHA_CUNG_CAP   = {cfg['provider_label']}")
        self.stdout.write(f"API_URL        = {url or '(trống)'}")
        self.stdout.write(f"MODEL          = {cfg['model']}")
        self.stdout.write(f"API_KEY        = {'(đã đặt)' if cfg['api_key'] else '(trống)'}")

        if cfg["mode"] == "heuristic":
            raise CommandError("Hệ thống đang ở chế độ chỉ phân tích quy tắc cục bộ (heuristic).")
        if not url:
            raise CommandError("Chưa cấu hình API URL hoặc bật cấu hình API LLM trong Quản trị.")

        kq = kiem_tra_ket_noi_llm()
        if kq.get("note"):
            self.stdout.write(self.style.WARNING(kq["note"]))
        if not kq.get("ok"):
            raise CommandError(f"{kq.get('error')} ({kq.get('latency_ms', 0)} ms)")

        self.stdout.write(
            self.style.SUCCESS(
                f"Kết nối {kq['provider']} ({kq['model']}) thành công sau {kq['latency_ms']} ms. "
                f"Phản hồi: {kq.get('response')}"
            )
        )
