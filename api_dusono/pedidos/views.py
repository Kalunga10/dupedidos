import logging
import re
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from .authentication import ApiKeyAuthentication
from .models import Pedido
from .serializers import PedidoSerializer

logger = logging.getLogger(__name__)


def _somente_digitos(valor: str) -> str:
    return re.sub(r"\D", "", valor or "")


class ParceiroOuUsuarioAutenticado(BasePermission):
    def has_permission(self, request, view):
        if getattr(request, "parceiro", None) is not None:
            return True
        user = getattr(request, "user", None)
        return bool(user is not None and getattr(user, "is_authenticated", False))


class PedidoViewSet(viewsets.ModelViewSet):
    serializer_class = PedidoSerializer
    authentication_classes = [ApiKeyAuthentication]
    permission_classes = [ParceiroOuUsuarioAutenticado]

    def _usuario_interno(self) -> bool:
        user = getattr(self.request, "user", None)
        return bool(
            user is not None
            and getattr(user, "is_authenticated", False)
            and (getattr(user, "is_staff", False) or getattr(user, "is_superuser", False))
        )

    def _cnpj_parceiro_autenticado(self) -> str:
        request = self.request

        parceiro = getattr(request, "parceiro", None)
        if parceiro is not None:
            cnpj = _somente_digitos(getattr(parceiro, "cnpj", ""))
            if len(cnpj) == 14:
                return cnpj

        user = getattr(request, "user", None)
        if user is not None and getattr(user, "is_authenticated", False):
            perfil = getattr(user, "parceiro", None) or getattr(user, "perfil", None)
            cnpj_bruto = (
                getattr(perfil, "cnpj", "") if perfil is not None else getattr(user, "cnpj", "")
            )
            cnpj = _somente_digitos(cnpj_bruto)
            if len(cnpj) == 14:
                return cnpj

        return ""

    def get_queryset(self):
        qs = Pedido.objects.prefetch_related("itens").all()

        cnpj = self._cnpj_parceiro_autenticado()
        if cnpj:
            qs = qs.filter(parceiro_cnpj=cnpj)
        elif not self._usuario_interno():
            raise PermissionDenied("Parceiro sem CNPJ válido associado à sessão.")

        status_param = (self.request.query_params.get("status") or "").strip()
        if status_param:
            qs = qs.filter(status=status_param)

        dia_criacao = (self.request.query_params.get("dia_criacao") or "").strip()
        if dia_criacao:
            qs = qs.filter(dia_criacao=dia_criacao)

        return qs

    def perform_update(self, serializer):
        if not self._usuario_interno():
            raise PermissionDenied("Apenas a administração interna pode alterar pedidos.")
        serializer.save()

    def perform_destroy(self, instance):
        if not self._usuario_interno():
            raise PermissionDenied("Apenas a administração interna pode remover pedidos.")
        instance.delete()

    @action(detail=True, methods=["post"], url_path="confirmar-entrega")
    def confirmar_entrega(self, request, pk=None):
        pedido = self.get_object()

        status_em_rota = getattr(Pedido, "STATUS_EM_ROTA", "Em rota")
        status_entregue = getattr(Pedido, "STATUS_ENTREGUE", "Entregue")

        if pedido.status != status_em_rota:
            return Response(
                {
                    "detail": (
                        f"Só é possível confirmar entrega de pedidos em rota "
                        f"(status atual: {pedido.status})."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        pedido.status = status_entregue
        update_fields = ["status", "atualizado_em"]
        if hasattr(pedido, "entregue_em"):
            pedido.entregue_em = timezone.now()
            update_fields.append("entregue_em")
        pedido.save(update_fields=update_fields)

        periodo = (request.data.get("periodo") or "").strip() or None

        try:
            from estoques.services import incorporar_pedido_entregue

            incorporar_pedido_entregue(pedido, periodo=periodo)
            pedido.refresh_from_db()
        except ImportError:
            logger.warning(
                "estoques.services.incorporar_pedido_entregue não encontrado; "
                "entrega confirmada sem lançar no estoque."
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)

        serializer = self.get_serializer(pedido)
        return Response(serializer.data, status=status.HTTP_200_OK)