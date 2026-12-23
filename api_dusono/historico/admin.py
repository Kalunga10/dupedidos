from django.contrib import admin
from .models import HistoricoEvento


@admin.register(HistoricoEvento)
class HistoricoEventoAdmin(admin.ModelAdmin):
    list_display = (
        "criado_em",
        "acao",
        "status",
        "codigo_http",
        "parceiro",
        "usuario_informado",
        "ip_origem",
    )
    list_filter = ("status", "origem", "acao", "codigo_http")
    search_fields = ("usuario_informado", "mensagem", "caminho", "ip_origem")
    readonly_fields = [f.name for f in HistoricoEvento._meta.fields]