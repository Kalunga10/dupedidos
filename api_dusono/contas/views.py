from decimal import Decimal, InvalidOperation
import json
import re
import secrets
from django.contrib.auth import authenticate
from django.db import IntegrityError
from django.db.models import Q, Sum
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST, require_http_methods
from .auth_client import validar_api_key
from .models import ApiClientKey, Parceiro, UsuarioFabrica

STATUS_CONSOME_CREDITO = ("Criado", "Em análise", "Em rota", "Entregue", "Faturado")


def _somente_digitos(valor: str) -> str:
    return re.sub(r"\D", "", valor or "")


def _to_decimal(valor, padrao: Decimal = Decimal("0.00")) -> Decimal:
    if valor is None or valor == "":
        return padrao
    if isinstance(valor, Decimal):
        return valor.quantize(Decimal("0.01"))
    if isinstance(valor, (int, float)):
        return Decimal(str(valor)).quantize(Decimal("0.01"))
    texto = str(valor).strip().replace("R$", "").replace(" ", "")
    if "," in texto and "." in texto:
        texto = texto.replace(".", "").replace(",", ".")
    elif "," in texto:
        texto = texto.replace(",", ".")
    try:
        return Decimal(texto).quantize(Decimal("0.01"))
    except InvalidOperation:
        return padrao


def _parse_json_body(request):
    try:
        raw = request.body.decode("utf-8") if request.body else "{}"
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except (ValueError, UnicodeDecodeError):
        return None


def _calcular_credito_usado(parceiro: Parceiro) -> Decimal:
    atual = _to_decimal(getattr(parceiro, "credito_usado", Decimal("0.00")))
    cnpj = _somente_digitos(getattr(parceiro, "cnpj", ""))
    if len(cnpj) != 14:
        return atual

    try:
        from pedidos.models import Pedido
    except Exception:
        return atual

    soma_pedidos = (
        Pedido.objects.filter(
            parceiro_cnpj=cnpj,
            status__in=STATUS_CONSOME_CREDITO,
        ).aggregate(total=Sum("total_congelado"))["total"]
        or Decimal("0.00")
    )

    abatido_acertos = Decimal("0.00")
    try:
        from estoques.models import AcertoEstoque

        status_confirmado = getattr(
            AcertoEstoque, "STATUS_CONFIRMADO", "Acerto Confirmado"
        )
        abatido_acertos = (
            AcertoEstoque.objects.filter(
                parceiro_cnpj=cnpj,
                status=status_confirmado,
            ).aggregate(total=Sum("total_acerto"))["total"]
            or Decimal("0.00")
        )
    except Exception:
        abatido_acertos = Decimal("0.00")

    total = max(Decimal("0.00"), _to_decimal(soma_pedidos) - _to_decimal(abatido_acertos))

    if atual != total and hasattr(parceiro, "credito_usado"):
        Parceiro.objects.filter(pk=parceiro.pk).update(credito_usado=total)
        parceiro.credito_usado = total
    return total


def _serializar_parceiro(parceiro: Parceiro) -> dict:
    limite = _to_decimal(getattr(parceiro, "limite_credito", Decimal("0.00")))
    usado = _calcular_credito_usado(parceiro)
    disponivel = max(Decimal("0.00"), limite - usado) if limite > 0 else Decimal("0.00")

    pendente_pagamento = False
    pendente_valor = Decimal("0.00")
    cnpj = _somente_digitos(getattr(parceiro, "cnpj", ""))
    if len(cnpj) == 14:
        try:
            from estoques.models import AcertoEstoque

            status_fechado = getattr(AcertoEstoque, "STATUS_FECHADO", "Fechado")
            agg = AcertoEstoque.objects.filter(
                parceiro_cnpj=cnpj,
                status=status_fechado,
            ).aggregate(total=Sum("total_acerto"))
            pendente_valor = _to_decimal(agg["total"] or Decimal("0.00"))
            pendente_pagamento = pendente_valor > Decimal("0.00")
        except Exception:
            pendente_pagamento = False
            pendente_valor = Decimal("0.00")

    return {
        "id": parceiro.id,
        "razao_social": parceiro.razao_social,
        "nome_fantasia": parceiro.nome_fantasia,
        "nome": parceiro.nome_fantasia or parceiro.razao_social,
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
        "ativo": bool(getattr(parceiro, "ativo", True)),
        "limite_credito": str(limite),
        "credito_usado": str(usado),
        "credito_disponivel": str(disponivel),
        "acerto_pendente_pagamento": pendente_pagamento,
        "acerto_pendente_valor": str(pendente_valor),
    }


