from decimal import Decimal
import json
import re
import secrets
from django.db import IntegrityError
from django.db.models import Q, Sum
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST
from .auth_client import validar_api_key
from .models import ApiClientKey, Parceiro

STATUS_CONSOME_CREDITO = ("Criado", "Em análise", "Em rota", "Entregue", "Faturado")


def _somente_digitos(valor: str) -> str:
    return re.sub(r"\D", "", valor or "")


def _calcular_credito_usado(parceiro: Parceiro) -> Decimal:
    atual = Decimal(str(getattr(parceiro, "credito_usado", "0.00") or "0.00")).quantize(
        Decimal("0.01")
    )
    cnpj = _somente_digitos(getattr(parceiro, "cnpj", ""))
    if len(cnpj) != 14:
        return atual

    try:
        from pedidos.models import Pedido
    except Exception:
        return atual

    soma = (
        Pedido.objects.filter(
            parceiro_cnpj=cnpj,
            status__in=STATUS_CONSOME_CREDITO,
        ).aggregate(total=Sum("total_congelado"))["total"]
        or Decimal("0.00")
    )
    total = Decimal(str(soma)).quantize(Decimal("0.01"))

    if atual != total and hasattr(parceiro, "credito_usado"):
        Parceiro.objects.filter(pk=parceiro.pk).update(credito_usado=total)
        parceiro.credito_usado = total
    return total


def _serializar_parceiro(parceiro: Parceiro) -> dict:
    limite = Decimal(str(getattr(parceiro, "limite_credito", "0.00") or "0.00")).quantize(
        Decimal("0.01")
    )
    usado = _calcular_credito_usado(parceiro)
    disponivel = max(Decimal("0.00"), limite - usado) if limite > 0 else Decimal("0.00")

    return {
        "id": parceiro.id,
        "razao_social": parceiro.razao_social,
        "nome_fantasia": parceiro.nome_fantasia,
        "cnpj": parceiro.cnpj,
        "endereco": parceiro.endereco,
        "cidade": parceiro.cidade,
        "cep": parceiro.cep,
        "estado": parceiro.estado,
        "telefone": parceiro.telefone,
        "whatsapp": parceiro.whatsapp,
        "responsavel": parceiro.responsavel,
        "telefone_responsavel": parceiro.telefone_responsavel,
        "email": parceiro.email,
        "login": parceiro.login,
        "limite_credito": str(limite),
        "credito_usado": str(usado),
        "credito_disponivel": str(disponivel),
    }


def _campo_senha_parceiro(parceiro: Parceiro) -> str | None:
    for nome in ("senha_hash", "senha", "password_hash", "password"):
        if hasattr(parceiro, nome):
            return nome
    return None


@csrf_exempt
@require_POST
def login_view(request):
    header_key = request.headers.get("X-API-KEY")
    ok, msg, client = validar_api_key(header_key)
    if not ok or client is None:
        return JsonResponse({"message": msg}, status=401)

    try:
        body = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"message": "JSON inválido."}, status=400)

    usuario = (body.get("usuario") or "").strip().lower()
    senha = body.get("senha") or ""
    body_key = (body.get("api_key") or "").strip()

    if not usuario or not senha:
        return JsonResponse({"message": "Informe usuário e senha."}, status=400)

    if body_key and body_key != (header_key or "").strip():
        return JsonResponse(
            {"message": "Divergência entre header e corpo da API Key."},
            status=400,
        )

    parceiro = Parceiro.objects.filter(
        Q(login__iexact=usuario) | Q(email__iexact=usuario)
    ).first()
    if parceiro is None or not parceiro.ativo:
        return JsonResponse({"message": "Credenciais inválidas."}, status=401)

    if not parceiro.verificar_senha(senha):
        return JsonResponse({"message": "Credenciais inválidas."}, status=401)

    # Garante que a API Key pertence ao parceiro autenticado (quando vinculada)
    if client.parceiro_id is not None and client.parceiro_id != parceiro.id:
        return JsonResponse(
            {"message": "Esta API Key não pertence ao parceiro informado."},
            status=403,
        )

    token = f"ds_{client.id}_{secrets.token_urlsafe(24)}"
    return JsonResponse(
        {
            "message": "Login realizado com sucesso!",
            "token": token,
            "cliente": client.nome_cliente,
            "parceiro": _serializar_parceiro(parceiro),
        },
        status=200,
    )


