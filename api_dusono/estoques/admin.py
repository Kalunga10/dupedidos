from django.contrib import admin
from .models import AcertoEstoque, ItemAcertoEstoque


class ItemAcertoEstoqueInline(admin.TabularInline):
    model = ItemAcertoEstoque
    extra = 0
    readonly_fields = ("qtd_vendida", "valor_acerto")


@admin.register(AcertoEstoque)
class AcertoEstoqueAdmin(admin.ModelAdmin):
    list_display = (
        "parceiro_cnpj",
        "periodo",
        "status",
        "total_acerto",
        "fechado_em",
        "atualizado_em",
    )
    list_filter = ("status", "periodo")
    search_fields = ("parceiro_cnpj", "periodo")
    inlines = [ItemAcertoEstoqueInline]