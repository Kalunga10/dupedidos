from django.contrib import admin
from .models import Produto, TipoProduto


@admin.register(TipoProduto)
class TipoProdutoAdmin(admin.ModelAdmin):
    list_display = (
        "nome",
        "ativo",
        "atualizado_por",
        "atualizado_em",
    )
    list_filter = ("ativo",)
    search_fields = ("nome", "atualizado_por")
    list_editable = ("ativo",)
    readonly_fields = ("criado_em", "atualizado_em")
    ordering = ("nome",)

    def save_model(self, request, obj, form, change):
        obj.atualizado_por = request.user.get_username() or "admin"
        super().save_model(request, obj, form, change)


@admin.register(Produto)
class ProdutoAdmin(admin.ModelAdmin):
    list_display = (
        "codigo",
        "nome",
        "tipo",
        "categoria",
        "preco_unitario",
        "estoque",
        "ativo",
        "atualizado_por",
        "atualizado_em",
    )
    list_filter = ("ativo", "categoria", "tipo")
    search_fields = ("codigo", "nome", "tipo__nome", "categoria", "descricao", "atualizado_por")
    list_editable = ("tipo", "preco_unitario", "estoque", "ativo")
    readonly_fields = ("criado_em", "atualizado_em")
    ordering = ("nome",)

    def save_model(self, request, obj, form, change):
        obj.atualizado_por = request.user.get_username() or "admin"
        super().save_model(request, obj, form, change)