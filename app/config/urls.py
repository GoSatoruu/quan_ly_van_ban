from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from core.dang_nhap import DangNhapForm

admin.site.site_header = "Quản lý văn bản & nhiệm vụ"
admin.site.site_title = "Quản trị"

urlpatterns = [
    path("quan-tri/", admin.site.urls),
    path("tai-khoan/login/", auth_views.LoginView.as_view(authentication_form=DangNhapForm), name="login"),
    path("tai-khoan/", include("django.contrib.auth.urls")),
    path("", include("core.urls")),
]
