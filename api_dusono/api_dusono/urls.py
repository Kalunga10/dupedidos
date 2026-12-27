from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from contas.views import (
    admin_parceiro_api_key_acao_view,
    admin_parceiro_api_keys_view,
    admin_parceiro_definir_senha_view,
    login_view,
    parceiro_detail_view,
    parceiro_item_view,
    parceiros_collection_view,
    rotacionar_api_key_view,
    trocar_senha_view,
)

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/login", login_view),
    path("api/v1/parceiro", parceiro_detail_view),
    path("api/v1/parceiros", parceiros_collection_view),
    path("api/v1/parceiros/<int:parceiro_id>/", parceiro_item_view),
    path("api/v1/parceiros/<int:parceiro_id>/senha/", admin_parceiro_definir_senha_view),
    path("api/v1/parceiros/<int:parceiro_id>/api-key/", admin_parceiro_api_keys_view),
    path("api/v1/parceiros/<int:parceiro_id>/api-key/<str:acao>/", admin_parceiro_api_key_acao_view),
    path("api/v1/parceiros/<int:parceiro_id>/api-keys/", admin_parceiro_api_keys_view),
    path("api/v1/perfil/trocar-senha", trocar_senha_view),
    path("api/v1/perfil/rotacionar-api-key", rotacionar_api_key_view),
    path("api/v1/", include("produtos.urls")),
    path("api/v1/", include("pedidos.urls")),
    path("api/v1/estoques/", include("estoques.urls")),
    path("api/v1/", include("vendas.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)