from .models import HistoricoEvento


def _obter_ip(request) -> str | None:
    if request is None:
        return None
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    if xff:
        return xff.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def registrar_historico(
    *,
    acao: str,
    request=None,
    parceiro=None,
    api_client=None,
    usuario_informado: str = "",
    recurso: str = "",
    status: str = HistoricoEvento.Status.SUCESSO,
    codigo_http: int = 200,
    mensagem: str = "",
    detalhes: dict | None = None,
    origem: str = HistoricoEvento.Origem.API,
):
    try:
        ua = ""
        metodo = ""
        caminho = ""
        if request is not None:
            ua = (request.headers.get("User-Agent") or "")[:255]
            metodo = request.method or ""
            caminho = (request.path or "")[:255]

        HistoricoEvento.objects.create(
            parceiro=parceiro,
            api_client=api_client,
            usuario_informado=(usuario_informado or "")[:160],
            acao=acao[:80],
            recurso=recurso[:80],
            metodo_http=metodo[:10],
            caminho=caminho,
            status=status,
            codigo_http=codigo_http,
            mensagem=(mensagem or "")[:255],
            detalhes=detalhes or {},
            ip_origem=_obter_ip(request),
            user_agent=ua,
            origem=origem,
        )
    except Exception:
        pass