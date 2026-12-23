import re
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


def _normalizar_cnpj(valor: str) -> str:
    return re.sub(r"\D", "", valor or "")


def _normalizar_chave_nfe(valor: str) -> str:
    return re.sub(r"\D", "", valor or "")


class Pedido(models.Model):
    STATUS_CRIADO = "Criado"
    STATUS_EM_ANALISE = "Em análise"
    STATUS_APROVADO = "Aprovado"
    STATUS_EM_PRODUCAO = "Em produção"
    STATUS_FATURADO = "Faturado"
    STATUS_EM_ROTA = "Em rota"
    STATUS_ENTREGUE = "Entregue"
    STATUS_CANCELADO = "Cancelado"

    STATUS_CHOICES = [
        (STATUS_CRIADO, "Criado"),
        (STATUS_EM_ANALISE, "Em análise"),
        (STATUS_APROVADO, "Aprovado"),
        (STATUS_EM_PRODUCAO, "Em produção"),
        (STATUS_FATURADO, "Faturado"),
        (STATUS_EM_ROTA, "Em rota"),
        (STATUS_ENTREGUE, "Entregue"),
        (STATUS_CANCELADO, "Cancelado"),
    ]

    numero = models.CharField(max_length=32, unique=True)
    parceiro_cnpj = models.CharField(max_length=18, db_index=True)
    loja_nome = models.CharField(max_length=150, blank=True, default="")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_CRIADO)
    chave_nf = models.CharField(
        "Chave da NF-e",
        max_length=44,
        blank=True,
        default="",
        db_index=True,
        help_text="Chave de acesso da NF-e com 44 dígitos (obrigatória ao faturar).",
    )
    total_congelado = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )
    obs = models.TextField(blank=True, default="")
    estoque_incorporado_em = models.DateTimeField(null=True, blank=True)

    dia_criacao = models.DateField(default=timezone.localdate, db_index=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-criado_em"]

    def clean(self):
        super().clean()
        chave = _normalizar_chave_nfe(self.chave_nf)
        if chave and len(chave) != 44:
            raise ValidationError({"chave_nf": "A chave da NF-e deve conter exatamente 44 dígitos."})

        if self.status == self.STATUS_FATURADO and not chave:
            raise ValidationError(
                {"chave_nf": "Informe a chave da NF-e (44 dígitos) para marcar o pedido como Faturado."}
            )

    def save(self, *args, **kwargs):
        self.parceiro_cnpj = _normalizar_cnpj(self.parceiro_cnpj)
        self.chave_nf = _normalizar_chave_nfe(self.chave_nf)
        if not self.status:
            self.status = self.STATUS_CRIADO
        if not self.dia_criacao:
            self.dia_criacao = timezone.localdate()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.numero} - {self.parceiro_cnpj} ({self.status})"


class ItemPedido(models.Model):
    pedido = models.ForeignKey(Pedido, related_name="itens", on_delete=models.CASCADE)
    produto_id = models.IntegerField(null=True, blank=True)
    codigo = models.CharField(max_length=50)
    descricao = models.CharField(max_length=255)
    quantidade = models.PositiveIntegerField(default=1)
    preco_congelado = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )
    subtotal = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )

    def save(self, *args, **kwargs):
        self.subtotal = Decimal(self.quantidade) * self.preco_congelado
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.codigo} x{self.quantidade}"