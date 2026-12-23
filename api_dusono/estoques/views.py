from decimal import Decimal, InvalidOperation
import re
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from pedidos.authentication import ApiKeyAuthentication
from .models import AcertoEstoque, ItemAcertoEstoque, proximo_periodo
from .services import obter_ou_criar_acerto, periodo_atual


def _somente_digitos(valor: str) -> str:
    return re.sub(r"\D", "", valor or "")


def _to_int_seguro(valor, padrao: int = 0) -> int:
    try:
        return max(0, int(valor))
    except (TypeError, ValueError):
        return padrao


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


class ParceiroOuUsuarioAutenticado(BasePermission):
    def has_permission(self, request, view):
        if getattr(request, "parceiro", None) is not None:
            return True
        user = getattr(request, "user", None)
        return bool(user is not None and getattr(user, "is_authenticated", False))


class _BaseEstoqueAPIView(APIView):
    authentication_classes = [ApiKeyAuthentication]
    permission_classes = [ParceiroOuUsuarioAutenticado]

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

        cnpj_param = _somente_digitos(request.query_params.get("cnpj") or "")
        if len(cnpj_param) == 14 and getattr(user, "is_staff", False):
            return cnpj_param

        raise PermissionDenied("Parceiro sem CNPJ válido associado à sessão.")


class AcertoDetalheView(_BaseEstoqueAPIView):
    @transaction.atomic
    def get(self, request):
        cnpj = self._cnpj_parceiro(request)
        periodo = (request.query_params.get("periodo") or periodo_atual()).strip()
        acerto = obter_ou_criar_acerto(cnpj, periodo)

        # Fallback: se o período atual está aberto e vazio, tenta virar o saldo do mês anterior fechado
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
        periodo = (request.data.get("periodo") or periodo_atual()).strip()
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
        if hasattr(acerto, "recalcular_totais"):
            acerto.recalcular_totais()

        return Response(
            {"codigo": item.codigo, "qtd_contada": item.qtd_contada},
            status=status.HTTP_200_OK,
        )


class AcertoFecharView(_BaseEstoqueAPIView):
    @transaction.atomic
    def post(self, request):
        cnpj = self._cnpj_parceiro(request)
        periodo = (request.data.get("periodo") or periodo_atual()).strip()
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

        total = Decimal("0.00")
        for item in acerto.itens.all():
            if item.codigo in itens_enviados:
                item.qtd_contada = itens_enviados[item.codigo]
                item.save(update_fields=["qtd_contada"])
            try:
                total += Decimal(str(item.valor_acerto))
            except (InvalidOperation, TypeError):
                pass

        acerto.status = AcertoEstoque.STATUS_FECHADO
        acerto.total_acerto = total.quantize(Decimal("0.01"))
        acerto.fechado_em = timezone.now()
        acerto.save(update_fields=["status", "total_acerto", "fechado_em", "atualizado_em"])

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

        return Response(
            {
                "periodo": acerto.periodo,
                "status": acerto.status,
                "total_acerto": str(acerto.total_acerto),
                "fechado_em": acerto.fechado_em.isoformat(),
                "proximo_periodo": prox_periodo,
                "acerto_proximo_id": acerto_prox.id if acerto_prox else None,
            },
            status=status.HTTP_200_OK,
        )