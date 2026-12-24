from contas.models import ApiClientKey, UsuarioFabrica


def _obter_api_client(request):
    client = getattr(request, "api_client_key", None) or getattr(request, "api_client", None)
    if client is None or not getattr(client, "ativo", False):
        return None
    return client


def obter_papel_fabrica(request) -> str | None:
    """
    Retorna 'gerente', 'conferente' ou None (quando for parceiro ou não autenticado).
    Chaves com escopo 'parceiro' nunca recebem privilégios da fábrica.
    """
    client = _obter_api_client(request)
    if client is not None:
        escopo = getattr(client, "escopo", None)
        papel = (getattr(client, "papel", "") or "").strip().lower()

        if escopo == ApiClientKey.ESCOPO_ADMIN and getattr(client, "parceiro_id", None) is None:
            return UsuarioFabrica.PAPEL_GERENTE

        if escopo == ApiClientKey.ESCOPO_FABRICA:
            if papel == UsuarioFabrica.PAPEL_GERENTE:
                return UsuarioFabrica.PAPEL_GERENTE
            if papel == UsuarioFabrica.PAPEL_CONFERENTE:
                return UsuarioFabrica.PAPEL_CONFERENTE
            return UsuarioFabrica.PAPEL_CONFERENTE

    user = getattr(request, "user", None)
    if user is not None and getattr(user, "is_authenticated", False):
        if getattr(user, "is_superuser", False):
            return UsuarioFabrica.PAPEL_GERENTE

        perfil = getattr(user, "perfil_fabrica", None)
        if perfil is not None and getattr(perfil, "ativo", False):
            return perfil.papel

        if getattr(user, "is_staff", False):
            return UsuarioFabrica.PAPEL_GERENTE

    return None


def eh_parceiro_escopado(request) -> bool:
    if obter_papel_fabrica(request) is not None:
        return False

    client = _obter_api_client(request)
    if client is not None:
        return getattr(client, "escopo", None) == ApiClientKey.ESCOPO_PARCEIRO

    return getattr(request, "parceiro", None) is not None


def pode_confirmar_entrega(request) -> bool:
    return obter_papel_fabrica(request) in (
        UsuarioFabrica.PAPEL_CONFERENTE,
        UsuarioFabrica.PAPEL_GERENTE,
    )


def pode_lancar_contagem_acerto(request) -> bool:
    return obter_papel_fabrica(request) in (
        UsuarioFabrica.PAPEL_CONFERENTE,
        UsuarioFabrica.PAPEL_GERENTE,
    )


def pode_fechar_acerto(request) -> bool:
    return obter_papel_fabrica(request) == UsuarioFabrica.PAPEL_GERENTE


def pode_gerir_operacao_fabrica(request) -> bool:
    return obter_papel_fabrica(request) == UsuarioFabrica.PAPEL_GERENTE


def pode_gerir_catalogo_produtos(request) -> bool:
    return obter_papel_fabrica(request) == UsuarioFabrica.PAPEL_GERENTE


def pode_gerir_chaves_e_parceiros(request) -> bool:
    return obter_papel_fabrica(request) == UsuarioFabrica.PAPEL_GERENTE