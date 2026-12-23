from django.contrib import admin
from django.urls import path
from contas.views import login_view

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/login", login_view),
]