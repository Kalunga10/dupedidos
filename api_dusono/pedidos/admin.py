from django.contrib import admin

from .models import ItemPedido, Pedido


class ItemPedidoInline(admin.TabularInline):
    model = ItemPedido
    extra = 0
    readonly_fields = ("subtotal",)


@admin.register(Pedido)
class PedidoAdmin(admin.ModelAdmin):
    list_display = (
        "numero",
        "parceiro_cnpj",
        "loja_nome",
        "status",
        "total_congelado",
        "dia_criacao",
        "criado_em",
    )
    list_filter = ("status", "dia_criacao")
    search_fields = ("numero", "parceiro_cnpj", "loja_nome", "obs")
    readonly_fields = ("criado_em", "atualizado_em")
    date_hierarchy = "dia_criacao"
    inlines = [ItemPedidoInline]

    def save_model(self, request, obj, form, change):
        if not change:
            obj.status = Pedido.STATUS_CRIADO
        super().save_model(request, obj, form, change)