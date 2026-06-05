from django.contrib import admin
from django.urls import path
from django.conf import settings
from django.conf.urls.static import static
from dashboard.views import dashboard, upload_firmware
from dashboard.views import (
    dashboard,
    upload_firmware,
    firmware_repository
)
from dashboard.views import deploy_selected_firmware
from dashboard.views import deployment_logs

urlpatterns = [
    path("", dashboard),

    path("upload/", upload_firmware),

    path(
    "firmwares/",
    firmware_repository,
    name="firmware_repository"),

    path(
    "deploy/<int:firmware_id>/",
    deploy_selected_firmware,
    name="deploy_firmware"),

    path(
    "logs/",
    deployment_logs,
    name="deployment_logs"
),
]

if settings.DEBUG:
    urlpatterns += static(
        settings.MEDIA_URL,
        document_root=settings.MEDIA_ROOT
    )