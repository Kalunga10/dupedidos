from decimal import Decimal
from django.db import models, transaction
from django.utils import timezone


def proximo_periodo(periodo: str) -> str:
    """Recebe MM/AAAA (ex.: '12/2026') e devolve o próximo (ex.: '01/2027')."""
    partes = (periodo or "").strip().split("/")
    if len(partes) != 2:
        raise ValueError(f"Período inválido para virada de saldo: '{periodo}'.")
    mes = int(partes[0])
    ano = int(partes[1])
    if not 1 <= mes <= 12:
        raise ValueError(f"Mês inválido no período: '{periodo}'.")
    if mes == 12:
        return f"01/{ano + 1:04d}"
    return f"{mes + 1:02d}/{ano:04d}"


class AcertoEstoque(models.Model):
    STATUS_ABERTO = "Aberto"
    STATUS_FECHADO = "Fechado"
    STATUS_CONFIRMADO = "Acerto Confirmado"

    STATUS_CHOICES = [
        (STATUS_ABERTO, "Aberto"),
        (STATUS_FECHADO, "Fechado"),
        (STATUS_CONFIRMADO, "Acerto Confirmado"),
        
    ]

    parceiro_cnpj = models.CharField(max_length=14, db_index=True)
    periodo = models.CharField(max_length=7, db_index=True)  # MM/AAAA
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_ABERTO)
    total_acerto = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    fechado_em = models.DateTimeField(null=True, blank=True)
    saldo_virado_em = models.DateTimeField(null=True, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("parceiro_cnpj", "periodo")
        ordering = ["-periodo", "-id"]

    def calcular_total(self) -> Decimal:
        total = Decimal("0.00")
        for item in self.itens.all():
            total += item.valor_acerto
        return total.quantize(Decimal("0.01"))

    def recalcular_totais(self) -> Decimal:
        total = self.calcular_total()
        self.total_acerto = total
        self.save(update_fields=["total_acerto", "atualizado_em"])
        return total

    @transaction.atomic
    def virar_saldo_para_proximo_periodo(
        self,
        usar_contagem: bool = True,
        incluir_zerados: bool = True,
    ) -> "AcertoEstoque":
        """
        Cria/atualiza o AcertoEstoque do próximo período (MM/AAAA) com o saldo
        restante após descontar o que foi vendido/pago no acerto atual.
        """
        prox = proximo_periodo(self.periodo)
        acerto_prox, _ = AcertoEstoque.objects.get_or_create(
            parceiro_cnpj=self.parceiro_cnpj,
            periodo=prox,
            defaults={"status": self.STATUS_ABERTO, "total_acerto": Decimal("0.00")},
        )

        if self.saldo_virado_em is not None:
            return acerto_prox

        for item in self.itens.all():
            if usar_contagem:
                # Contagem física informada = o que sobrou na loja (já descontou o vendido)
                saldo_restante = max(0, int(item.qtd_contada or 0))
            else:
                # Alternativa: retira o vendido do pedido
                saldo_restante = max(0, int(item.qtd_pedida or 0) - item.qtd_vendida)

            if saldo_restante <= 0 and not incluir_zerados:
                continue

            item_prox, created = ItemAcertoEstoque.objects.get_or_create(
                acerto=acerto_prox,
                codigo=item.codigo,
                defaults={
                    "descricao": item.descricao,
                    "qtd_pedida": saldo_restante,
                    "qtd_contada": 0,
                    "preco_acerto": item.preco_acerto,
                },
            )
            if not created:
                item_prox.qtd_pedida += saldo_restante
                if item.preco_acerto > 0:
                    item_prox.preco_acerto = item.preco_acerto
                if item.descricao:
                    item_prox.descricao = item.descricao
                item_prox.save(update_fields=["qtd_pedida", "preco_acerto", "descricao"])

        acerto_prox.recalcular_totais()

        self.saldo_virado_em = timezone.now()
        self.save(update_fields=["saldo_virado_em", "atualizado_em"])
        return acerto_prox

    @transaction.atomic
    def fechar(self, virar_saldo: bool = True):
        self.total_acerto = self.calcular_total()
        self.status = self.STATUS_FECHADO
        self.fechado_em = timezone.now()
        self.save(update_fields=["total_acerto", "status", "fechado_em", "atualizado_em"])

        if virar_saldo:
            return self.virar_saldo_para_proximo_periodo(usar_contagem=True)
        return self

    def __str__(self):
        return f"{self.parceiro_cnpj} - {self.periodo} ({self.status})"


class ItemAcertoEstoque(models.Model):
    acerto = models.ForeignKey(
        AcertoEstoque, on_delete=models.CASCADE, related_name="itens"
    )
    codigo = models.CharField(max_length=64)
    descricao = models.CharField(max_length=255)
    qtd_pedida = models.PositiveIntegerField(default=0)
    qtd_contada = models.PositiveIntegerField(default=0)
    preco_acerto = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))

    class Meta:
        unique_together = ("acerto", "codigo")
        ordering = ["codigo"]

    @property
    def qtd_vendida(self) -> int:
        return max(0, self.qtd_pedida - self.qtd_contada)

    @property
    def valor_acerto(self) -> Decimal:
        return (Decimal(self.qtd_vendida) * self.preco_acerto).quantize(Decimal("0.01"))

    def __str__(self):
        return f"{self.codigo} ({self.qtd_contada}/{self.qtd_pedida})"