from django.contrib import admin
from .models import Produto


@admin.register(Produto)
class ProdutoAdmin(admin.ModelAdmin):
    list_display = (
        "codigo",
        "nome",
        "categoria",
        "preco_unitario",
        "estoque",
        "ativo",
        "atualizado_por",
        "atualizado_em",
    )
    list_filter = ("ativo", "categoria")
    search_fields = ("codigo", "nome", "categoria", "descricao", "atualizado_por")
    list_editable = ("preco_unitario", "estoque", "ativo")
    readonly_fields = ("criado_em", "atualizado_em")
    ordering = ("nome",)

    def save_model(self, request, obj, form, change):
        obj.atualizado_por = request.user.get_username() or "admin"
        super().save_model(request, obj, form, change)
