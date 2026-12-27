from decimal import Decimal, InvalidOperation
import re
from django.db import transaction
from django.db.models.functions import Trim, Upper
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from contas.models import ApiClientKey, Parceiro
from pedidos.authentication import ApiKeyAuthentication
from produtos.models import Produto
from .models import AcertoEstoque, ItemAcertoEstoque, proximo_periodo
from .services import obter_ou_criar_acerto, periodo_atual

_PERIODO_RE = re.compile(r"^(0[1-9]|1[0-2])/\d{4}$")


def _somente_digitos(valor: str) -> str:
    return re.sub(r"\D", "", valor or "")


def _to_int_seguro(valor, padrao: int = 0) -> int:
    try:
        return max(0, int(valor))
    except (TypeError, ValueError):
        return padrao


def _to_decimal_seguro(valor) -> Decimal | None:
    if valor is None or valor == "":
        return None
    try:
        dec = Decimal(str(valor).replace(",", "."))
        return dec if dec >= 0 else None
    except (InvalidOperation, TypeError, ValueError):
        return None


def _buscar_precos_produtos(codigos: list[str]) -> dict[str, Decimal]:
    """Busca preco_unitario atual dos produtos ativos no banco pelo código (case-insensitive)."""
    codigos_limpos = sorted({(c or "").strip().upper() for c in codigos if (c or "").strip()})
    if not codigos_limpos:
        return {}

    qs = (
        Produto.objects.annotate(_cod_norm=Upper(Trim("codigo")))
        .filter(_cod_norm__in=codigos_limpos)
        .order_by("-ativo")
        .values_list("_cod_norm", "preco_unitario")
    )

    precos: dict[str, Decimal] = {}
    for cod_norm, preco_raw in qs:
        if not cod_norm or cod_norm in precos:
            continue
        preco = _to_decimal_seguro(preco_raw)
        if preco is not None:
            precos[cod_norm] = preco

    return precos


def _buscar_parceiro_para_liberacao(request, cnpj_limpo: str) -> Parceiro | None:
    """Localiza o Parceiro pelo contexto da requisição ou por CNPJ normalizado e aplica lock."""
    parceiro_ctx = getattr(request, "parceiro", None)
    if parceiro_ctx is not None and getattr(parceiro_ctx, "pk", None):
        cnpj_ctx = _somente_digitos(getattr(parceiro_ctx, "cnpj", ""))
        if not cnpj_ctx or cnpj_ctx == cnpj_limpo:
            locked = Parceiro.objects.select_for_update().filter(pk=parceiro_ctx.pk).first()
            if locked is not None:
                return locked

    if len(cnpj_limpo) != 14:
        return None

    candidatos = Parceiro.objects.filter(ativo=True).order_by("id")
    alvo_id = None
    for p in candidatos.iterator():
        if _somente_digitos(p.cnpj) == cnpj_limpo:
            alvo_id = p.pk
            break

    if alvo_id is None:
        for p in Parceiro.objects.order_by("id").iterator():
            if _somente_digitos(p.cnpj) == cnpj_limpo:
                alvo_id = p.pk
                break

    if alvo_id is None:
        return None

    return Parceiro.objects.select_for_update().filter(pk=alvo_id).first()


def _liberar_credito_parceiro(
    request, cnpj: str, valor_abatimento: Decimal
) -> dict[str, Decimal] | None:
    """
    Abate `valor_abatimento` de `credito_usado` do parceiro com lock transacional.
    Retorna dicionário com valores atualizados ou None se não aplicável.
    """
    valor = (_to_decimal_seguro(valor_abatimento) or Decimal("0.00")).quantize(Decimal("0.01"))
    if valor <= Decimal("0.00"):
        return None

    parceiro = _buscar_parceiro_para_liberacao(request, _somente_digitos(cnpj))
    if parceiro is None or not hasattr(parceiro, "credito_usado"):
        return None

    usado_atual = _to_decimal_seguro(getattr(parceiro, "credito_usado", None)) or Decimal("0.00")
    limite = _to_decimal_seguro(getattr(parceiro, "limite_credito", None)) or Decimal("0.00")

    novo_usado = max(Decimal("0.00"), usado_atual - valor).quantize(Decimal("0.01"))
    parceiro.credito_usado = novo_usado
    update_fields = ["credito_usado"]
    if hasattr(parceiro, "atualizado_em"):
        parceiro.atualizado_em = timezone.now()
        update_fields.append("atualizado_em")
    parceiro.save(update_fields=update_fields)

    disponivel = max(Decimal("0.00"), limite - novo_usado).quantize(Decimal("0.01"))
    return {
        "limite_credito": limite,
        "credito_usado": novo_usado,
        "credito_disponivel": disponivel,
    }


