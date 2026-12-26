import json
from decimal import Decimal, InvalidOperation

from django.db import IntegrityError
from django.db.models import Q
from django.db.models.deletion import ProtectedError
from django.http import JsonResponse
from django.http.multipartparser import MultiPartParser, MultiPartParserError
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from contas.auth_client import validar_api_key
from contas.models import ApiClientKey
from .models import Produto, TipoProduto

CATEGORIAS_PERMITIDAS = {"OURO", "PRATA", "BRONZE"}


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


def _serializar_tipo(t: TipoProduto) -> dict:
    return {
        "id": t.id,
        "nome": t.nome,
        "ativo": t.ativo,
        "atualizado_por": t.atualizado_por,
    }


def _serializar_produto(p: Produto, request=None) -> dict:
    imagem_url = None
    if getattr(p, "imagem", None):
        try:
            url = p.imagem.url
            imagem_url = request.build_absolute_uri(url) if request is not None else url
        except ValueError:
            imagem_url = None

    tipo_obj = getattr(p, "tipo", None)
    tipo_nome = tipo_obj.nome if tipo_obj is not None else ""

    return {
        "id": p.id,
        "codigo": p.codigo,
        "nome": p.nome,
        "tipo": tipo_nome,
        "tipo_nome": tipo_nome,
        "tipo_id": tipo_obj.id if tipo_obj is not None else None,
        "categoria": p.categoria,
        "descricao": p.descricao,
        "preco_unitario": str(p.preco_unitario),
        "estoque": p.estoque,
        "ativo": p.ativo,
        "imagem_url": imagem_url,
        "atualizado_por": p.atualizado_por,
    }


def _parse_categoria(valor, padrao: str | None = "PRATA") -> str | None:
    if valor is None:
        return padrao
    texto = str(valor).strip().upper()
    if texto == "BROZE":
        texto = "BRONZE"
    if not texto:
        return padrao
    if texto in CATEGORIAS_PERMITIDAS:
        return texto
    return None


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


def _resolver_tipo(body: dict, obrigatorio_se_presente: bool = False):
    """Resolve TipoProduto a partir de tipo_id ou tipo/tipo_nome.
    Retorna (tipo_obj_ou_None, erro_json_ou_None).
    """
    if "tipo_id" in body:
        raw_id = body.get("tipo_id")
        if raw_id in (None, "", "null"):
            return None, None
        try:
            tipo_id = int(raw_id)
        except (TypeError, ValueError):
            return None, JsonResponse({"message": "tipo_id inválido."}, status=400)
        tipo_obj = TipoProduto.objects.filter(pk=tipo_id).first()
        if tipo_obj is None:
            return None, JsonResponse({"message": "Tipo de produto não encontrado."}, status=404)
        return tipo_obj, None

    chave_nome = "tipo" if "tipo" in body else ("tipo_nome" if "tipo_nome" in body else None)
    if chave_nome is None:
        return None, None

    nome = " ".join(str(body.get(chave_nome) or "").strip().split())
    if not nome:
        if obrigatorio_se_presente:
            return None, None
        return None, None

    tipo_obj = TipoProduto.objects.filter(nome__iexact=nome).first()
    if tipo_obj is None:
        tipo_obj = TipoProduto.objects.create(nome=nome[:80], ativo=True)
    return tipo_obj, None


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


def _extrair_dados_e_imagem(request):
    """Retorna (body_dict, imagem_file, erro_response)."""
    content_type = (request.content_type or "").lower()

    if "multipart/form-data" in content_type:
        if request.method == "POST":
            body = {k: v for k, v in request.POST.items()}
            imagem = request.FILES.get("imagem")
            return body, imagem, None

        try:
            parser = MultiPartParser(request.META, request, request.upload_handlers)
            post, files = parser.parse()
        except MultiPartParserError as exc:
            return None, None, JsonResponse({"message": f"Multipart inválido: {exc}"}, status=400)

        body = {k: v for k, v in post.items()}
        imagem = files.get("imagem")
        return body, imagem, None

    try:
        body = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None, None, JsonResponse({"message": "JSON inválido."}, status=400)

    if not isinstance(body, dict):
        return None, None, JsonResponse({"message": "Corpo JSON deve ser um objeto."}, status=400)

    return body, None, None


