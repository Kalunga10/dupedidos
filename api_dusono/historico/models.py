from django.db import models


class HistoricoEvento(models.Model):
    class Origem(models.TextChoices):
        DESKTOP = "desktop", "Desktop (PySide6)"
        API = "api", "API"
        ADMIN = "admin", "Admin"
        SISTEMA = "sistema", "Sistema"

    class Status(models.TextChoices):
        SUCESSO = "sucesso", "Sucesso"
        FALHA = "falha", "Falha"
        NEGADO = "negado", "Negado"

    parceiro = models.ForeignKey(
        "contas.Parceiro",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="historicos",
    )
    api_client = models.ForeignKey(
        "contas.ApiClientKey",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="historicos",
    )
    usuario_informado = models.CharField(max_length=160, blank=True, default="")
    acao = models.CharField(max_length=80, db_index=True)
    recurso = models.CharField(max_length=80, blank=True, default="")
    metodo_http = models.CharField(max_length=10, blank=True, default="")
    caminho = models.CharField(max_length=255, blank=True, default="")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.SUCESSO)
    codigo_http = models.PositiveSmallIntegerField(default=200)
    mensagem = models.CharField(max_length=255, blank=True, default="")
    detalhes = models.JSONField(default=dict, blank=True)
    ip_origem = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=255, blank=True, default="")
    origem = models.CharField(max_length=16, choices=Origem.choices, default=Origem.API)
    criado_em = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-criado_em"]
        verbose_name = "Histórico de Evento"
        verbose_name_plural = "Histórico de Eventos"

    def __str__(self) -> str:
        return f"[{self.criado_em:%Y-%m-%d %H:%M}] {self.acao} ({self.status})"