@require_GET
def parceiro_detail_view(request):
    header_key = request.headers.get("X-API-KEY")
    ok, msg, client = validar_api_key(header_key)
    if not ok or client is None:
        return JsonResponse({"message": msg}, status=401)

    parceiro_id = request.GET.get("parceiro_id")
    usuario = (request.GET.get("usuario") or "").strip().lower()

    parceiro = None
    if client.parceiro_id is not None:
        parceiro = Parceiro.objects.filter(pk=client.parceiro_id, ativo=True).first()
    elif parceiro_id:
        parceiro = Parceiro.objects.filter(pk=parceiro_id, ativo=True).first()
    elif usuario:
        parceiro = Parceiro.objects.filter(
            Q(login__iexact=usuario) | Q(email__iexact=usuario),
            ativo=True,
        ).first()

    if parceiro is None:
        return JsonResponse({"message": "Parceiro não encontrado."}, status=404)

    if client.parceiro_id is not None and client.parceiro_id != parceiro.id:
        return JsonResponse(
            {"message": "Esta API Key não pertence ao parceiro solicitado."},
            status=403,
        )

    return JsonResponse(
        {
            "cliente": client.nome_cliente,
            "parceiro": _serializar_parceiro(parceiro),
        },
        status=200,
    )


@csrf_exempt
@require_POST
def trocar_senha_view(request):
    header_key = request.headers.get("X-API-KEY")
    ok, msg, client = validar_api_key(header_key)
    if not ok or client is None:
        return JsonResponse({"message": msg}, status=401)

    try:
        body = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"message": "JSON inválido."}, status=400)

    usuario = (body.get("usuario") or "").strip().lower()
    senha_atual = body.get("senha_atual") or ""
    nova_senha = body.get("nova_senha") or ""

    if not usuario or not senha_atual or not nova_senha:
        return JsonResponse(
            {"message": "Informe usuário, senha atual e nova senha."},
            status=400,
        )

    if len(nova_senha) < 6:
        return JsonResponse(
            {"message": "A nova senha deve ter pelo menos 6 caracteres."},
            status=400,
        )

    parceiro = Parceiro.objects.filter(
        Q(login__iexact=usuario) | Q(email__iexact=usuario),
        ativo=True,
    ).first()
    if parceiro is None or not parceiro.verificar_senha(senha_atual):
        return JsonResponse({"message": "Senha atual inválida."}, status=401)

    if client.parceiro_id is not None and client.parceiro_id != parceiro.id:
        return JsonResponse(
            {"message": "Esta API Key não pertence ao parceiro."},
            status=403,
        )

    parceiro.set_senha(nova_senha)
    campo_senha = _campo_senha_parceiro(parceiro)
    if campo_senha:
        parceiro.save(update_fields=[campo_senha])
    else:
        parceiro.save()

    return JsonResponse({"message": "Senha alterada com sucesso!"}, status=200)


@csrf_exempt
@require_POST
def rotacionar_api_key_view(request):
    header_key = (request.headers.get("X-API-KEY") or "").strip()
    ok, msg, client = validar_api_key(header_key)
    if not ok or client is None:
        return JsonResponse({"message": msg}, status=401)

    nova_key = f"ds_live_{secrets.token_urlsafe(24)}"
    novo_hash = ApiClientKey.hash_key(nova_key)

    field_names = {f.name for f in ApiClientKey._meta.fields}
    update_fields = []

    if "chave_hash" in field_names:
        client.chave_hash = novo_hash
        update_fields.append("chave_hash")

    for campo_prefixo in ("prefixo", "prefixo_chave", "key_prefix"):
        if campo_prefixo in field_names:
            setattr(client, campo_prefixo, nova_key[:12])
            update_fields.append(campo_prefixo)

    if "atualizado_em" in field_names:
        update_fields.append("atualizado_em")

    try:
        if update_fields:
            client.save(update_fields=update_fields)
        else:
            client.save()
    except IntegrityError as exc:
        return JsonResponse(
            {"message": f"Conflito ao salvar nova API Key: {exc}"},
            status=409,
        )
    except Exception as exc:
        return JsonResponse(
            {"message": f"Erro ao rotacionar API Key: {exc}"},
            status=500,
        )

    return JsonResponse(
        {
            "message": "API Key rotacionada com sucesso!",
            "api_key": nova_key,
        },
        status=200,
    )