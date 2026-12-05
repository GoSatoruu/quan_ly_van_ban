"""Sao lưu:
- CSDL SQLite: chụp bản sao an toàn khi đang chạy, giữ N bản gần nhất (db/db-YYYYmmdd-HHMMSS.sqlite3).
- Tệp văn bản: sao chép tăng dần sang files/ (tệp được đặt tên ngẫu nhiên và không bị sửa,
  nên chỉ chép tệp mới — không nén lại toàn bộ mỗi ngày).
"""

import shutil
import sqlite3
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone


class Command(BaseCommand):
    help = "Sao lưu CSDL + tệp vào BACKUP_DIR (hoặc --dich), giữ lại N bản CSDL gần nhất."

    def add_arguments(self, parser):
        parser.add_argument("--dich", default=str(settings.BACKUP_DIR))
        parser.add_argument("--giu", type=int, default=30, help="Số bản CSDL giữ lại (mặc định 30)")

    def handle(self, *args, **opts):
        dich = Path(opts["dich"])
        (dich / "db").mkdir(parents=True, exist_ok=True)
        ts = timezone.localtime().strftime("%Y%m%d-%H%M%S")

        db_src = Path(settings.DATABASES["default"]["NAME"])
        db_dst = dich / "db" / f"db-{ts}.sqlite3"
        src = sqlite3.connect(db_src)
        dst = sqlite3.connect(db_dst)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()

        if opts["giu"] > 0:
            for f in sorted((dich / "db").glob("db-*.sqlite3"))[: -opts["giu"]]:
                f.unlink()

        media = Path(settings.MEDIA_ROOT)
        moi = 0
        if media.exists():
            for f in media.rglob("*"):
                if not f.is_file():
                    continue
                dst_f = dich / "files" / f.relative_to(media)
                if dst_f.exists() and dst_f.stat().st_size == f.stat().st_size:
                    continue
                dst_f.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, dst_f)
                moi += 1

        self.stdout.write(self.style.SUCCESS(f"Đã sao lưu CSDL {db_dst.name}; chép {moi} tệp mới vào {dich / 'files'}"))
