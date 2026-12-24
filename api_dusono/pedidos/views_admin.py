from decimal import Decimal, InvalidOperation
import logging
import re
import secrets
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.db import transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from contas.models import ApiClientKey, Parceiro
from estoques.models import AcertoEstoque
from pedidos.models import Pedido

logger = logging.getLogger(__name__)

STATUS_CONSOME_CREDITO = ("Criado", "Em análise", "Em rota", "Entregue", "Faturado")


def _somente_digitos(valor: str) -> str:
    return re.sub(r"\D", "", valor or "")


def _tem_campo(model, nome: str) -> bool:
    return any(f.name == nome for f in model._meta.fields)


def _fmt_brl(valor: Decimal) -> str:
    quant = Decimal(str(valor or "0.00")).quantize(Decimal("0.01"))
    return "R$ " + f"{quant:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _parse_decimal(valor: str) -> Decimal | None:
    limpo = (valor or "").strip().replace("R$", "").replace(" ", "")
    if "," in limpo and "." in limpo:
        limpo = limpo.replace(".", "").replace(",", ".")
    elif "," in limpo:
        limpo = limpo.replace(",", ".")
    try:
        return Decimal(limpo).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None


def _recalcular_credito_cnpj(cnpj: str) -> Decimal:
    cnpj_limpo = _somente_digitos(cnpj)
    if len(cnpj_limpo) != 14:
        return Decimal("0.00")
    soma = (
        Pedido.objects.filter(
            parceiro_cnpj=cnpj_limpo,
            status__in=STATUS_CONSOME_CREDITO,
        ).aggregate(total=Sum("total_congelado"))["total"]
        or Decimal("0.00")
    )
    total = Decimal(str(soma)).quantize(Decimal("0.01"))
    Parceiro.objects.filter(cnpj=cnpj_limpo).update(credito_usado=total)
    return total


def _obter_modelo_produto():
    try:
        from produtos.models import Produto
        return Produto
    except Exception:
        try:
            from pedidos.models import Produto
            return Produto
        except Exception:
            return None


