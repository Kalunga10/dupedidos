from django.core.validators import MinValueValidator
from django.db import models


class VendaDiaria(models.Model):
    parceiro = models.ForeignKey(
        "contas.Parceiro",
        on_delete=models.CASCADE,
        related_name="vendas_diarias",
        verbose_name="Parceiro / Loja",
    )
    data = models.DateField("Data")
    valor = models.DecimalField(
        "Valor total",
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    quantidade = models.PositiveIntegerField("Qtd. vendas", default=1)
    observacao = models.CharField("Observação", max_length=255, blank=True, default="")
    criado_em = models.DateTimeField("Criado em", auto_now_add=True)
    atualizado_em = models.DateTimeField("Atualizado em", auto_now=True)

    class Meta:
        verbose_name = "Venda diária"
        verbose_name_plural = "Vendas diárias"
        ordering = ["-data", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["parceiro", "data"],
                name="uniq_venda_diaria_parceiro_data",
            )
        ]

    def __str__(self) -> str:
        return f"{self.parceiro} - {self.data:%d/%m/%Y} - R$ {self.valor}"