def _processar_produto_detalhe(request, produto: Produto):
    if request.method == "GET":
        return JsonResponse({"produto": _serializar_produto(produto, request)}, status=200)

    if request.method in ("PUT", "PATCH"):
        if not _is_admin_client(request.api_client, request):
            return JsonResponse(
                {"message": "Apenas credenciais administrativas podem alterar produtos."},
                status=403,
            )

        body, imagem, erro = _extrair_dados_e_imagem(request)
        if erro is not None:
            return erro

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

        if any(k in body for k in ("tipo_id", "tipo", "tipo_nome")):
            tipo_obj, erro_tipo = _resolver_tipo(body, obrigatorio_se_presente=True)
            if erro_tipo is not None:
                return erro_tipo
            produto.tipo = tipo_obj
            campos.append("tipo")

        if "categoria" in body:
            categoria = _parse_categoria(body.get("categoria"), padrao=None)
            if categoria is None:
                return JsonResponse(
                    {"message": "Categoria inválida. Use OURO, PRATA ou BRONZE."},
                    status=400,
                )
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

        if imagem is not None:
            produto.imagem = imagem
            campos.append("imagem")

        produto.atualizado_por = _resolver_autor(request.api_client, body)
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


@csrf_exempt
def tipos_produto_collection_view(request):
    header_key = (request.headers.get("X-API-KEY") or "").strip()
    ok, msg, client = validar_api_key(header_key)
    if not ok or client is None:
        return JsonResponse({"message": msg}, status=401)

    request.api_client = client
    request.parceiro = client.parceiro

    if request.method == "GET":
        qs = TipoProduto.objects.all()
        if request.GET.get("todos") != "1":
            qs = qs.filter(ativo=True)
        return JsonResponse({"tipos": [_serializar_tipo(t) for t in qs]}, status=200)

    if request.method == "POST":
        if not _is_admin_client(client, request):
            return JsonResponse(
                {"message": "Apenas credenciais administrativas podem cadastrar tipos."},
                status=403,
            )

        body, _, erro = _extrair_dados_e_imagem(request)
        if erro is not None:
            return erro

        nome = " ".join(str(body.get("nome") or "").strip().split())
        if not nome:
            return JsonResponse({"message": "Informe o nome do tipo de produto."}, status=400)
        if len(nome) > 80:
            return JsonResponse({"message": "Nome excede 80 caracteres."}, status=400)

        ativo = _parse_bool(body.get("ativo", True), padrao=True)
        autor = _resolver_autor(client, body)

        try:
            tipo = TipoProduto.objects.create(nome=nome, ativo=ativo, atualizado_por=autor)
        except IntegrityError:
            return JsonResponse({"message": f"Já existe um tipo '{nome}'."}, status=409)

        return JsonResponse({"message": "Tipo cadastrado!", "tipo": _serializar_tipo(tipo)}, status=201)

    return JsonResponse({"message": "Método não permitido."}, status=405)


@csrf_exempt
def tipo_produto_detail_view(request, tipo_id: int):
    header_key = (request.headers.get("X-API-KEY") or "").strip()
    ok, msg, client = validar_api_key(header_key)
    if not ok or client is None:
        return JsonResponse({"message": msg}, status=401)

    request.api_client = client
    request.parceiro = client.parceiro

    tipo = TipoProduto.objects.filter(pk=tipo_id).first()
    if tipo is None:
        return JsonResponse({"message": "Tipo de produto não encontrado."}, status=404)

    if request.method == "GET":
        return JsonResponse({"tipo": _serializar_tipo(tipo)}, status=200)

    if request.method in ("PUT", "PATCH"):
        if not _is_admin_client(client, request):
            return JsonResponse(
                {"message": "Apenas credenciais administrativas podem alterar tipos."},
                status=403,
            )

        body, _, erro = _extrair_dados_e_imagem(request)
        if erro is not None:
            return erro

        campos = []
        if "nome" in body:
            nome = " ".join(str(body.get("nome") or "").strip().split())
            if not nome:
                return JsonResponse({"message": "Nome não pode ficar vazio."}, status=400)
            if len(nome) > 80:
                return JsonResponse({"message": "Nome excede 80 caracteres."}, status=400)
            tipo.nome = nome
            campos.append("nome")

        if "ativo" in body:
            tipo.ativo = _parse_bool(body.get("ativo"), padrao=tipo.ativo)
            campos.append("ativo")

        tipo.atualizado_por = _resolver_autor(client, body)
        campos.append("atualizado_por")
        if _tem_campo(TipoProduto, "atualizado_em"):
            tipo.atualizado_em = timezone.now()
            campos.append("atualizado_em")

        try:
            tipo.save(update_fields=campos)
        except IntegrityError:
            return JsonResponse({"message": f"Já existe um tipo '{tipo.nome}'."}, status=409)

        return JsonResponse({"message": "Tipo atualizado!", "tipo": _serializar_tipo(tipo)}, status=200)

    if request.method == "DELETE":
        if not _is_admin_client(client, request):
            return JsonResponse(
                {"message": "Apenas credenciais administrativas podem excluir tipos."},
                status=403,
            )
        try:
            tipo.delete()
        except ProtectedError:
            return JsonResponse(
                {"message": "Não é possível excluir este tipo porque existem produtos vinculados."},
                status=409,
            )
        return JsonResponse({"message": "Tipo excluído com sucesso."}, status=200)

    return JsonResponse({"message": "Método não permitido."}, status=405)