def _serializar_api_key(chave: ApiClientKey) -> dict:
    return {
        "id": chave.id,
        "nome_cliente": chave.nome_cliente,
        "prefixo": chave.prefixo,
        "escopo": chave.escopo,
        "papel": chave.papel,
        "parceiro_id": chave.parceiro_id,
        "ativo": bool(chave.ativo),
        "expira_em": chave.expira_em.isoformat() if chave.expira_em else None,
        "ultimo_uso": chave.ultimo_uso.isoformat() if chave.ultimo_uso else None,
        "criado_em": chave.criado_em.isoformat() if chave.criado_em else None,
        "atualizado_em": chave.atualizado_em.isoformat() if chave.atualizado_em else None,
    }


def _campo_senha_parceiro(parceiro: Parceiro) -> str | None:
    for nome in ("senha_hash", "senha", "password_hash", "password"):
        if hasattr(parceiro, nome):
            return nome
    return None


def _eh_chave_admin(request, client: ApiClientKey) -> bool:
    user = getattr(request, "user", None)
    if user is not None and getattr(user, "is_authenticated", False):
        if getattr(user, "is_superuser", False) or getattr(user, "is_staff", False):
            return True
        perfil = getattr(user, "perfil_fabrica", None)
        if perfil is not None and getattr(perfil, "is_gerente", False):
            return True
    if getattr(client, "parceiro_id", None) is None:
        if getattr(client, "escopo", None) == ApiClientKey.ESCOPO_ADMIN:
            return True
        if (
            getattr(client, "escopo", None) == ApiClientKey.ESCOPO_FABRICA
            and getattr(client, "papel", "") == ApiClientKey.PAPEL_GERENTE
        ):
            return True
        for attr in ("is_admin", "is_staff", "admin", "global_access"):
            if bool(getattr(client, attr, False)):
                return True
    return False


def _exigir_auth_admin(request):
    header_key = request.headers.get("X-API-KEY")
    ok, msg, client = validar_api_key(header_key)
    if not ok or client is None:
        return None, JsonResponse({"message": msg}, status=401)
    if getattr(client, "parceiro_id", None) is not None or not _eh_chave_admin(request, client):
        return None, JsonResponse(
            {"message": "Acesso restrito a gerentes/administradores."},
            status=403,
        )
    return client, None


def _resolver_papel_fabrica_login(request, client: ApiClientKey, user) -> str:
    perfil = getattr(user, "perfil_fabrica", None)
    if perfil is not None and getattr(perfil, "ativo", False):
        return perfil.papel

    if getattr(user, "is_superuser", False):
        return UsuarioFabrica.PAPEL_GERENTE

    if getattr(client, "escopo", None) == ApiClientKey.ESCOPO_FABRICA:
        papel_key = (getattr(client, "papel", "") or "").strip().lower()
        if papel_key in (UsuarioFabrica.PAPEL_CONFERENTE, UsuarioFabrica.PAPEL_GERENTE):
            return papel_key

    if getattr(client, "escopo", None) == ApiClientKey.ESCOPO_ADMIN:
        return UsuarioFabrica.PAPEL_GERENTE

    if getattr(user, "is_staff", False):
        return UsuarioFabrica.PAPEL_GERENTE

    return UsuarioFabrica.PAPEL_CONFERENTE