def _aplicar_precos_e_recalcular(
    acerto: AcertoEstoque,
    itens_enviados: dict[str, int] | None = None,
    recalcular_no_model: bool = True,
) -> tuple[Decimal, int, list[ItemAcertoEstoque]]:
    """Atualiza preços do catálogo nos itens do acerto, persiste totais e retorna (total, atualizados, itens)."""
    itens_enviados = itens_enviados or {}
    itens_acerto = list(acerto.itens.select_for_update())
    precos_produtos = _buscar_precos_produtos([item.codigo for item in itens_acerto])
    campos_item = {f.name for f in ItemAcertoEstoque._meta.fields}

    total = Decimal("0.00")
    atualizados = 0

    for item in itens_acerto:
        cod = (item.codigo or "").strip().upper()
        campos_update = []

        if cod in itens_enviados:
            item.qtd_contada = itens_enviados[cod]
            campos_update.append("qtd_contada")

        preco_atualizado = precos_produtos.get(cod)
        if preco_atualizado is not None:
            if item.preco_acerto != preco_atualizado:
                item.preco_acerto = preco_atualizado
                campos_update.append("preco_acerto")
            atualizados += 1

        qtd_vendida = getattr(item, "qtd_vendida", None)
        if qtd_vendida is None:
            qtd_vendida = max(0, (item.qtd_pedida or 0) - (item.qtd_contada or 0))

        preco_efetivo = (
            preco_atualizado
            if preco_atualizado is not None
            else (_to_decimal_seguro(item.preco_acerto) or Decimal("0.00"))
        )
        valor_calculado = (Decimal(str(qtd_vendida)) * preco_efetivo).quantize(Decimal("0.01"))

        if "valor_acerto" in campos_item and getattr(item, "valor_acerto", None) != valor_calculado:
            item.valor_acerto = valor_calculado
            campos_update.append("valor_acerto")

        if campos_update:
            item.save(update_fields=list(dict.fromkeys(campos_update)))

        try:
            valor_item = (
                Decimal(str(item.valor_acerto))
                if "valor_acerto" in campos_item
                else valor_calculado
            )
            total += valor_item
        except (InvalidOperation, TypeError):
            total += valor_calculado

    acerto.total_acerto = total.quantize(Decimal("0.01"))
    update_fields = ["total_acerto"]
    if any(f.name == "atualizado_em" for f in AcertoEstoque._meta.fields):
        acerto.atualizado_em = timezone.now()
        update_fields.append("atualizado_em")
    acerto.save(update_fields=update_fields)

    if recalcular_no_model and hasattr(acerto, "recalcular_totais"):
        acerto.recalcular_totais()
        acerto.refresh_from_db()

    return acerto.total_acerto, atualizados, list(acerto.itens.all())


def _periodo_anterior(periodo: str) -> str | None:
    partes = (periodo or "").strip().split("/")
    if len(partes) != 2:
        return None
    try:
        mes = int(partes[0])
        ano = int(partes[1])
    except ValueError:
        return None
    if not 1 <= mes <= 12:
        return None
    if mes == 1:
        return f"12/{ano - 1:04d}"
    return f"{mes - 1:02d}/{ano:04d}"


def _resolver_periodo(raw_periodo: str | None) -> str | None:
    periodo = (raw_periodo or "").strip()
    if not periodo:
        return periodo_atual()
    if not _PERIODO_RE.match(periodo):
        return None
    return periodo


class ParceiroOuUsuarioAutenticado(BasePermission):
    def has_permission(self, request, view):
        if getattr(request, "parceiro", None) is not None:
            return True
        client_key = getattr(request, "api_client_key", None)
        if client_key is not None and getattr(client_key, "ativo", False):
            return True
        user = getattr(request, "user", None)
        return bool(user is not None and getattr(user, "is_authenticated", False))


