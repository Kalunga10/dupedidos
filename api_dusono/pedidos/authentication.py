import hashlib
from django.utils import timezone
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed

from contas.models import ApiClientKey


class ApiKeyAuthentication(BaseAuthentication):
    def authenticate(self, request):
        api_key = (request.headers.get("X-API-KEY") or "").strip()
        if not api_key:
            return None

        digest_hex = hashlib.sha256(api_key.encode("utf-8")).hexdigest()
        prefixo = api_key[:12]

        qs = ApiClientKey.objects.select_related("parceiro").filter(
            ativo=True,
            chave_hash=digest_hex,
        )
        if prefixo:
            registro = qs.filter(prefixo=prefixo).first() or qs.first()
        else:
            registro = qs.first()

        if registro is None:
            raise AuthenticationFailed("API Key inválida.")

        if registro.expira_em and registro.expira_em <= timezone.now():
            raise AuthenticationFailed("API Key expirada.")

        parceiro = registro.parceiro
        if parceiro is None or not parceiro.ativo:
            raise AuthenticationFailed("Parceiro inativo.")

        ApiClientKey.objects.filter(pk=registro.pk).update(ultimo_uso=timezone.now())

        request.parceiro = parceiro
        user = getattr(parceiro, "user", None)
        return (user, registro)