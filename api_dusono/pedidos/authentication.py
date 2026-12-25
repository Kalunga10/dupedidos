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
        registro = qs.filter(prefixo=prefixo).first() or qs.first() if prefixo else qs.first()

        if registro is None:
            raise AuthenticationFailed("API Key inválida.")

        if registro.expira_em and registro.expira_em <= timezone.now():
            raise AuthenticationFailed("API Key expirada.")

        escopo_atual = str(getattr(registro, "escopo", "") or "").strip().upper()
        escopo_admin = str(getattr(ApiClientKey, "ESCOPO_ADMIN", "ADMIN")).strip().upper()
        escopo_conf = str(getattr(ApiClientKey, "ESCOPO_CONFERENTE", "CONFERENTE")).strip().upper()

        is_internal_key = bool(
            getattr(registro, "is_admin", False)
            or (
                escopo_atual in {escopo_admin, escopo_conf, "ADMIN", "CONFERENTE"}
                and registro.parceiro_id is None
            )
        )

        parceiro = registro.parceiro
        if not is_internal_key:
            if parceiro is None or not parceiro.ativo:
                raise AuthenticationFailed("Parceiro inativo.")

        ApiClientKey.objects.filter(pk=registro.pk).update(ultimo_uso=timezone.now())

        request.parceiro = parceiro
        request.api_client_key = registro
        user = getattr(parceiro, "user", None) if parceiro is not None else None
        return (user, registro)