class _BaseEstoqueAPIView(APIView):
    authentication_classes = [ApiKeyAuthentication]
    permission_classes = [ParceiroOuUsuarioAutenticado]

    def _is_admin(self, request) -> bool:
        client_key = getattr(request, "api_client_key", None)
        if client_key is not None and (
            getattr(client_key, "is_admin", False)
            or (
                getattr(client_key, "escopo", None) == ApiClientKey.ESCOPO_ADMIN
                and getattr(client_key, "parceiro_id", None) is None
            )
        ):
            return True

        user = getattr(request, "user", None)
        return bool(
            user is not None
            and getattr(user, "is_authenticated", False)
            and (getattr(user, "is_staff", False) or getattr(user, "is_superuser", False))
        )

    def _cnpj_parceiro(self, request) -> str:
        parceiro = getattr(request, "parceiro", None)
        if parceiro is not None:
            cnpj = _somente_digitos(getattr(parceiro, "cnpj", ""))
            if len(cnpj) == 14:
                return cnpj

        user = getattr(request, "user", None)
        if user is not None and getattr(user, "is_authenticated", False):
            perfil = getattr(user, "parceiro", None) or getattr(user, "perfil", None)
            cnpj = _somente_digitos(
                getattr(perfil, "cnpj", "") if perfil is not None else getattr(user, "cnpj", "")
            )
            if len(cnpj) == 14:
                return cnpj

        cnpj_param = _somente_digitos(
            request.query_params.get("cnpj")
            or (request.data.get("cnpj") if isinstance(request.data, dict) else "")
            or ""
        )
        if len(cnpj_param) == 14 and self._is_admin(request):
            return cnpj_param

        raise PermissionDenied("Parceiro sem CNPJ válido associado à sessão.")


