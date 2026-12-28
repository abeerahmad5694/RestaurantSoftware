"""URLs for the mobile (Android) app publishing endpoints, mounted at /mobile/."""

from django.urls import path

from apps.configuration.views import mobile_app

urlpatterns = [
    path('app/info/', mobile_app.app_info, name='mobile_app_info'),
    path('app/download/', mobile_app.app_download, name='mobile_app_download'),
    path('app/ping/', mobile_app.app_ping, name='mobile_app_ping'),
]
