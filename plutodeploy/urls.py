from django.contrib import admin
from django.urls import path
from django.conf import settings
from django.conf.urls.static import static
from dashboard.views import (
    dashboard,
    build_page,
    build_job_status,
    get_versions_ajax,
    build_job_page,
    get_remote_versions_ajax,
    firmware_page,
    firmware_job_page,
    firmware_job_status,
    firmware_confirm_stabilized,
    firmware_retry_verify,
    firmware_retry_eject,
    firmware_open_info_html,

)

urlpatterns = [

    path(
        "",
        dashboard,
        name="dashboard"
    ),


    path("build/", build_page, name="build_page"),
    path("build/<uuid:job_id>/", build_job_page, name="build_job_status_page"),
    path("build/<uuid:job_id>/status/", build_job_status, name="build_job_status_api"),
    path("build/versions/", get_versions_ajax, name="build_get_versions"),
    path("build/remote-versions/", get_remote_versions_ajax, name="build_get_remote_versions"),


    path("firmware/", firmware_page, name="firmware_page"),
    path("firmware/<int:job_id>/", firmware_job_page, name="firmware_job_status_page"),
    path("firmware/<int:job_id>/status/", firmware_job_status, name="firmware_job_status"),
    path("firmware/<int:job_id>/confirm-stabilized/", firmware_confirm_stabilized, name="firmware_confirm_stabilized"),
    path("firmware/<int:job_id>/retry-verify/", firmware_retry_verify, name="firmware_retry_verify"),
    
    path("firmware/<int:job_id>/retry-eject/", firmware_retry_eject, name="firmware_retry_eject"),
    path("firmware/<int:job_id>/open-info-html/", firmware_open_info_html, name="firmware_open_info_html"),



]

if settings.DEBUG:

    urlpatterns += static(

        settings.MEDIA_URL,

        document_root=settings.MEDIA_ROOT

    )