def _gerar_chave_parceiro(parceiro: Parceiro, nome_cliente: str | None = None):
    raw_key = f"ds_live_{secrets.token_urlsafe(24)}"
    label = (nome_cliente or "").strip() or (
        f"Desktop - {parceiro.nome_fantasia or parceiro.razao_social}"
    )
    chave = ApiClientKey.objects.create(
        nome_cliente=label[:120],
        parceiro=parceiro,
        escopo=ApiClientKey.ESCOPO_PARCEIRO,
        papel=ApiClientKey.PAPEL_NONE,
        prefixo=raw_key[:12],
        chave_hash=ApiClientKey.hash_key(raw_key),
        ativo=True,
    )
    return raw_key, chave


@csrf_exempt
@require_POST
@csrf_exempt
@require_POST
def login_view(request):
    header_key = request.headers.get("X-API-KEY")
    ok, msg, client = validar_api_key(header_key)
    if not ok or client is None:
        return JsonResponse({"message": msg}, status=401)

    if not getattr(client, "ativo", True):
        return JsonResponse({"message": "API Key inativa ou revogada."}, status=401)

    body = _parse_json_body(request)
    if body is None:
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

    escopo_key = getattr(client, "escopo", ApiClientKey.ESCOPO_PARCEIRO)

    if escopo_key in (ApiClientKey.ESCOPO_FABRICA, ApiClientKey.ESCOPO_ADMIN) and client.parceiro_id is None:
        user = authenticate(request, username=usuario, password=senha)
        if user is None or not user.is_active:
            return JsonResponse({"message": "Credenciais inválidas."}, status=401)

        perfil = getattr(user, "perfil_fabrica", None)
        if perfil is not None and not perfil.ativo:
            return JsonResponse({"message": "Usuário da fábrica inativo."}, status=403)

        if perfil is None and not (user.is_staff or user.is_superuser):
            return JsonResponse(
                {"message": "Usuário sem perfil de fábrica habilitado."},
                status=403,
            )

        papel = _resolver_papel_fabrica_login(request, client, user)
        papel_key = (getattr(client, "papel", "") or "").strip().lower()
        if (
            escopo_key == ApiClientKey.ESCOPO_FABRICA
            and papel_key in (UsuarioFabrica.PAPEL_CONFERENTE, UsuarioFabrica.PAPEL_GERENTE)
            and papel != papel_key
        ):
            return JsonResponse(
                {"message": "Perfil do usuário não corresponde ao papel da API Key."},
                status=403,
            )

        token = f"ds_fab_{client.id}_{secrets.token_urlsafe(24)}"
        return JsonResponse(
            {
                "message": "Login realizado com sucesso!",
                "token": token,
                "cliente": client.nome_cliente,
                "perfil": "fabrica",
                "papel": papel,
                "usuario": {
                    "id": user.id,
                    "username": user.get_username(),
                    "nome": user.get_full_name() or user.get_username(),
                    "papel": papel,
                },
            },
            status=200,
        )

    # Fluxo exclusivo de parceiro: exige chave de escopo parceiro vinculada ao próprio parceiro
    if escopo_key != ApiClientKey.ESCOPO_PARCEIRO or client.parceiro_id is None:
        return JsonResponse(
            {"message": "Esta API Key não é válida para login de parceiro."},
            status=403,
        )

    parceiro = Parceiro.objects.filter(
        Q(login__iexact=usuario) | Q(email__iexact=usuario)
    ).first()
    if parceiro is None or not parceiro.ativo:
        return JsonResponse({"message": "Credenciais inválidas."}, status=401)

    if not parceiro.verificar_senha(senha):
        return JsonResponse({"message": "Credenciais inválidas."}, status=401)

    if client.parceiro_id != parceiro.id:
        return JsonResponse(
            {"message": "Esta API Key não pertence ao parceiro informado."},
            status=403,
        )

    tem_chave_ativa = ApiClientKey.objects.filter(
        parceiro=parceiro,
        ativo=True,
        pk=client.pk,
    ).exists()
    if not tem_chave_ativa:
        return JsonResponse(
            {"message": "Parceiro sem API Key ativa para acesso às APIs."},
            status=403,
        )

    token = f"ds_{client.id}_{secrets.token_urlsafe(24)}"
    return JsonResponse(
        {
            "message": "Login realizado com sucesso!",
            "token": token,
            "cliente": client.nome_cliente,
            "perfil": "parceiro",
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

    parceiro_id_raw = (request.GET.get("parceiro_id") or "").strip()
    usuario = (request.GET.get("usuario") or "").strip().lower()

    parceiro = None
    if client.parceiro_id is not None:
        parceiro = Parceiro.objects.filter(pk=client.parceiro_id, ativo=True).first()
    elif parceiro_id_raw:
        if not parceiro_id_raw.isdigit():
            return JsonResponse({"message": "parceiro_id inválido."}, status=400)
        parceiro = Parceiro.objects.filter(pk=int(parceiro_id_raw), ativo=True).first()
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
@require_http_methods(["GET", "POST"])
def parceiros_collection_view(request):
    header_key = request.headers.get("X-API-KEY")
    ok, msg, client = validar_api_key(header_key)
    if not ok or client is None:
        return JsonResponse({"message": msg}, status=401)

    if request.method == "GET":
        if client.parceiro_id is not None:
            qs = Parceiro.objects.filter(pk=client.parceiro_id)
        elif not _eh_chave_admin(request, client):
            return JsonResponse(
                {"message": "Acesso restrito a administradores."},
                status=403,
            )
        else:
            qs = Parceiro.objects.order_by("id")

        resultados = [_serializar_parceiro(p) for p in qs]
        return JsonResponse(
            {"resultados": resultados, "total": len(resultados)},
            status=200,
        )

    if client.parceiro_id is not None or not _eh_chave_admin(request, client):
        return JsonResponse(
            {"message": "Apenas administradores podem criar parceiros."},
            status=403,
        )

    body = _parse_json_body(request)
    if body is None:
        return JsonResponse({"message": "JSON inválido."}, status=400)

    nome = (body.get("nome_fantasia") or body.get("nome") or body.get("razao_social") or "").strip()
    if not nome:
        return JsonResponse({"message": "Informe nome_fantasia ou razao_social."}, status=400)

    login = (body.get("login") or "").strip()
    if not login:
        return JsonResponse({"message": "Informe o login do parceiro."}, status=400)

    fields = {f.name for f in Parceiro._meta.fields}
    dados = {}
    mapa = {
        "razao_social": (body.get("razao_social") or nome).strip(),
        "nome_fantasia": nome,
        "cnpj": (body.get("cnpj") or "").strip(),
        "endereco": (body.get("endereco") or "").strip(),
        "cidade": (body.get("cidade") or "").strip(),
        "cep": (body.get("cep") or "").strip(),
        "estado": (body.get("estado") or "").strip().upper(),
        "telefone": (body.get("telefone") or "").strip(),
        "whatsapp": (body.get("whatsapp") or "").strip(),
        "responsavel": (body.get("responsavel") or "").strip(),
        "telefone_responsavel": (body.get("telefone_responsavel") or "").strip(),
        "email": (body.get("email") or "").strip(),
        "login": login,
        "limite_credito": _to_decimal(body.get("limite_credito", "0.00")),
        "ativo": bool(body.get("ativo", True)),
    }
    for k, v in mapa.items():
        if k in fields:
            dados[k] = v

    parceiro = Parceiro(**dados)
    senha_inicial = (body.get("senha") or body.get("nova_senha") or "").strip()
    if senha_inicial and hasattr(parceiro, "set_senha"):
        parceiro.set_senha(senha_inicial)

    try:
        parceiro.save()
    except IntegrityError as exc:
        return JsonResponse({"message": f"Conflito ao criar parceiro: {exc}"}, status=409)

    resp = _serializar_parceiro(parceiro)
    if bool(body.get("gerar_api_key", False)):
        raw_key, chave = _gerar_chave_parceiro(parceiro)
        resp["api_key"] = raw_key
        resp["api_key_info"] = _serializar_api_key(chave)

    return JsonResponse(resp, status=201)


@csrf_exempt
@require_http_methods(["GET", "PATCH", "PUT"])
def parceiro_item_view(request, parceiro_id: int):
    header_key = request.headers.get("X-API-KEY")
    ok, msg, client = validar_api_key(header_key)
    if not ok or client is None:
        return JsonResponse({"message": msg}, status=401)

    parceiro = Parceiro.objects.filter(pk=parceiro_id).first()
    if parceiro is None:
        return JsonResponse({"message": "Parceiro não encontrado."}, status=404)

    if client.parceiro_id is not None and client.parceiro_id != parceiro.id:
        return JsonResponse(
            {"message": "Esta API Key não pertence ao parceiro solicitado."},
            status=403,
        )

    if request.method == "GET":
        return JsonResponse(_serializar_parceiro(parceiro), status=200)

    if client.parceiro_id is None and not _eh_chave_admin(request, client):
        return JsonResponse(
            {"message": "Acesso restrito a administradores."},
            status=403,
        )

    body = _parse_json_body(request)
    if body is None:
        return JsonResponse({"message": "JSON inválido."}, status=400)

    fields = {f.name for f in Parceiro._meta.fields}
    update_fields = []

    for campo in (
        "razao_social",
        "nome_fantasia",
        "cnpj",
        "endereco",
        "cidade",
        "cep",
        "estado",
        "telefone",
        "whatsapp",
        "responsavel",
        "telefone_responsavel",
        "email",
        "login",
    ):
        if campo in body and campo in fields:
            val = (body.get(campo) or "").strip()
            if campo == "estado":
                val = val.upper()
            setattr(parceiro, campo, val)
            update_fields.append(campo)

    if "limite_credito" in body and "limite_credito" in fields:
        parceiro.limite_credito = _to_decimal(body.get("limite_credito"))
        update_fields.append("limite_credito")

    if "ativo" in body and "ativo" in fields:
        parceiro.ativo = bool(body.get("ativo"))
        update_fields.append("ativo")

    nova_senha = (body.get("nova_senha") or "").strip()
    if nova_senha and client.parceiro_id is None and _eh_chave_admin(request, client):
        parceiro.set_senha(nova_senha)
        campo_senha = _campo_senha_parceiro(parceiro)
        if campo_senha:
            update_fields.append(campo_senha)

    try:
        if update_fields:
            parceiro.save(update_fields=list(dict.fromkeys(update_fields)))
        else:
            parceiro.save()
    except IntegrityError as exc:
        return JsonResponse({"message": f"Conflito ao atualizar parceiro: {exc}"}, status=409)

    return JsonResponse(_serializar_parceiro(parceiro), status=200)


@csrf_exempt
@require_POST
def admin_parceiro_definir_senha_view(request, parceiro_id: int):
    _, err = _exigir_auth_admin(request)
    if err is not None:
        return err

    parceiro = Parceiro.objects.filter(pk=parceiro_id).first()
    if parceiro is None:
        return JsonResponse({"message": "Parceiro não encontrado."}, status=404)

    body = _parse_json_body(request)
    if body is None:
        return JsonResponse({"message": "JSON inválido."}, status=400)

    nova_senha = (body.get("nova_senha") or body.get("senha") or "").strip()
    if len(nova_senha) < 6:
        return JsonResponse(
            {"message": "A nova senha deve ter pelo menos 6 caracteres."},
            status=400,
        )

    parceiro.set_senha(nova_senha)
    campo_senha = _campo_senha_parceiro(parceiro)
    if campo_senha:
        parceiro.save(update_fields=[campo_senha])
    else:
        parceiro.save()

    return JsonResponse({"message": "Senha do parceiro redefinida com sucesso!"}, status=200)


@csrf_exempt
@require_http_methods(["GET", "POST"])
def admin_parceiro_api_keys_view(request, parceiro_id: int):
    _, err = _exigir_auth_admin(request)
    if err is not None:
        return err

    parceiro = Parceiro.objects.filter(pk=parceiro_id).first()
    if parceiro is None:
        return JsonResponse({"message": "Parceiro não encontrado."}, status=404)

    if request.method == "GET":
        chaves = ApiClientKey.objects.filter(parceiro=parceiro).order_by("-id")
        resultados = [_serializar_api_key(c) for c in chaves]
        return JsonResponse({"resultados": resultados, "total": len(resultados)}, status=200)

    body = _parse_json_body(request)
    if body is None:
        return JsonResponse({"message": "JSON inválido."}, status=400)

    raw_key, chave = _gerar_chave_parceiro(parceiro, body.get("nome_cliente"))
    return JsonResponse(
        {
            "message": "API Key gerada com sucesso! Copie agora, não será exibida novamente.",
            "api_key": raw_key,
            "chave": _serializar_api_key(chave),
        },
        status=201,
    )


@csrf_exempt
@require_POST
def admin_parceiro_api_key_acao_view(request, parceiro_id: int, acao: str):
    _, err = _exigir_auth_admin(request)
    if err is not None:
        return err

    parceiro = Parceiro.objects.filter(pk=parceiro_id).first()
    if parceiro is None:
        return JsonResponse({"message": "Parceiro não encontrado."}, status=404)

    body = _parse_json_body(request)
    if body is None:
        return JsonResponse({"message": "JSON inválido."}, status=400)

    acao_norm = (acao or "").strip().lower()
    if acao_norm == "gerar":
        raw_key, chave = _gerar_chave_parceiro(parceiro, body.get("nome_cliente"))
        return JsonResponse(
            {
                "message": "API Key gerada com sucesso! Copie agora, não será exibida novamente.",
                "api_key": raw_key,
                "chave": _serializar_api_key(chave),
            },
            status=201,
        )

    key_id = body.get("key_id") or request.GET.get("key_id")
    qs = ApiClientKey.objects.filter(parceiro=parceiro)
    if key_id:
        chave = qs.filter(pk=key_id).first()
    else:
        chave = qs.filter(ativo=True).order_by("-id").first() or qs.order_by("-id").first()

    if chave is None:
        return JsonResponse({"message": "API Key não encontrada para o parceiro."}, status=404)

    agora = timezone.now()
    if acao_norm == "revogar":
        chave.ativo = False
        chave.atualizado_em = agora
        chave.save(update_fields=["ativo", "atualizado_em"])
        return JsonResponse(
            {"message": "API Key revogada com sucesso!", "chave": _serializar_api_key(chave)},
            status=200,
        )

    if acao_norm == "ativar":
        chave.ativo = True
        chave.atualizado_em = agora
        chave.save(update_fields=["ativo", "atualizado_em"])
        return JsonResponse(
            {"message": "API Key ativada com sucesso!", "chave": _serializar_api_key(chave)},
            status=200,
        )

    if acao_norm == "rotacionar":
        raw_key = f"ds_live_{secrets.token_urlsafe(24)}"
        chave.chave_hash = ApiClientKey.hash_key(raw_key)
        chave.prefixo = raw_key[:12]
        chave.ativo = True
        chave.atualizado_em = agora
        chave.save(update_fields=["chave_hash", "prefixo", "ativo", "atualizado_em"])
        return JsonResponse(
            {
                "message": "API Key rotacionada com sucesso! Copie agora, não será exibida novamente.",
                "api_key": raw_key,
                "chave": _serializar_api_key(chave),
            },
            status=200,
        )

    return JsonResponse({"message": "Ação inválida."}, status=400)


@csrf_exempt
@require_POST
def trocar_senha_view(request):
    header_key = request.headers.get("X-API-KEY")
    ok, msg, client = validar_api_key(header_key)
    if not ok or client is None:
        return JsonResponse({"message": msg}, status=401)

    body = _parse_json_body(request)
    if body is None:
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
        client.atualizado_em = timezone.now()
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