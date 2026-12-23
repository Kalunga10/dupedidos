import json
from contas.models import ApiClientKey
from .models import HistoricoEvento
from .services import registrar_historico


class HistoricoApiMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Lê o body antes da view consumir o stream (se for JSON)
        usuario_informado = ""
        if request.content_type and "application/json" in request.content_type and request.body:
            try:
                body = json.loads(request.body.decode("utf-8"))
                if isinstance(body, dict):
                    usuario_informado = str(
                        body.get("usuario") or body.get("email") or body.get("login") or ""
                    ).strip()
            except (ValueError, UnicodeDecodeError):
                pass

        if not usuario_informado:
            usuario_informado = str(
                request.GET.get("usuario") or request.GET.get("email") or ""
            ).strip()

        response = self.get_response(request)

        if request.path.startswith("/api/") and (
            request.method in ("POST", "PUT", "PATCH", "DELETE")
            or response.status_code >= 400
        ):
            status = (
                HistoricoEvento.Status.SUCESSO
                if 200 <= response.status_code < 400
                else (
                    HistoricoEvento.Status.NEGADO
                    if response.status_code in (401, 403)
                    else HistoricoEvento.Status.FALHA
                )
            )

            # Tenta pegar o que a própria view pode ter anexado no request
            api_client = getattr(request, "api_client", None)
            parceiro = getattr(request, "parceiro", None)

            # Se a view não anexou, busca pelo header X-API-KEY
            if api_client is None:
                raw_key = (request.headers.get("X-API-KEY") or "").strip()
                if raw_key:
                    key_hash = ApiClientKey.hash_key(raw_key)
                    api_client = (
                        ApiClientKey.objects.select_related("parceiro")
                        .filter(chave_hash=key_hash)
                        .first()
                    )

            if parceiro is None and api_client is not None:
                parceiro = api_client.parceiro

            if not usuario_informado and parceiro is not None:
                usuario_informado = parceiro.email or parceiro.login or ""

            registrar_historico(
                acao="requisicao_api",
                request=request,
                parceiro=parceiro,
                api_client=api_client,
                usuario_informado=usuario_informado,
                recurso="api_v1",
                status=status,
                codigo_http=response.status_code,
                mensagem=f"{request.method} {request.path}",
            )

        return response