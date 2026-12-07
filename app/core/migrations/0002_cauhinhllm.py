# Generated manually to match CauHinhLLM model in core.models

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="CauHinhLLM",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("kich_hoat", models.BooleanField(default=False, verbose_name="Bật cấu hình trực tiếp trên web")),
                (
                    "che_do",
                    models.CharField(
                        choices=[
                            ("auto", "Tự động (API trực tiếp → Hermes → Cục bộ)"),
                            ("api", "Chỉ dùng API LLM nhúng trực tiếp"),
                            ("hermes", "Dùng Hermes Agent (.env)"),
                            ("heuristic", "Chỉ phân tích quy tắc cục bộ"),
                        ],
                        default="auto",
                        max_length=20,
                        verbose_name="Chế độ chạy",
                    ),
                ),
                (
                    "nha_cung_cap",
                    models.CharField(
                        choices=[
                            ("gemini", "Google Gemini API"),
                            ("openai", "OpenAI API"),
                            ("anthropic", "Anthropic Claude API"),
                            ("openrouter", "OpenRouter"),
                            ("deepseek", "DeepSeek API"),
                            ("groq", "Groq Cloud"),
                            ("custom", "Tuỳ chỉnh (OpenAI-compatible / Ollama / vLLM)"),
                        ],
                        default="gemini",
                        max_length=30,
                        verbose_name="Nhà cung cấp",
                    ),
                ),
                (
                    "api_url",
                    models.CharField(
                        blank=True,
                        help_text="Để trống để dùng URL mặc định của nhà cung cấp; bắt buộc khi chọn Tuỳ chỉnh.",
                        max_length=500,
                        verbose_name="Địa chỉ API (Endpoint)",
                    ),
                ),
                ("api_key_ma_hoa", models.TextField(blank=True, editable=False, verbose_name="Khoá API (đã mã hoá)")),
                ("model", models.CharField(blank=True, default="gemini-2.5-flash", max_length=150, verbose_name="Tên model")),
                ("timeout", models.PositiveSmallIntegerField(default=60, verbose_name="Thời gian chờ (giây)")),
                ("nhiet_do", models.FloatField(default=0.1, verbose_name="Temperature (0.0 – 1.0)")),
                (
                    "chi_dan_them",
                    models.TextField(
                        blank=True,
                        help_text="Ví dụ: quy ước viết tắt phòng ban, định dạng số ký hiệu hoặc tiêu chí đầu ra riêng.",
                        verbose_name="Chỉ dẫn nghiệp vụ bổ sung cho cơ quan",
                    ),
                ),
                ("cap_nhat_luc", models.DateTimeField(auto_now=True)),
                (
                    "nguoi_cap_nhat",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "verbose_name": "Cấu hình AI / LLM",
                "verbose_name_plural": "Cấu hình AI / LLM",
            },
        ),
    ]
