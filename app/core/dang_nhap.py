"""Giới hạn số lần đăng nhập sai (áp dụng cho cả trang đăng nhập và trang Quản trị).

- Cùng tài khoản + cùng IP: sai SAI_TOI_DA_TK lần trong THOI_GIAN_KHOA giây → tạm khoá.
- Cùng IP (thử nhiều tài khoản): sai SAI_TOI_DA_IP lần → tạm khoá IP đó.
Bộ đếm lưu trong cache dùng chung giữa các tiến trình gunicorn (xem CACHES trong settings).
"""

from django.conf import settings
from django.contrib.auth import forms as auth_forms
from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.dispatch import receiver

SAI_TOI_DA_TK = getattr(settings, "DANG_NHAP_SAI_TOI_DA", 5)
SAI_TOI_DA_IP = getattr(settings, "DANG_NHAP_SAI_TOI_DA_IP", 30)
THOI_GIAN_KHOA = getattr(settings, "DANG_NHAP_THOI_GIAN_KHOA", 15 * 60)
THONG_BAO_KHOA = f"Đăng nhập sai quá nhiều lần. Vui lòng thử lại sau {THOI_GIAN_KHOA // 60} phút."


def dia_chi_ip(request):
    if request is None:
        return "-"
    # Chạy sau Cloudflare Tunnel: IP thật của người dùng nằm trong CF-Connecting-IP.
    return request.META.get("HTTP_CF_CONNECTING_IP") or request.META.get("REMOTE_ADDR") or "-"


def _khoa(request, username):
    ip = dia_chi_ip(request)
    ten = (username or "").strip().lower()
    gen = cache.get(f"dn-gen:{ten}", 0) if ten else 0
    return f"dn-sai:tk:{gen}:{ip}:{ten}", f"dn-sai:ip:{ip}"


def bi_khoa(request, username):
    k_tk, k_ip = _khoa(request, username)
    return cache.get(k_tk, 0) >= SAI_TOI_DA_TK or cache.get(k_ip, 0) >= SAI_TOI_DA_IP


def dang_bi_khoa_tai_khoan(username):
    ten = (username or "").strip().lower()
    return bool(ten and cache.get(f"dn-bi-khoa:{ten}"))


def xoa_khoa_dang_nhap(username):
    ten = (username or "").strip().lower()
    if not ten:
        return
    cache.set(f"dn-gen:{ten}", cache.get(f"dn-gen:{ten}", 0) + 1, 86400 * 30)
    cache.delete(f"dn-bi-khoa:{ten}")


def _tang(key):
    so = cache.get(key, 0) + 1
    cache.set(key, so, THOI_GIAN_KHOA)
    return so


@receiver(user_login_failed)
def _ghi_sai(sender, credentials, request=None, **kwargs):
    username = credentials.get("username", "")
    if bi_khoa(request, username):
        return  # đang khoá: không gia hạn thêm
    k_tk, k_ip = _khoa(request, username)
    so_tk = _tang(k_tk)
    _tang(k_ip)
    ten = (username or "").strip().lower()
    if ten and so_tk >= SAI_TOI_DA_TK:
        cache.set(f"dn-bi-khoa:{ten}", True, THOI_GIAN_KHOA)


@receiver(user_logged_in)
def _xoa_dem(sender, request, user, **kwargs):
    ten = user.get_username().strip().lower()
    cache.delete(_khoa(request, ten)[0])
    cache.delete(f"dn-bi-khoa:{ten}")


class GioiHanDangNhapBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is not None and bi_khoa(request, username):
            raise PermissionDenied(THONG_BAO_KHOA)
        return super().authenticate(request, username=username, password=password, **kwargs)


class DangNhapForm(auth_forms.AuthenticationForm):
    def clean(self):
        if bi_khoa(self.request, self.cleaned_data.get("username")):
            raise ValidationError(THONG_BAO_KHOA, code="bi_khoa")
        return super().clean()
