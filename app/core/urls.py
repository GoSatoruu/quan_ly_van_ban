from django.urls import path

from . import views

urlpatterns = [
    path("", views.nhiem_vu_list, name="nv_list"),
    path("healthz", views.healthz, name="healthz"),
    path("nv/moi/", views.nhiem_vu_tao, name="nv_tao"),
    path("nv/trich-xuat-ai/", views.nhiem_vu_trich_xuat_ai, name="nv_trich_xuat_ai"),
    path("nv/<int:pk>/chi-tiet/", views.nhiem_vu_chi_tiet, name="nv_chi_tiet"),
    path("nv/<int:pk>/sua/", views.nhiem_vu_sua, name="nv_sua"),
    path("nv/<int:pk>/hanh-dong/", views.nhiem_vu_hanh_dong, name="nv_hanh_dong"),
    path("van-ban/", views.van_ban_list, name="vb_list"),
    path("van-ban/moi/", views.van_ban_tao, name="vb_tao"),
    path("van-ban/<int:pk>/chi-tiet/", views.van_ban_chi_tiet, name="vb_chi_tiet"),
    path("van-ban/<int:pk>/sua/", views.van_ban_sua, name="vb_sua"),
    path("van-ban/<int:pk>/xem/", views.van_ban_xem, name="vb_xem"),
    path("van-ban/<int:pk>/tai/", views.van_ban_tai, name="vb_tai"),
    path("can-bo/", views.can_bo_list, name="cb_list"),
    path("can-bo/moi/", views.can_bo_sua, name="cb_tao"),
    path("can-bo/<int:pk>/sua/", views.can_bo_sua, name="cb_sua"),
]
