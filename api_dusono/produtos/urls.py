from django.conf import settings
from django.conf.urls.static import static
from django.urls import path
from .views import produto_detail_view, produtos_collection_view

urlpatterns = [
    path("produtos", produtos_collection_view, name="produtos-colecao"),
    path("produtos/<int:produto_id>", produto_detail_view, name="produto-detalhe"),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)