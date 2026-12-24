from datetime import datetime
from decimal import Decimal, InvalidOperation
from django.db.models import Sum
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from contas.auth_client import validar_api_key
from contas.models import ApiClientKey, Parceiro
from .models import VendaDiaria
from .serializers import VendaDiariaSerializer


def _obter_api_client_key(request):
    raw_key = (request.headers.get("X-API-KEY") or "").strip()
    if not raw_key:
        return None, "API Key não informada no header X-API-KEY."
    ok, msg, client = validar_api_key(raw_key)
    if not ok or client is None:
        return None, msg or "API Key inválida ou inativa."
    return client, ""


def _is_admin_client(client: ApiClientKey, request) -> bool:
    if getattr(client, "is_admin", False):
        return True
    if getattr(client, "escopo", None) == ApiClientKey.ESCOPO_ADMIN and client.parceiro_id is None:
        return True
    user = getattr(request, "user", None)
    return bool(
        user is not None
        and getattr(user, "is_authenticated", False)
        and (getattr(user, "is_staff", False) or getattr(user, "is_superuser", False))
    )


def _resolver_parceiro_para_escrita(request, client: ApiClientKey):
    raw_id = (
        request.query_params.get("parceiro_id")
        or (request.data.get("parceiro_id") if isinstance(request.data, dict) else None)
    )

    if _is_admin_client(client, request):
        if not raw_id:
            return None, "parceiro_id é obrigatório para chave administrativa."
        parceiro = Parceiro.objects.filter(pk=raw_id, ativo=True).first()
        if parceiro is None:
            return None, "Parceiro informado não encontrado ou inativo."
        return parceiro, ""

    if client.parceiro_id is None or client.parceiro is None:
        return None, "API Key não está vinculada a um parceiro."

    if raw_id is not None and str(raw_id).strip() != "" and str(raw_id).strip() != str(client.parceiro_id):
        return None, "Acesso negado para o parceiro informado."

    return client.parceiro, ""


class VendasDiariasView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        client, erro = _obter_api_client_key(request)
        if client is None:
            return Response({"detail": erro}, status=status.HTTP_401_UNAUTHORIZED)

        qs = VendaDiaria.objects.select_related("parceiro")
        raw_id = request.query_params.get("parceiro_id")

        if _is_admin_client(client, request):
            if raw_id:
                parceiro = Parceiro.objects.filter(pk=raw_id).first()
                if parceiro is None:
                    return Response(
                        {
                            "resultados": [],
                            "total_lancamentos": 0,
                            "total_valor": "0.00",
                            "total_quantidade": 0,
                        },
                        status=status.HTTP_200_OK,
                    )
                qs = qs.filter(parceiro=parceiro)
        else:
            if client.parceiro_id is None or client.parceiro is None:
                return Response(
                    {"detail": "API Key sem parceiro vinculado."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            if raw_id is not None and str(raw_id).strip() != "" and str(raw_id).strip() != str(client.parceiro_id):
                return Response(
                    {"detail": "Acesso negado para o parceiro informado."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            qs = qs.filter(parceiro=client.parceiro)

        mes = request.query_params.get("mes")
        ano = request.query_params.get("ano")
        if mes:
            try:
                qs = qs.filter(data__month=int(mes))
            except ValueError:
                pass
        if ano:
            try:
                qs = qs.filter(data__year=int(ano))
            except ValueError:
                pass

        totais = qs.aggregate(
            total_valor=Sum("valor"),
            total_quantidade=Sum("quantidade"),
        )

        serializer = VendaDiariaSerializer(qs, many=True)
        return Response(
            {
                "resultados": serializer.data,
                "total_lancamentos": qs.count(),
                "total_valor": str(totais["total_valor"] or Decimal("0.00")),
                "total_quantidade": int(totais["total_quantidade"] or 0),
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        client, erro = _obter_api_client_key(request)
        if client is None:
            return Response({"detail": erro}, status=status.HTTP_401_UNAUTHORIZED)

        parceiro, erro_parceiro = _resolver_parceiro_para_escrita(request, client)
        if parceiro is None:
            status_code = (
                status.HTTP_403_FORBIDDEN
                if "negado" in erro_parceiro.lower()
                else status.HTTP_400_BAD_REQUEST
            )
            return Response({"detail": erro_parceiro}, status=status_code)

        data_raw = request.data.get("data")
        try:
            data_obj = datetime.strptime(str(data_raw), "%Y-%m-%d").date()
        except (TypeError, ValueError):
            return Response(
                {"detail": "Data inválida. Use YYYY-MM-DD."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            valor_obj = Decimal(str(request.data.get("valor", "0")).replace(",", "."))
        except InvalidOperation:
            return Response(
                {"detail": "Valor inválido."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if valor_obj < 0:
            return Response(
                {"detail": "Valor não pode ser negativo."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if VendaDiaria.objects.filter(parceiro=parceiro, data=data_obj).exists():
            return Response(
                {"detail": "Já existe uma venda diária registrada para esta data."},
                status=status.HTTP_409_CONFLICT,
            )

        quantidade_raw = request.data.get("quantidade")
        if quantidade_raw is None or str(quantidade_raw).strip() == "":
            quantidade_obj = 1 if valor_obj > 0 else 0
        else:
            try:
                quantidade_obj = int(quantidade_raw)
            except (TypeError, ValueError):
                return Response(
                    {"detail": "Quantidade inválida."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        observacao_obj = str(request.data.get("observacao", "") or "").strip()

        venda = VendaDiaria.objects.create(
            parceiro=parceiro,
            data=data_obj,
            valor=valor_obj,
            quantidade=quantidade_obj,
            observacao=observacao_obj,
        )

        serializer = VendaDiariaSerializer(venda)
        return Response(serializer.data, status=status.HTTP_201_CREATED)