from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from contas.views import (
    login_view,
    parceiro_detail_view,
    parceiros_collection_view,
    parceiro_item_view,
    trocar_senha_view,
    rotacionar_api_key_view,
)

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/login", login_view),
    path("api/v1/parceiro", parceiro_detail_view),
    path("api/v1/parceiros", parceiros_collection_view),
    path("api/v1/parceiros/<int:parceiro_id>/", parceiro_item_view),
    path("api/v1/perfil/trocar-senha", trocar_senha_view),
    path("api/v1/perfil/rotacionar-api-key", rotacionar_api_key_view),
    path("api/v1/", include("produtos.urls")),
    path("api/v1/", include("pedidos.urls")),
    path("api/v1/estoques/", include("estoques.urls")),
    path("api/v1/", include("vendas.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)