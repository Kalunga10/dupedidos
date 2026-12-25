import re
from decimal import Decimal, InvalidOperation
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import serializers

from contas.models import ApiClientKey
from .models import ItemPedido, Pedido

MAPA_STATUS_PEDIDO = {
    "CRIADO": Pedido.STATUS_CRIADO,
    "EM_ANALISE": Pedido.STATUS_EM_ANALISE,
    "EM ANÁLISE": Pedido.STATUS_EM_ANALISE,
    "APROVADO": Pedido.STATUS_APROVADO,
    "EM_PRODUCAO": Pedido.STATUS_EM_PRODUCAO,
    "EM PRODUÇÃO": Pedido.STATUS_EM_PRODUCAO,
    "FATURADO": Pedido.STATUS_FATURADO,
    "EM_ROTA": Pedido.STATUS_EM_ROTA,
    "EM ROTA": Pedido.STATUS_EM_ROTA,
    "ENTREGUE": Pedido.STATUS_ENTREGUE,
    "CANCELADO": Pedido.STATUS_CANCELADO,
}

STATUS_EXIGE_NFE = {
    Pedido.STATUS_FATURADO,
    getattr(Pedido, "STATUS_EM_ROTA", "Em rota"),
}


def _somente_digitos(valor: str) -> str:
    return re.sub(r"\D", "", valor or "")


def _pedido_tem_campo(nome: str) -> bool:
    return any(f.name == nome for f in Pedido._meta.fields)


def _gerar_proximo_numero_pedido(data_ref) -> str:
    prefixo = f"PED-{data_ref.strftime('%Y%m%d')}-"
    ultimo = (
        Pedido.objects.select_for_update()
        .filter(numero__startswith=prefixo)
        .order_by("-numero")
        .values_list("numero", flat=True)
        .first()
    )
    seq = 1
    if ultimo:
        parte = ultimo.rsplit("-", 1)[-1]
        if parte.isdigit():
            seq = int(parte) + 1
    return f"{prefixo}{seq:03d}"


class ItemPedidoSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(source="produto_id", required=False, allow_null=True)

    class Meta:
        model = ItemPedido
        fields = [
            "id",
            "produto_id",
            "codigo",
            "descricao",
            "quantidade",
            "preco_congelado",
            "subtotal",
        ]
        read_only_fields = ["produto_id", "subtotal"]


