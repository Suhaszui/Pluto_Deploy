from django.contrib import admin
from django.urls import path
from django.conf import settings
from django.conf.urls.static import static

from dashboard.views import (
    dashboard,
    upload_firmware,
    firmware_repository,
    deploy_selected_firmware,
    deployment_logs,
    build_page
)

urlpatterns = [

    path(
        "",
        dashboard,
        name="dashboard"
    ),

    path(
        "upload/",
        upload_firmware,
        name="upload_firmware"
    ),

    path(
        "firmwares/",
        firmware_repository,
        name="firmware_repository"
    ),

    path(
        "deploy/<int:firmware_id>/",
        deploy_selected_firmware,
        name="deploy_firmware"
    ),

    path(
        "logs/",
        deployment_logs,
        name="deployment_logs"
    ),

    path(
        "build/",
        build_page,
        name="build_page"
    ),

]

if settings.DEBUG:

    urlpatterns += static(

        settings.MEDIA_URL,

        document_root=settings.MEDIA_ROOT

    )