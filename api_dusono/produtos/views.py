import json
from decimal import Decimal, InvalidOperation
from django.db import IntegrityError
from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from contas.auth_client import validar_api_key
from contas.models import ApiClientKey
from .models import Produto


def _tem_campo(model, nome: str) -> bool:
    return any(f.name == nome for f in model._meta.fields)


def _is_admin_client(client: ApiClientKey, request) -> bool:
    if getattr(client, "is_admin", False):
        return True
    if getattr(client, "escopo", None) == ApiClientKey.ESCOPO_ADMIN and getattr(client, "parceiro_id", None) is None:
        return True
    user = getattr(request, "user", None)
    return bool(
        user is not None
        and getattr(user, "is_authenticated", False)
        and (getattr(user, "is_staff", False) or getattr(user, "is_superuser", False))
    )


def _serializar_produto(p: Produto, request=None) -> dict:
    imagem_url = None
    if getattr(p, "imagem", None):
        try:
            url = p.imagem.url
            imagem_url = request.build_absolute_uri(url) if request is not None else url
        except ValueError:
            imagem_url = None

    return {
        "id": p.id,
        "codigo": p.codigo,
        "nome": p.nome,
        "categoria": p.categoria,
        "descricao": p.descricao,
        "preco_unitario": str(p.preco_unitario),
        "estoque": p.estoque,
        "ativo": p.ativo,
        "imagem_url": imagem_url,
        "atualizado_por": p.atualizado_por,
    }


def _parse_decimal(valor, padrao=None):
    if valor is None or valor == "":
        return padrao
    texto = str(valor).strip().replace("R$", "").replace(" ", "")
    if "," in texto and "." in texto:
        texto = texto.replace(".", "").replace(",", ".")
    elif "," in texto:
        texto = texto.replace(",", ".")
    return Decimal(texto)


def _parse_bool(valor, padrao: bool = True) -> bool:
    if isinstance(valor, bool):
        return valor
    if isinstance(valor, (int, float)):
        return bool(valor)
    if isinstance(valor, str):
        normalizado = valor.strip().lower()
        if normalizado in ("true", "1", "sim", "yes", "on"):
            return True
        if normalizado in ("false", "0", "nao", "não", "no", "off"):
            return False
    return padrao


def _resolver_autor(client, body: dict | None = None) -> str:
    if isinstance(body, dict):
        informado = (
            body.get("atualizado_por")
            or body.get("usuario")
            or body.get("email")
            or ""
        ).strip()
        if informado:
            return informado[:160]

    parceiro = getattr(client, "parceiro", None)
    if parceiro is not None:
        autor = (
            getattr(parceiro, "responsavel", "")
            or getattr(parceiro, "email", "")
            or getattr(parceiro, "login", "")
            or ""
        ).strip()
        if autor:
            return autor[:160]

    return str(getattr(client, "nome_cliente", "") or "api")[:160]


