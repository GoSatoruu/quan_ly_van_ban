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
    path("van-ban/trich-xuat-ai/", views.van_ban_trich_xuat_ai, name="vb_trich_xuat_ai"),
    path("van-ban/<int:pk>/chi-tiet/", views.van_ban_chi_tiet, name="vb_chi_tiet"),
    path("van-ban/<int:pk>/sua/", views.van_ban_sua, name="vb_sua"),
    path("van-ban/<int:pk>/xem/", views.van_ban_xem, name="vb_xem"),
    path("van-ban/<int:pk>/tai/", views.van_ban_tai, name="vb_tai"),
    path("can-bo/", views.can_bo_list, name="cb_list"),
    path("can-bo/moi/", views.can_bo_sua, name="cb_tao"),
    path("can-bo/<int:pk>/sua/", views.can_bo_sua, name="cb_sua"),
    # Quản trị tích hợp ngay trong màn hình chính
    path("quan-tri/", views.quan_tri_tong_quan, name="qt_tong_quan"),
    path("quan-tri/llm/", views.quan_tri_llm, name="qt_llm"),
    path("quan-tri/llm/kiem-tra/", views.quan_tri_llm_kiem_tra, name="qt_llm_kiem_tra"),
    path("quan-tri/llm/thu-nghiem/", views.quan_tri_llm_thu_nghiem, name="qt_llm_thu_nghiem"),
    path("quan-tri/nguoi-dung/", views.quan_tri_nguoi_dung, name="qt_nguoi_dung"),
    path("quan-tri/nguoi-dung/moi/", views.quan_tri_nguoi_dung_tao, name="qt_nguoi_dung_tao"),
    path("quan-tri/nguoi-dung/<int:pk>/sua/", views.quan_tri_nguoi_dung_sua, name="qt_nguoi_dung_sua"),
    path("quan-tri/nguoi-dung/<int:pk>/hanh-dong/", views.quan_tri_nguoi_dung_hanh_dong, name="qt_nguoi_dung_hd"),
    path("quan-tri/khoi-phuc/", views.quan_tri_khoi_phuc, name="qt_khoi_phuc"),
    path("quan-tri/khoi-phuc/hanh-dong/", views.quan_tri_khoi_phuc_hanh_dong, name="qt_khoi_phuc_hd"),
    path("quan-tri/nhat-ky/", views.quan_tri_nhat_ky, name="qt_nhat_ky"),
    path("quan-tri/sao-luu/", views.quan_tri_sao_luu, name="qt_sao_luu"),
]
