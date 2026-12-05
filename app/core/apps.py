from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "core"
    verbose_name = "Văn bản & nhiệm vụ"

    def ready(self):
        from . import dang_nhap  # noqa: F401  (đăng ký tín hiệu đếm lần đăng nhập sai)
