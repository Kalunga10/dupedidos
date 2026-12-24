from django.contrib import admin
from .models import VendaDiaria


@admin.register(VendaDiaria)
class VendaDiariaAdmin(admin.ModelAdmin):
    list_display = ("data", "parceiro", "quantidade", "valor", "observacao", "atualizado_em")
    list_filter = ("parceiro", "data")
    search_fields = ("parceiro__nome", "observacao")
    date_hierarchy = "data"
    ordering = ("-data", "-id")