@staff_member_required
def admin_dashboard_view(request):
    aba_ativa = (request.GET.get("aba") or request.POST.get("aba") or "pedidos").strip()
    Produto = _obter_modelo_produto()

    if request.method == "POST":
        acao = (request.POST.get("acao") or "").strip()

        if acao == "faturar_pedido":
            numero = (request.POST.get("numero") or "").strip()
            chave = _somente_digitos(request.POST.get("chave_nf"))
            pedido = get_object_or_404(Pedido, numero=numero)
            if len(chave) != 44:
                messages.error(request, "A chave da NF-e deve conter exatamente 44 dígitos.")
            else:
                pedido.chave_nf = chave
                pedido.status = getattr(Pedido, "STATUS_FATURADO", "Faturado")
                campos = ["chave_nf", "status"]
                if _tem_campo(Pedido, "atualizado_em"):
                    pedido.atualizado_em = timezone.now()
                    campos.append("atualizado_em")
                pedido.save(update_fields=campos)
                _recalcular_credito_cnpj(pedido.parceiro_cnpj)
                messages.success(request, f"Pedido {pedido.numero} faturado.")

        elif acao == "alterar_status_pedido":
            pedido = get_object_or_404(Pedido, pk=request.POST.get("pedido_id"))
            novo_status = (request.POST.get("status") or "").strip()
            status_faturado = getattr(Pedido, "STATUS_FATURADO", "Faturado")
            status_entregue = getattr(Pedido, "STATUS_ENTREGUE", "Entregue")

            if not novo_status:
                messages.error(request, "Informe um status válido.")
            elif novo_status == status_faturado and len(_somente_digitos(pedido.chave_nf)) != 44:
                messages.error(request, "Registre uma chave NF-e de 44 dígitos antes de faturar.")
            else:
                with transaction.atomic():
                    pedido.status = novo_status
                    campos = ["status"]
                    if _tem_campo(Pedido, "atualizado_em"):
                        pedido.atualizado_em = timezone.now()
                        campos.append("atualizado_em")
                    if (
                        novo_status == status_entregue
                        and _tem_campo(Pedido, "estoque_incorporado_em")
                        and not pedido.estoque_incorporado_em
                    ):
                        pedido.estoque_incorporado_em = timezone.now()
                        campos.append("estoque_incorporado_em")
                    pedido.save(update_fields=campos)

                    if novo_status == status_entregue:
                        try:
                            from estoques.services import incorporar_pedido_entregue
                            incorporar_pedido_entregue(pedido)
                        except ImportError:
                            logger.warning("estoques.services.incorporar_pedido_entregue não encontrado.")
                        except ValueError as exc:
                            messages.warning(request, f"Entrega salva, mas estoque avisou: {exc}")

                    _recalcular_credito_cnpj(pedido.parceiro_cnpj)
                messages.success(request, f"Pedido {pedido.numero} atualizado para {novo_status}.")

        elif acao == "salvar_parceiro":
            parceiro = get_object_or_404(Parceiro, pk=request.POST.get("parceiro_id"))
            limite = _parse_decimal(request.POST.get("limite_credito"))
            if limite is None or limite < 0:
                messages.error(request, "Limite de crédito inválido.")
            else:
                parceiro.limite_credito = limite
                parceiro.ativo = request.POST.get("ativo") == "on"
                campos = ["limite_credito", "ativo"]
                if _tem_campo(Parceiro, "atualizado_em"):
                    parceiro.atualizado_em = timezone.now()
                    campos.append("atualizado_em")
                parceiro.save(update_fields=campos)
                _recalcular_credito_cnpj(parceiro.cnpj)
                messages.success(request, f"Parceiro {parceiro.nome_fantasia} atualizado.")

        elif acao == "recalcular_todos_creditos":
            total_parceiros = 0
            for p in Parceiro.objects.all():
                _recalcular_credito_cnpj(p.cnpj)
                total_parceiros += 1
            messages.success(request, f"Crédito recalculado para {total_parceiros} parceiro(s).")

        elif acao == "rotacionar_api_key":
            client = get_object_or_404(ApiClientKey, pk=request.POST.get("client_id"))
            if not hasattr(ApiClientKey, "hash_key"):
                messages.error(request, "ApiClientKey não possui método hash_key.")
            else:
                nova_key = f"ds_live_{secrets.token_urlsafe(24)}"
                client.chave_hash = ApiClientKey.hash_key(nova_key)
                campos = ["chave_hash"]
                for attr in ("prefixo", "prefixo_chave", "key_prefix"):
                    if _tem_campo(ApiClientKey, attr):
                        setattr(client, attr, nova_key[:12])
                        campos.append(attr)
                if _tem_campo(ApiClientKey, "atualizado_em"):
                    client.atualizado_em = timezone.now()
                    campos.append("atualizado_em")
                client.save(update_fields=campos)
                messages.warning(request, f"Nova API Key de {client.nome_cliente}: {nova_key}")

        elif acao == "fechar_acerto":
            acerto = get_object_or_404(AcertoEstoque, pk=request.POST.get("acerto_id"))
            with transaction.atomic():
                if acerto.status != AcertoEstoque.STATUS_FECHADO:
                    acerto.status = AcertoEstoque.STATUS_FECHADO
                    acerto.fechado_em = timezone.now()
                    campos = ["status", "fechado_em"]
                    if _tem_campo(AcertoEstoque, "atualizado_em"):
                        acerto.atualizado_em = timezone.now()
                        campos.append("atualizado_em")
                    acerto.save(update_fields=campos)
                if hasattr(acerto, "virar_saldo_para_proximo_periodo") and not getattr(acerto, "saldo_virado_em", None):
                    acerto.virar_saldo_para_proximo_periodo(usar_contagem=True, incluir_zerados=True)
            messages.success(request, f"Acerto {acerto.periodo} fechado e saldo virado.")

        elif acao == "salvar_produto" and Produto is not None:
            produto = get_object_or_404(Produto, pk=request.POST.get("produto_id"))
            preco = _parse_decimal(request.POST.get("preco"))
            campos = []
            if preco is not None and _tem_campo(Produto, "preco"):
                produto.preco = preco
                campos.append("preco")
            if _tem_campo(Produto, "ativo"):
                produto.ativo = request.POST.get("ativo") == "on"
                campos.append("ativo")
            if campos:
                if _tem_campo(Produto, "atualizado_em"):
                    produto.atualizado_em = timezone.now()
                    campos.append("atualizado_em")
                produto.save(update_fields=campos)
                messages.success(request, f"Produto {produto.codigo} atualizado.")

        return redirect(f"{request.path}?aba={aba_ativa}")

    pedidos = Pedido.objects.order_by("-criado_em")[:150]
    parceiros = Parceiro.objects.order_by("nome_fantasia")
    api_keys = ApiClientKey.objects.select_related("parceiro").order_by("nome_cliente")
    acertos = AcertoEstoque.objects.order_by("-periodo", "-id")[:100]
    produtos = Produto.objects.order_by("codigo")[:200] if Produto is not None else []

    limite_total = (
        Parceiro.objects.filter(ativo=True).aggregate(s=Sum("limite_credito"))["s"]
        or Decimal("0.00")
    )
    credito_usado = (
        Parceiro.objects.filter(ativo=True).aggregate(s=Sum("credito_usado"))["s"]
        or Decimal("0.00")
    )
    pedidos_abertos = Pedido.objects.exclude(
        status=getattr(Pedido, "STATUS_CANCELADO", "Cancelado")
    ).count()
    acertos_pendentes = AcertoEstoque.objects.exclude(
        status=getattr(AcertoEstoque, "STATUS_FECHADO", "Fechado")
    ).count()

    context = {
        "aba_ativa": aba_ativa,
        "pedidos": pedidos,
        "parceiros": parceiros,
        "api_keys": api_keys,
        "acertos": acertos,
        "produtos": produtos,
        "tem_modelo_produto": Produto is not None,
        "kpis": {
            "limite_total": _fmt_brl(limite_total),
            "credito_usado": _fmt_brl(credito_usado),
            "pedidos_abertos": pedidos_abertos,
            "acertos_pendentes": acertos_pendentes,
        },
    }
    return render(request, "painel_admin/dashboard.html", context)