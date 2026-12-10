"""Kiểm tra kết nối GitHub API để tự động tạo Issue khi ứng dụng gặp lỗi.

Chạy trên server:  bash deploy/manage.sh kiem_tra_github
"""

from django.core.management.base import BaseCommand, CommandError

from core.github_issues import kiem_tra_ket_noi_github, lay_cau_hinh_github


class Command(BaseCommand):
    help = "Kiểm tra token, repository và quyền tạo GitHub Issue tự động khi có lỗi."

    def add_arguments(self, parser):
        parser.add_argument(
            "--tao-thu",
            action="store_true",
            help="Tạo (hoặc comment) một issue kiểm tra trên repository đích.",
        )

    def handle(self, *args, **opts):
        cfg = lay_cau_hinh_github()
        self.stdout.write(f"GITHUB_ISSUE_ENABLED = {'1' if cfg['enabled'] else '0'}")
        self.stdout.write(f"GITHUB_ISSUE_REPO    = {cfg['repo'] or '(trống)'}")
        self.stdout.write(f"GITHUB_ISSUE_TOKEN   = {'(đã đặt)' if cfg['token'] else '(trống)'}")
        self.stdout.write(f"GITHUB_ISSUE_LABELS  = {', '.join(cfg['labels']) or '(không)'}")

        kq = kiem_tra_ket_noi_github(tao_thu=opts["tao_thu"])
        if not kq.get("ok"):
            raise CommandError(kq.get("error") or "Kiểm tra GitHub thất bại.")

        che_do = "private" if kq.get("private") else "public"
        self.stdout.write(self.style.SUCCESS(f"Kết nối repository {kq['repo']} ({che_do}) thành công."))
        if not kq.get("private"):
            self.stdout.write(
                self.style.WARNING(
                    "Lưu ý: Repository đang là public — cân nhắc chuyển sang private hoặc dùng repo lỗi riêng."
                )
            )
        if not kq.get("enabled"):
            self.stdout.write(
                self.style.WARNING("Đang tắt GITHUB_ISSUE_ENABLED=0; bật =1 trong .env để tự động đẩy lỗi.")
            )
        issue = kq.get("issue")
        if issue:
            self.stdout.write(
                self.style.SUCCESS(
                    f"Đã kiểm tra issue ({issue['action']} #{issue['number']}): {issue.get('url')}"
                )
            )