@csrf_exempt
def produtos_collection_view(request):
    header_key = (request.headers.get("X-API-KEY") or "").strip()
    ok, msg, client = validar_api_key(header_key)
    if not ok or client is None:
        return JsonResponse({"message": msg}, status=401)

    request.api_client = client
    request.parceiro = client.parceiro

    if request.method == "GET":
        qs = Produto.objects.select_related("tipo").all()
        if request.GET.get("todos") != "1":
            qs = qs.filter(ativo=True)

        categoria_filtro = (request.GET.get("categoria") or "").strip()
        if categoria_filtro:
            cat_normalizada = _parse_categoria(categoria_filtro, padrao=None)
            if cat_normalizada is None:
                return JsonResponse(
                    {"message": "Categoria inválida. Use OURO, PRATA ou BRONZE."},
                    status=400,
                )
            qs = qs.filter(categoria=cat_normalizada)

        tipo_filtro = (request.GET.get("tipo") or "").strip()
        if tipo_filtro:
            if tipo_filtro.isdigit():
                qs = qs.filter(tipo_id=int(tipo_filtro))
            else:
                qs = qs.filter(tipo__nome__iexact=tipo_filtro)

        busca = (request.GET.get("q") or "").strip()
        if busca:
            qs = qs.filter(
                Q(codigo__icontains=busca)
                | Q(nome__icontains=busca)
                | Q(categoria__icontains=busca)
                | Q(tipo__nome__icontains=busca)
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

        body, imagem, erro = _extrair_dados_e_imagem(request)
        if erro is not None:
            return erro

        codigo = (body.get("codigo") or "").strip()
        nome = (body.get("nome") or "").strip()
        categoria_raw = body.get("categoria")
        categoria = _parse_categoria(categoria_raw, padrao="PRATA")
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
        if categoria is None:
            return JsonResponse(
                {"message": "Categoria inválida. Use OURO, PRATA ou BRONZE."},
                status=400,
            )

        tipo_obj, erro_tipo = _resolver_tipo(body, obrigatorio_se_presente=False)
        if erro_tipo is not None:
            return erro_tipo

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
                tipo=tipo_obj,
                categoria=categoria,
                descricao=descricao,
                preco_unitario=preco,
                estoque=estoque,
                ativo=ativo,
                imagem=imagem,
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

    produto = Produto.objects.select_related("tipo").filter(pk=produto_id).first()
    if produto is None:
        return JsonResponse({"message": "Produto não encontrado."}, status=404)

    return _processar_produto_detalhe(request, produto)


@csrf_exempt
def produto_by_codigo_view(request, codigo: str):
    header_key = (request.headers.get("X-API-KEY") or "").strip()
    ok, msg, client = validar_api_key(header_key)
    if not ok or client is None:
        return JsonResponse({"message": msg}, status=401)

    request.api_client = client
    request.parceiro = client.parceiro

    codigo_limpo = (codigo or "").strip()
    produto = Produto.objects.select_related("tipo").filter(codigo__iexact=codigo_limpo).first()
    if produto is None:
        return JsonResponse({"message": "Produto não encontrado."}, status=404)

    return _processar_produto_detalhe(request, produto)