class PedidoSerializer(serializers.ModelSerializer):
    numero = serializers.CharField(max_length=40, required=False, allow_blank=True)
    itens = ItemPedidoSerializer(many=True)
    dia_semana = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = Pedido
        fields = [
            "id",
            "numero",
            "parceiro_cnpj",
            "loja_nome",
            "status",
            "chave_nf",
            "total_congelado",
            "obs",
            "dia_criacao",
            "dia_semana",
            "criado_em",
            "atualizado_em",
            "itens",
        ]
        read_only_fields = [
            "id",
            "parceiro_cnpj",
            "loja_nome",
            "total_congelado",
            "dia_criacao",
            "dia_semana",
            "criado_em",
            "atualizado_em",
        ]

    def get_dia_semana(self, obj: Pedido) -> str:
        if not obj.dia_criacao:
            return ""
        dias = [
            "segunda-feira",
            "terça-feira",
            "quarta-feira",
            "quinta-feira",
            "sexta-feira",
            "sábado",
            "domingo",
        ]
        return dias[obj.dia_criacao.weekday()]

    def _usuario_interno_request(self, request) -> bool:
        if request is None:
            return False

        client_key = getattr(request, "api_client_key", None) or getattr(request, "api_client", None)
        if client_key is not None and getattr(client_key, "ativo", False):
            if getattr(client_key, "is_admin", False) or (
                getattr(client_key, "escopo", None) == ApiClientKey.ESCOPO_ADMIN
                and getattr(client_key, "parceiro_id", None) is None
            ):
                return True

        user = getattr(request, "user", None)
        return bool(
            user is not None
            and getattr(user, "is_authenticated", False)
            and (getattr(user, "is_staff", False) or getattr(user, "is_superuser", False))
        )

    def _resolver_parceiro_request(self, request) -> tuple[str, str]:
        parceiro = getattr(request, "parceiro", None)
        if parceiro is not None:
            cnpj = _somente_digitos(getattr(parceiro, "cnpj", ""))
            nome = str(
                getattr(parceiro, "nome_fantasia", "")
                or getattr(parceiro, "razao_social", "")
                or getattr(parceiro, "nome", "")
                or getattr(parceiro, "loja_nome", "")
                or ""
            ).strip()
            if len(cnpj) == 14:
                return cnpj, nome

        user = getattr(request, "user", None)
        if user is not None and getattr(user, "is_authenticated", False):
            perfil = getattr(user, "parceiro", None) or getattr(user, "perfil", None)
            cnpj_bruto = (
                getattr(perfil, "cnpj", "") if perfil is not None else getattr(user, "cnpj", "")
            )
            cnpj = _somente_digitos(cnpj_bruto)
            nome = str(
                getattr(perfil, "nome_fantasia", "")
                or getattr(perfil, "razao_social", "")
                or getattr(perfil, "nome", "")
                or getattr(perfil, "loja_nome", "")
                or getattr(user, "get_full_name", lambda: "")()
                or getattr(user, "username", "")
                or ""
            ).strip()
            if len(cnpj) == 14:
                return cnpj, nome

        return "", ""

    def to_internal_value(self, data):
        if isinstance(data, dict) and "status" in data and data["status"] is not None:
            data = data.copy()
            texto = str(data["status"]).strip()
            chave = texto.upper()
            if chave in MAPA_STATUS_PEDIDO:
                data["status"] = MAPA_STATUS_PEDIDO[chave]
        return super().to_internal_value(data)

    def validate_status(self, valor):
        texto = str(valor or "").strip()
        chave = texto.upper()
        if chave in MAPA_STATUS_PEDIDO:
            return MAPA_STATUS_PEDIDO[chave]
        valores_validos = {code for code, _ in Pedido.STATUS_CHOICES}
        if texto in valores_validos:
            return texto
        raise serializers.ValidationError(f"Status inválido: {valor}")

    def validate(self, attrs):
        request = self.context.get("request")
        interno = self._usuario_interno_request(request) if request else False

        novo_status = attrs.get("status", getattr(self.instance, "status", None))
        chave_bruta = attrs.get("chave_nf", getattr(self.instance, "chave_nf", ""))
        chave = _somente_digitos(chave_bruta)

        if "chave_nf" in attrs:
            if not interno and self.instance is not None:
                raise serializers.ValidationError(
                    {"chave_nf": "Apenas a administração interna pode alterar a chave da NF-e."}
                )
            attrs["chave_nf"] = chave

        if chave and len(chave) != 44:
            raise serializers.ValidationError(
                {"chave_nf": "A chave da NF-e deve conter exatamente 44 dígitos."}
            )

        if novo_status in STATUS_EXIGE_NFE and not chave:
            raise serializers.ValidationError(
                {
                    "chave_nf": (
                        f"Informe a chave da NF-e (44 dígitos) para marcar o pedido como {novo_status}."
                    )
                }
            )

        return attrs

    def create(self, validated_data):
        itens_data = validated_data.pop("itens", [])
        if not itens_data:
            raise serializers.ValidationError({"itens": "Informe pelo menos um item no pedido."})

        request = self.context.get("request")
        cnpj_auth, loja_nome_auth = self._resolver_parceiro_request(request) if request else ("", "")

        cnpj_extra = _somente_digitos(validated_data.pop("parceiro_cnpj", "") or "")
        loja_extra = str(validated_data.pop("loja_nome", "") or "").strip()

        cnpj = cnpj_auth or (cnpj_extra if self._usuario_interno_request(request) else "")
        loja_nome = loja_nome_auth or loja_extra

        if not cnpj:
            raise serializers.ValidationError(
                {"parceiro_cnpj": "Não foi possível identificar o CNPJ do parceiro autenticado."}
            )

        validated_data.pop("status", None)
        validated_data.pop("chave_nf", None)
        validated_data.pop("parceiro", None)
        numero_informado = (validated_data.pop("numero", "") or "").strip()
        data_ref = timezone.localdate()

        itens_validados = []
        for idx, item in enumerate(itens_data, start=1):
            try:
                quantidade = int(item.get("quantidade", 1))
            except (TypeError, ValueError):
                raise serializers.ValidationError(
                    {"itens": f"Quantidade inválida no item #{idx}."}
                )
            if quantidade <= 0:
                raise serializers.ValidationError(
                    {"itens": f"Quantidade deve ser maior que zero no item #{idx}."}
                )

            try:
                preco_congelado = Decimal(str(item.get("preco_congelado", "0.00")).replace(",", "."))
            except (InvalidOperation, TypeError, ValueError):
                raise serializers.ValidationError(
                    {"itens": f"Preço inválido no item #{idx}."}
                )
            if preco_congelado < 0:
                raise serializers.ValidationError(
                    {"itens": f"Preço não pode ser negativo no item #{idx}."}
                )

            itens_validados.append(
                {
                    "produto_id": item.get("produto_id"),
                    "codigo": str(item.get("codigo", "")).strip().upper(),
                    "descricao": str(item.get("descricao", "")).strip(),
                    "quantidade": quantidade,
                    "preco_congelado": preco_congelado,
                }
            )

        pedido = None
        if numero_informado and not Pedido.objects.filter(numero=numero_informado).exists():
            try:
                with transaction.atomic():
                    pedido = Pedido.objects.create(
                        numero=numero_informado,
                        parceiro_cnpj=cnpj,
                        loja_nome=loja_nome,
                        status=Pedido.STATUS_CRIADO,
                        **validated_data,
                    )
            except IntegrityError:
                pedido = None

        if pedido is None:
            for tentativa in range(8):
                try:
                    with transaction.atomic():
                        numero_gerado = _gerar_proximo_numero_pedido(data_ref)
                        if tentativa > 0:
                            numero_gerado = f"{numero_gerado}-{tentativa}"
                        pedido = Pedido.objects.create(
                            numero=numero_gerado,
                            parceiro_cnpj=cnpj,
                            loja_nome=loja_nome,
                            status=Pedido.STATUS_CRIADO,
                            **validated_data,
                        )
                        break
                except IntegrityError:
                    pedido = None

        if pedido is None:
            raise serializers.ValidationError(
                {"numero": "Não foi possível gerar um número único para o pedido."}
            )

        total = Decimal("0.00")
        for item in itens_validados:
            item_obj = ItemPedido.objects.create(
                pedido=pedido,
                produto_id=item["produto_id"],
                codigo=item["codigo"],
                descricao=item["descricao"],
                quantidade=item["quantidade"],
                preco_congelado=item["preco_congelado"],
            )
            total += item_obj.subtotal

        pedido.total_congelado = total
        campos = ["total_congelado"]
        if _pedido_tem_campo("atualizado_em"):
            pedido.atualizado_em = timezone.now()
            campos.append("atualizado_em")
        pedido.save(update_fields=campos)
        return pedido

    def update(self, instance, validated_data):
        request = self.context.get("request")
        interno = self._usuario_interno_request(request) if request else False
        if not interno:
            raise serializers.ValidationError(
                {"detail": "Apenas a administração interna pode atualizar pedidos."}
            )

        validated_data.pop("itens", None)
        validated_data.pop("parceiro_cnpj", None)
        validated_data.pop("loja_nome", None)

        for attr, valor in validated_data.items():
            setattr(instance, attr, valor)

        instance.save()
        return instance