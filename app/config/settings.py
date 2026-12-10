import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent

# Vị trí lưu trữ — chọn qua biến môi trường (trên server: DB_PATH / FILES_PATH / BACKUP_PATH trong .env;
# DATA_DIR / FILES_DIR / BACKUP_DIR là tên thay thế).
DATA_DIR = Path(os.environ.get("DATA_DIR") or os.environ.get("DB_PATH") or BASE_DIR.parent / "data")  # CSDL SQLite
FILES_DIR = Path(os.environ.get("FILES_DIR") or os.environ.get("FILES_PATH") or DATA_DIR / "files")  # tệp văn bản
BACKUP_DIR = Path(os.environ.get("BACKUP_DIR") or os.environ.get("BACKUP_PATH") or DATA_DIR / "backups")  # sao lưu
# Nhật ký lỗi lưu ngay trong thư mục repo (mặc định <repo>/logs, đã có trong .gitignore).
LOG_DIR = Path(os.environ.get("LOG_DIR") or BASE_DIR.parent / "logs")
for _d in (DATA_DIR, FILES_DIR):
    _d.mkdir(parents=True, exist_ok=True)


def env_bool(name, default=False):
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


def env_list(name, default=""):
    return [x.strip() for x in os.environ.get(name, default).split(",") if x.strip()]


DEBUG = env_bool("DEBUG", True)
SECRET_KEY = os.environ.get("SECRET_KEY") or ("dev-chi-dung-khi-phat-trien" if DEBUG else "")
if not SECRET_KEY:
    raise ImproperlyConfigured("Thiếu biến môi trường SECRET_KEY.")

ALLOWED_HOSTS = env_list("ALLOWED_HOSTS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "core",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": DATA_DIR / "db.sqlite3",
        "OPTIONS": {
            "init_command": "PRAGMA journal_mode=WAL;",
            "transaction_mode": "IMMEDIATE",
        },
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]

LANGUAGE_CODE = "vi"
TIME_ZONE = "Asia/Ho_Chi_Minh"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

# Tệp văn bản: lưu trên đĩa, KHÔNG phục vụ công khai; tải qua view có kiểm tra đăng nhập.
MEDIA_ROOT = FILES_DIR
MEDIA_URL = "/khong-phuc-vu-truc-tiep/"
FILE_UPLOAD_MAX_MB = 25
FILE_UPLOAD_EXTS = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".odt", ".ods", ".png", ".jpg", ".jpeg", ".zip"}
DATA_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024

# Hermes Agent chạy trên chính server, ứng dụng gọi trực tiếp qua lệnh CLI (không qua API/HTTP).
# HERMES_MODE: auto (có lệnh hermes thì dùng, không thì phân tích cục bộ) | cli (bắt buộc dùng Hermes) | heuristic
# HERMES_CLI_CMD: lệnh gọi Hermes; nội dung yêu cầu được thêm vào cuối làm đối số
#   (hoặc thay cho {prompt} nếu lệnh có chứa {prompt}).
HERMES_MODE = os.environ.get("HERMES_MODE", "auto").strip().lower()
if HERMES_MODE in ("http", "api"):  # giá trị cũ của bản dùng API
    HERMES_MODE = "auto"
HERMES_CLI_CMD = os.environ.get("HERMES_CLI_CMD", "hermes chat -q").strip()
HERMES_TIMEOUT = int(os.environ.get("HERMES_TIMEOUT", "120"))

# Tự động đẩy lỗi (ERROR+) lên GitHub Issue ngoài việc lưu logs/loi.log.
GITHUB_ISSUE_ENABLED = env_bool("GITHUB_ISSUE_ENABLED", False)
GITHUB_ISSUE_REPO = os.environ.get("GITHUB_ISSUE_REPO", "GoSatoruu/quan_ly_van_ban").strip()
GITHUB_ISSUE_TOKEN = os.environ.get("GITHUB_ISSUE_TOKEN", "").strip()
GITHUB_ISSUE_LABELS = os.environ.get("GITHUB_ISSUE_LABELS", "auto-error,bug").strip()
GITHUB_ISSUE_COOLDOWN = int(os.environ.get("GITHUB_ISSUE_COOLDOWN", "3600"))
GITHUB_ISSUE_MAX_PER_HOUR = int(os.environ.get("GITHUB_ISSUE_MAX_PER_HOUR", "10"))

# Cache dùng chung giữa các tiến trình gunicorn (lưu bộ đếm đăng nhập sai).
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
        "LOCATION": DATA_DIR / "cache",
    }
}

# Giới hạn đăng nhập sai — xem core/dang_nhap.py
AUTHENTICATION_BACKENDS = ["core.dang_nhap.GioiHanDangNhapBackend"]
DANG_NHAP_SAI_TOI_DA = 5
DANG_NHAP_SAI_TOI_DA_IP = 30
DANG_NHAP_THOI_GIAN_KHOA = 15 * 60

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "login"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Chạy sau Cloudflare Tunnel: HTTPS kết thúc ở Cloudflare, cloudflared gửi X-Forwarded-Proto=https
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = env_bool("SECURE_COOKIES", not DEBUG)
SESSION_COOKIE_AGE = 60 * 60 * 12
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True

def _cau_hinh_logging():
    """Nhật ký: console (WARNING+), tệp xoay vòng trong LOG_DIR và tự đẩy GitHub Issue (ERROR+)."""
    fmt = {"chuan": {"format": "%(asctime)s %(levelname)s [%(name)s] %(message)s"}}
    handlers = {
        "console": {"class": "logging.StreamHandler", "formatter": "chuan", "level": "WARNING"},
        "github_issue": {"class": "core.github_issues.GitHubIssueHandler", "level": "ERROR"},
    }
    ten_handler = ["console", "github_issue"]
    canh_bao_handlers = ["console"]
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        for ten, ten_tep, muc in (("tep_loi", "loi.log", "ERROR"), ("tep_canh_bao", "canh-bao.log", "WARNING")):
            handlers[ten] = {
                "class": "logging.handlers.RotatingFileHandler",
                "filename": str(LOG_DIR / ten_tep),
                "maxBytes": 5 * 1024 * 1024,
                "backupCount": 5,
                "encoding": "utf-8",
                "delay": True,
                "formatter": "chuan",
                "level": muc,
            }
            ten_handler.append(ten)
        canh_bao_handlers.append("tep_canh_bao")
    except OSError:
        pass  # không ghi được tệp (vd. thư mục chỉ đọc): vẫn ghi ra console
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": fmt,
        "handlers": handlers,
        "loggers": {
            # Nhật ký nội bộ khi gửi GitHub Issue thất bại: không lặp lại vào github_issue handler
            "qlvb.github_issues": {"handlers": canh_bao_handlers, "level": "WARNING", "propagate": False},
        },
        # loi.log + github_issue: mọi lỗi (kèm traceback) — 500, ngoại lệ chưa bắt, lỗi gọi Hermes...
        # canh-bao.log: từ WARNING trở lên (cảnh báo gọi LLM/Hermes, cảnh báo của Django...)
        "root": {"handlers": ten_handler, "level": "WARNING"},
    }


LOGGING = _cau_hinh_logging()
