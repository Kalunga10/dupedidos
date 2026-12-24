from django.utils import timezone
from .models import ApiClientKey


def validar_api_key(raw_key: str | None):
    key = (raw_key or "").strip()
    if not key:
        return False, "API Key não informada.", None

    key_hash = ApiClientKey.hash_key(key)
    client = (
        ApiClientKey.objects.select_related("parceiro")
        .filter(chave_hash=key_hash, ativo=True)
        .first()
    )
    if client is None:
        return False, "API Key inválida ou inativa.", None

    if client.expira_em is not None and client.expira_em <= timezone.now():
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

    ApiClientKey.objects.filter(pk=client.pk).update(ultimo_uso=timezone.now())
    return True, "API Key válida.", client