class AcertoDetalheView(_BaseEstoqueAPIView):
    @transaction.atomic
    def get(self, request):
        cnpj = self._cnpj_parceiro(request)
        periodo = _resolver_periodo(request.query_params.get("periodo"))
        if periodo is None:
            return Response(
                {"detail": "Período inválido. Use MM/YYYY."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        acerto = obter_ou_criar_acerto(cnpj, periodo)

        if acerto.status == AcertoEstoque.STATUS_ABERTO and not acerto.itens.exists():
            periodo_ant = _periodo_anterior(periodo)
            if periodo_ant:
                acerto_ant = (
                    AcertoEstoque.objects.select_for_update()
                    .filter(
                        parceiro_cnpj=cnpj,
                        periodo=periodo_ant,
                        status=AcertoEstoque.STATUS_FECHADO,
                        saldo_virado_em__isnull=True,
                    )
                    .first()
                )
                if acerto_ant and hasattr(acerto_ant, "virar_saldo_para_proximo_periodo"):
                    acerto_ant.virar_saldo_para_proximo_periodo(
                        usar_contagem=True, incluir_zerados=True
                    )
                    acerto.refresh_from_db()

        itens_payload = [
            {
                "codigo": item.codigo,
                "descricao": item.descricao,
                "qtd_pedida": item.qtd_pedida,
                "qtd_contada": item.qtd_contada,
                "qtd_vendida": item.qtd_vendida,
                "preco_acerto": str(item.preco_acerto),
                "valor_acerto": str(item.valor_acerto),
            }
            for item in acerto.itens.all()
        ]

        return Response(
            {
                "periodo": acerto.periodo,
                "status": acerto.status,
                "total_acerto": str(acerto.total_acerto),
                "fechado_em": acerto.fechado_em.isoformat() if acerto.fechado_em else None,
                "itens": itens_payload,
            },
            status=status.HTTP_200_OK,
        )


class AcertoContagemView(_BaseEstoqueAPIView):
    @transaction.atomic
    def post(self, request):
        cnpj = self._cnpj_parceiro(request)
        periodo = _resolver_periodo(
            request.data.get("periodo") if isinstance(request.data, dict) else None
        )
        if periodo is None:
            return Response(
                {"detail": "Período inválido. Use MM/YYYY."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        codigo = (request.data.get("codigo") or "").strip().upper()
        contado = _to_int_seguro(request.data.get("contado", 0), padrao=0)

        if not codigo:
            return Response(
                {"detail": "Informe o código do produto."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        acerto = obter_ou_criar_acerto(cnpj, periodo)
        if acerto.status == AcertoEstoque.STATUS_FECHADO:
            return Response(
                {"detail": "O acerto deste período já está fechado."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            item = acerto.itens.get(codigo=codigo)
        except ItemAcertoEstoque.DoesNotExist:
            return Response(
                {"detail": f"Código '{codigo}' não encontrado no saldo entregue do período."},
                status=status.HTTP_404_NOT_FOUND,
            )

        item.qtd_contada = contado
        item.save(update_fields=["qtd_contada"])
        total_atualizado = (
            acerto.recalcular_totais()
            if hasattr(acerto, "recalcular_totais")
            else acerto.total_acerto
        )

        return Response(
            {
                "codigo": item.codigo,
                "qtd_contada": item.qtd_contada,
                "total_acerto": str(total_atualizado),
            },
            status=status.HTTP_200_OK,
        )


class AcertoAtualizarPrecosView(_BaseEstoqueAPIView):
    @transaction.atomic
    def post(self, request):
        cnpj = self._cnpj_parceiro(request)
        periodo = _resolver_periodo(
            request.data.get("periodo") if isinstance(request.data, dict) else None
        )
        if periodo is None:
            return Response(
                {"detail": "Período inválido. Use MM/YYYY."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        acerto = (
            AcertoEstoque.objects.select_for_update()
            .filter(parceiro_cnpj=cnpj, periodo=periodo)
            .first()
        )
        if acerto is None:
            return Response(
                {"detail": "Acerto não encontrado para o período informado."},
                status=status.HTTP_404_NOT_FOUND,
            )
        if acerto.status == AcertoEstoque.STATUS_FECHADO:
            return Response(
                {"detail": "O acerto deste período já está fechado."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        total, atualizados, itens = _aplicar_precos_e_recalcular(acerto)
        itens_payload = [
            {
                "codigo": item.codigo,
                "descricao": item.descricao,
                "qtd_pedida": item.qtd_pedida,
                "qtd_contada": item.qtd_contada,
                "qtd_vendida": item.qtd_vendida,
                "preco_acerto": str(item.preco_acerto),
                "valor_acerto": str(item.valor_acerto),
            }
            for item in itens
        ]

        return Response(
            {
                "periodo": acerto.periodo,
                "status": acerto.status,
                "atualizados": atualizados,
                "total_acerto": str(total),
                "itens": itens_payload,
            },
            status=status.HTTP_200_OK,
        )


class AcertoFecharView(_BaseEstoqueAPIView):
    @transaction.atomic
    def post(self, request):
        cnpj = self._cnpj_parceiro(request)
        periodo = _resolver_periodo(
            request.data.get("periodo") if isinstance(request.data, dict) else None
        )
        if periodo is None:
            return Response(
                {"detail": "Período inválido. Use MM/YYYY."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        acerto = (
            AcertoEstoque.objects.select_for_update()
            .filter(parceiro_cnpj=cnpj, periodo=periodo)
            .first()
        )

        if acerto is None:
            return Response(
                {"detail": "Acerto não encontrado para o período informado."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if acerto.status == AcertoEstoque.STATUS_FECHADO:
            return Response(
                {"detail": "Este acerto já foi fechado."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        itens_enviados = {}
        for i in (request.data.get("itens") or []):
            if not isinstance(i, dict):
                continue
            cod = (i.get("codigo") or "").strip().upper()
            if not cod:
                continue
            qtd = _to_int_seguro(i.get("qtd_contada", i.get("contado", 0)), padrao=0)
            itens_enviados[cod] = qtd

        total, _, _ = _aplicar_precos_e_recalcular(
            acerto,
            itens_enviados=itens_enviados,
            recalcular_no_model=False,
        )

        acerto.status = AcertoEstoque.STATUS_FECHADO
        acerto.total_acerto = total.quantize(Decimal("0.01"))
        acerto.fechado_em = timezone.now()

        update_fields = ["status", "total_acerto", "fechado_em"]
        if any(f.name == "atualizado_em" for f in AcertoEstoque._meta.fields):
            acerto.atualizado_em = timezone.now()
            update_fields.append("atualizado_em")
        acerto.save(update_fields=update_fields)

        info_credito = _liberar_credito_parceiro(request, cnpj, acerto.total_acerto)

        acerto_prox = None
        prox_periodo = ""
        if hasattr(acerto, "virar_saldo_para_proximo_periodo"):
            acerto_prox = acerto.virar_saldo_para_proximo_periodo(
                usar_contagem=True, incluir_zerados=True
            )
            prox_periodo = acerto_prox.periodo if acerto_prox else ""
        else:
            try:
                prox_periodo = proximo_periodo(acerto.periodo)
            except Exception:
                prox_periodo = ""

        payload = {
            "periodo": acerto.periodo,
            "status": acerto.status,
            "total_acerto": str(acerto.total_acerto),
            "fechado_em": acerto.fechado_em.isoformat(),
            "proximo_periodo": prox_periodo,
            "acerto_proximo_id": acerto_prox.id if acerto_prox else None,
        }
        if info_credito is not None:
            payload["limite_credito"] = float(info_credito["limite_credito"])
            payload["credito_usado"] = float(info_credito["credito_usado"])
            payload["credito_disponivel"] = float(info_credito["credito_disponivel"])

        return Response(payload, status=status.HTTP_200_OK)