from django.urls import path
from .views import AcertoContagemView, AcertoDetalheView, AcertoFecharView

app_name = "estoques"

urlpatterns = [
    path("acerto/", AcertoDetalheView.as_view(), name="acerto-detalhe"),
    path("acerto/contagem/", AcertoContagemView.as_view(), name="acerto-contagem"),
    path("acerto/fechar/", AcertoFecharView.as_view(), name="acerto-fechar"),
]