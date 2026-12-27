from django.utils import timezone
from .models import ApiClientKey


def validar_api_key(raw_key: str | None):
    key = (raw_key or "").strip()
    if not key:
        return False, "API Key não informada.", None

    key_hash = ApiClientKey.hash_key(key)
    agora = timezone.now()

    client = (
        ApiClientKey.objects.select_related("parceiro")
        .filter(chave_hash=key_hash, ativo=True)
        .first()
    )
    if client is None:
        return False, "API Key inválida ou inativa.", None

    if client.expira_em is not None and client.expira_em <= agora:
        return False, "API Key expirada.", None

    if client.parceiro_id is not None and (
        client.parceiro is None or not client.parceiro.ativo
    ):
        return False, "Parceiro vinculado à API Key está inativo.", None

    if (
        getattr(client, "escopo", None) == ApiClientKey.ESCOPO_PARCEIRO
        and client.parceiro_id is None
    ):
        return False, "API Key de parceiro sem loja vinculada.", None

    ApiClientKey.objects.filter(pk=client.pk, ativo=True).update(ultimo_uso=agora)
    return True, "API Key válida.", client