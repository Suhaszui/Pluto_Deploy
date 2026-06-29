from django.contrib import admin
from django.urls import path
from django.conf import settings
from django.conf.urls.static import static

from dashboard.views import (
    dashboard,
    build_page
)

urlpatterns = [

    path(
        "",
        dashboard,
        name="dashboard"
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