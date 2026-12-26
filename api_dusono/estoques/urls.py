from django.urls import path
from .views import (
    AcertoAtualizarPrecosView,
    AcertoContagemView,
    AcertoDetalheView,
    AcertoFecharView,
)

app_name = "estoques"

urlpatterns = [
    path("acerto/", AcertoDetalheView.as_view(), name="acerto-detalhe"),
    path("acerto/contagem/", AcertoContagemView.as_view(), name="acerto-contagem"),
    path("acerto/precos-do-dia/", AcertoAtualizarPrecosView.as_view(), name="acerto-precos-do-dia"),
    path("acerto/fechar/", AcertoFecharView.as_view(), name="acerto-fechar"),
]