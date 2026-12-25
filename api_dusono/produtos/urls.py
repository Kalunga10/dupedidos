from django.conf import settings
from django.conf.urls.static import static
from django.urls import path
from .views import (
    produto_detail_view,
    produtos_collection_view,
    tipo_produto_detail_view,
    tipos_produto_collection_view,
)

urlpatterns = [
    path("produtos", produtos_collection_view, name="produtos-colecao"),
    path("produtos/<int:produto_id>", produto_detail_view, name="produto-detalhe"),
    path("produtos/tipos", tipos_produto_collection_view, name="tipos-produto-colecao"),
    path("produtos/tipos/<int:tipo_id>", tipo_produto_detail_view, name="tipo-produto-detalhe"),
]

if settings.DEBUG and str(settings.MEDIA_URL).startswith("/"):
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)