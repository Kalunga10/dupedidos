from datetime import datetime
from decimal import Decimal, InvalidOperation
from django.db.models import Sum
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from contas.models import Parceiro
from .models import VendaDiaria
from .serializers import VendaDiariaSerializer


def _resolver_parceiro(request):
    parceiro_id = (
        request.query_params.get("parceiro_id")
        or request.data.get("parceiro_id")
        or getattr(getattr(request, "user", None), "parceiro_id", None)
    )
    if parceiro_id:
        return Parceiro.objects.filter(pk=parceiro_id).first()
    return None


class VendasDiariasView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        qs = VendaDiaria.objects.select_related("parceiro")

        parceiro = _resolver_parceiro(request)
        if parceiro is not None:
            qs = qs.filter(parceiro=parceiro)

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
        parceiro = _resolver_parceiro(request)
        if parceiro is None:
            return Response(
                {"detail": "parceiro_id é obrigatório."},
                status=status.HTTP_400_BAD_REQUEST,
            )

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

        quantidade_obj = int(request.data.get("quantidade", 1 if valor_obj > 0 else 0) or 0)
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