@csrf_exempt
def produtos_collection_view(request):
    header_key = (request.headers.get("X-API-KEY") or "").strip()
    ok, msg, client = validar_api_key(header_key)
    if not ok or client is None:
        return JsonResponse({"message": msg}, status=401)

    request.api_client = client
    request.parceiro = client.parceiro

    if request.method == "GET":
        qs = Produto.objects.all()
        if request.GET.get("todos") != "1":
            qs = qs.filter(ativo=True)

        busca = (request.GET.get("q") or "").strip()
        if busca:
            qs = qs.filter(
                Q(codigo__icontains=busca)
                | Q(nome__icontains=busca)
                | Q(categoria__icontains=busca)
            )

        return JsonResponse(
            {"produtos": [_serializar_produto(p, request) for p in qs]},
            status=200,
        )

    if request.method == "POST":
        if not _is_admin_client(client, request):
            return JsonResponse(
                {"message": "Apenas credenciais administrativas podem cadastrar produtos."},
                status=403,
            )

        try:
            body = json.loads(request.body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return JsonResponse({"message": "JSON inválido."}, status=400)

        if not isinstance(body, dict):
            return JsonResponse({"message": "Corpo JSON deve ser um objeto."}, status=400)

        codigo = (body.get("codigo") or "").strip()
        nome = (body.get("nome") or "").strip()
        categoria = (body.get("categoria") or "").strip()
        descricao = (body.get("descricao") or "").strip()
        ativo = _parse_bool(body.get("ativo", True), padrao=True)

        if not codigo or not nome:
            return JsonResponse(
                {"message": "Informe 'codigo' e 'nome' do produto."},
                status=400,
            )
        if len(codigo) > 40:
            return JsonResponse({"message": "Código excede 40 caracteres."}, status=400)
        if len(nome) > 160:
            return JsonResponse({"message": "Nome excede 160 caracteres."}, status=400)
        if len(categoria) > 80:
            return JsonResponse({"message": "Categoria excede 80 caracteres."}, status=400)

        try:
            preco = _parse_decimal(body.get("preco_unitario"))
            if preco is None or preco < 0:
                return JsonResponse({"message": "Preço unitário inválido."}, status=400)
            estoque = int(body.get("estoque", 0))
            if estoque < 0:
                return JsonResponse({"message": "Estoque não pode ser negativo."}, status=400)
        except (InvalidOperation, TypeError, ValueError):
            return JsonResponse({"message": "Preço ou estoque inválido."}, status=400)

        autor = _resolver_autor(client, body)

        try:
            produto = Produto.objects.create(
                codigo=codigo,
                nome=nome,
                categoria=categoria,
                descricao=descricao,
                preco_unitario=preco,
                estoque=estoque,
                ativo=ativo,
                atualizado_por=autor,
            )
        except IntegrityError:
            return JsonResponse(
                {"message": f"Já existe um produto com o código '{codigo}'."},
                status=409,
            )

        return JsonResponse(
            {"message": "Produto cadastrado com sucesso!", "produto": _serializar_produto(produto, request)},
            status=201,
        )

    return JsonResponse({"message": "Método não permitido."}, status=405)


@csrf_exempt
def produto_detail_view(request, produto_id: int):
    header_key = (request.headers.get("X-API-KEY") or "").strip()
    ok, msg, client = validar_api_key(header_key)
    if not ok or client is None:
        return JsonResponse({"message": msg}, status=401)

    request.api_client = client
    request.parceiro = client.parceiro

    produto = Produto.objects.filter(pk=produto_id).first()
    if produto is None:
        return JsonResponse({"message": "Produto não encontrado."}, status=404)

    if request.method == "GET":
        return JsonResponse({"produto": _serializar_produto(produto, request)}, status=200)

    if request.method in ("PUT", "PATCH"):
        if not _is_admin_client(client, request):
            return JsonResponse(
                {"message": "Apenas credenciais administrativas podem alterar produtos."},
                status=403,
            )

        try:
            body = json.loads(request.body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return JsonResponse({"message": "JSON inválido."}, status=400)

        if not isinstance(body, dict):
            return JsonResponse({"message": "Corpo JSON deve ser um objeto."}, status=400)

        campos = []
        if "codigo" in body:
            codigo = (body.get("codigo") or "").strip()
            if not codigo:
                return JsonResponse({"message": "Código não pode ficar vazio."}, status=400)
            if len(codigo) > 40:
                return JsonResponse({"message": "Código excede 40 caracteres."}, status=400)
            produto.codigo = codigo
            campos.append("codigo")

        if "nome" in body:
            nome = (body.get("nome") or "").strip()
            if not nome:
                return JsonResponse({"message": "Nome não pode ficar vazio."}, status=400)
            if len(nome) > 160:
                return JsonResponse({"message": "Nome excede 160 caracteres."}, status=400)
            produto.nome = nome
            campos.append("nome")

        if "categoria" in body:
            categoria = (body.get("categoria") or "").strip()
            if len(categoria) > 80:
                return JsonResponse({"message": "Categoria excede 80 caracteres."}, status=400)
            produto.categoria = categoria
            campos.append("categoria")

        if "descricao" in body:
            produto.descricao = (body.get("descricao") or "").strip()
            campos.append("descricao")

        if "preco_unitario" in body:
            try:
                preco = _parse_decimal(body.get("preco_unitario"))
                if preco is None or preco < 0:
                    return JsonResponse({"message": "Preço unitário inválido."}, status=400)
                produto.preco_unitario = preco
                campos.append("preco_unitario")
            except (InvalidOperation, TypeError, ValueError):
                return JsonResponse({"message": "Preço unitário inválido."}, status=400)

        if "estoque" in body:
            try:
                estoque = int(body.get("estoque"))
                if estoque < 0:
                    return JsonResponse({"message": "Estoque não pode ser negativo."}, status=400)
                produto.estoque = estoque
                campos.append("estoque")
            except (TypeError, ValueError):
                return JsonResponse({"message": "Estoque inválido."}, status=400)

        if "ativo" in body:
            produto.ativo = _parse_bool(body.get("ativo"), padrao=produto.ativo)
            campos.append("ativo")

        produto.atualizado_por = _resolver_autor(client, body)
        campos.append("atualizado_por")
        if _tem_campo(Produto, "atualizado_em"):
            produto.atualizado_em = timezone.now()
            campos.append("atualizado_em")

        try:
            produto.save(update_fields=campos)
        except IntegrityError:
            return JsonResponse(
                {"message": f"Já existe um produto com o código '{produto.codigo}'."},
                status=409,
            )

        return JsonResponse(
            {"message": "Produto atualizado com sucesso!", "produto": _serializar_produto(produto, request)},
            status=200,
        )

    return JsonResponse({"message": "Método não permitido."}, status=405)