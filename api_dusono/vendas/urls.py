from django.urls import path
from .views import VendasDiariasView

app_name = "vendas"

urlpatterns = [
    path("vendas-diarias", VendasDiariasView.as_view(), name="vendas-diarias"),
    path("vendas-diarias/", VendasDiariasView.as_view(), name="vendas-diarias-slash"),
]