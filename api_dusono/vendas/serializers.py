from rest_framework import serializers
from .models import VendaDiaria


class VendaDiariaSerializer(serializers.ModelSerializer):
    mes = serializers.SerializerMethodField()
    ano = serializers.SerializerMethodField()
    data_formatada = serializers.SerializerMethodField()

    class Meta:
        model = VendaDiaria
        fields = [
            "id",
            "parceiro",
            "data",
            "data_formatada",
            "mes",
            "ano",
            "valor",
            "quantidade",
            "observacao",
            "criado_em",
            "atualizado_em",
        ]
        read_only_fields = ["id", "criado_em", "atualizado_em"]

    def get_mes(self, obj: VendaDiaria) -> int:
        return obj.data.month

    def get_ano(self, obj: VendaDiaria) -> int:
        return obj.data.year

    def get_data_formatada(self, obj: VendaDiaria) -> str:
        return obj.data.strftime("%d/%m/%Y")