import re
from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from pedidos.models import Pedido
from .models import AcertoEstoque, ItemAcertoEstoque


def _normalizar_cnpj(cnpj: str) -> str:
    return re.sub(r"\D", "", cnpj or "")


def periodo_atual() -> str:
    return timezone.localdate().strftime("%m/%Y")


@transaction.atomic
def obter_ou_criar_acerto(parceiro_cnpj: str, periodo: str | None = None) -> AcertoEstoque:
    cnpj_limpo = _normalizar_cnpj(parceiro_cnpj)
    periodo_alvo = (periodo or periodo_atual()).strip()
    acerto, _ = AcertoEstoque.objects.get_or_create(
        parceiro_cnpj=cnpj_limpo,
        periodo=periodo_alvo,
        defaults={"status": "Aberto", "total_acerto": Decimal("0.00")},
    )
    return acerto


@transaction.atomic
def incorporar_pedido_entregue(pedido: Pedido, periodo: str | None = None):
    """
    Só incorpora ao saldo do parceiro se o pedido estiver 'Entregue'
    e ainda não tiver sido contabilizado no estoque.
    """
    pedido_locked = Pedido.objects.select_for_update().get(pk=pedido.pk)

    if pedido_locked.status != Pedido.STATUS_ENTREGUE:
        return None

    if getattr(pedido_locked, "estoque_incorporado_em", None) is not None:
        return None

    periodo_alvo = (periodo or periodo_atual()).strip()
    acerto = obter_ou_criar_acerto(pedido_locked.parceiro_cnpj, periodo_alvo)

    itens = list(pedido_locked.itens.all())
    for item in itens:
        codigo = (item.codigo or "").strip().upper()
        if not codigo:
            continue

        preco = Decimal(str(item.preco_congelado or "0.00"))
        qtd = max(0, int(item.quantidade or 0))
        if qtd == 0:
            continue

        linha, created = ItemAcertoEstoque.objects.get_or_create(
            acerto=acerto,
            codigo=codigo,
            defaults={
                "descricao": item.descricao or codigo,
                "qtd_pedida": qtd,
                "qtd_contada": 0,
                "preco_acerto": preco,
            },
        )
        if not created:
            linha.qtd_pedida += qtd
            if preco > 0:
                linha.preco_acerto = preco
            if item.descricao:
                linha.descricao = item.descricao
            linha.save(update_fields=["qtd_pedida", "preco_acerto", "descricao"])

    if hasattr(acerto, "recalcular_totais"):
        acerto.recalcular_totais()

    if hasattr(pedido_locked, "estoque_incorporado_em"):
        pedido_locked.estoque_incorporado_em = timezone.now()
        update_fields = ["estoque_incorporado_em"]
        if hasattr(pedido_locked, "atualizado_em"):
            update_fields.append("atualizado_em")
        pedido_locked.save(update_fields=update_fields)

    return acerto