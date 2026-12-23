import hashlib
import re
import secrets
from decimal import Decimal
from django.contrib.auth.hashers import check_password, make_password
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


def somente_digitos(valor: str) -> str:
    return re.sub(r"\D", "", valor or "")


class Parceiro(models.Model):
    razao_social = models.CharField(max_length=160)
    nome_fantasia = models.CharField(max_length=160, blank=True)
    cnpj = models.CharField(
        max_length=18,
        unique=True,
        help_text="CNPJ da empresa (somente dígitos ou formatado).",
    )

    endereco = models.CharField(max_length=180, blank=True)
    cidade = models.CharField(max_length=100, blank=True)
    cep = models.CharField(max_length=10, blank=True)
    estado = models.CharField(max_length=2, blank=True)

    telefone = models.CharField(max_length=25, blank=True)
    whatsapp = models.CharField(max_length=25, blank=True)

    responsavel = models.CharField(max_length=140, blank=True)
    telefone_responsavel = models.CharField(max_length=25, blank=True)

    email = models.EmailField(blank=True)
    login = models.CharField(max_length=100, unique=True)
    senha = models.CharField(
        max_length=128,
        help_text="Armazenada com hash seguro (PBKDF2/Argon2 do Django).",
    )

    limite_credito = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        help_text="Limite em dinheiro (R$).",
    )

    ativo = models.BooleanField(default=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Parceiro"
        verbose_name_plural = "Parceiros"
        ordering = ["razao_social"]
        indexes = [
            models.Index(fields=["ativo", "estado", "cidade"]),
        ]

    def __str__(self) -> str:
        nome = self.nome_fantasia.strip() or self.razao_social.strip()
        return f"{nome} ({self.cnpj})"

    def set_senha(self, senha_plana: str) -> None:
        self.senha = make_password(senha_plana)

    def verificar_senha(self, senha_plana: str) -> bool:
        if not self.senha:
            return False
        return check_password(senha_plana, self.senha)

    def clean(self) -> None:
        cnpj_limpo = somente_digitos(self.cnpj)
        if len(cnpj_limpo) != 14:
            raise ValidationError({"cnpj": "Informe um CNPJ válido com 14 dígitos."})
        self.cnpj = cnpj_limpo
        self.estado = (self.estado or "").strip().upper()
        self.cep = somente_digitos(self.cep)
        self.telefone = somente_digitos(self.telefone)
        self.whatsapp = somente_digitos(self.whatsapp)
        self.telefone_responsavel = somente_digitos(self.telefone_responsavel)
        self.login = (self.login or "").strip().lower()

    def save(self, *args, **kwargs) -> None:
        self.cnpj = somente_digitos(self.cnpj)
        self.estado = (self.estado or "").strip().upper()
        self.cep = somente_digitos(self.cep)
        self.telefone = somente_digitos(self.telefone)
        self.whatsapp = somente_digitos(self.whatsapp)
        self.telefone_responsavel = somente_digitos(self.telefone_responsavel)
        self.login = (self.login or "").strip().lower()

        if self.senha and not self.senha.startswith(("pbkdf2_", "argon2$", "bcrypt$")):
            self.set_senha(self.senha)

        super().save(*args, **kwargs)

    def gerar_api_key(self, nome_cliente: str = "", expira_em=None):
        """Atalho para gerar uma nova API Key vinculada a este parceiro."""
        nome = nome_cliente.strip() or (self.nome_fantasia.strip() or self.razao_social.strip())
        return ApiClientKey.gerar_para_parceiro(
            parceiro=self,
            nome_cliente=nome,
            expira_em=expira_em,
        )


class ApiClientKey(models.Model):
    parceiro = models.ForeignKey(
        Parceiro,
        on_delete=models.CASCADE,
        related_name="api_keys",
        null=True,
        blank=True,
    )
    nome_cliente = models.CharField(max_length=120)
    prefixo = models.CharField(max_length=16, db_index=True, blank=True)
    chave_hash = models.CharField(max_length=64, blank=True)
    ativo = models.BooleanField(default=True)
    expira_em = models.DateTimeField(null=True, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    ultimo_uso = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Chave de Cliente"
        verbose_name_plural = "Chaves de Clientes"

    def __str__(self) -> str:
        return f"{self.nome_cliente} ({self.prefixo}...)"

    @staticmethod
    def gerar_chave_bruta(prefixo_ambiente: str = "ds_live") -> str:
        return f"{prefixo_ambiente}_{secrets.token_urlsafe(24)}"

    @staticmethod
    def hash_key(raw_key: str) -> str:
        return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()

    @classmethod
    def gerar_para_parceiro(
        cls,
        parceiro: Parceiro | None,
        nome_cliente: str,
        expira_em=None,
        prefixo_ambiente: str = "ds_live",
    ):
        """Cria o registro com hash no banco e devolve (instancia, chave_bruta)."""
        raw_key = cls.gerar_chave_bruta(prefixo_ambiente=prefixo_ambiente)
        instancia = cls(
            parceiro=parceiro,
            nome_cliente=nome_cliente.strip(),
            prefixo=raw_key[:12],
            chave_hash=cls.hash_key(raw_key),
            ativo=True,
            expira_em=expira_em,
        )
        instancia.save()
        return instancia, raw_key

    def rotacionar_chave(self, prefixo_ambiente: str = "ds_live") -> str:
        """Gera uma nova chave para este mesmo registro e devolve a chave em texto puro."""
        raw_key = self.gerar_chave_bruta(prefixo_ambiente=prefixo_ambiente)
        self.prefixo = raw_key[:12]
        self.chave_hash = self.hash_key(raw_key)
        self.ativo = True
        self.save(update_fields=["prefixo", "chave_hash", "ativo"])
        return raw_key

    def save(self, *args, **kwargs) -> None:
        if not self.chave_hash:
            raw_key = self.gerar_chave_bruta()
            self.prefixo = raw_key[:12]
            self.chave_hash = self.hash_key(raw_key)
            self._chave_gerada_temporaria = raw_key
        elif self.prefixo:
            self.prefixo = self.prefixo[:16]
        super().save(*args, **kwargs)

    def esta_valida(self) -> bool:
        if not self.ativo:
            return False
        if self.parceiro is not None and not self.parceiro.ativo:
            return False
        if self.expira_em and timezone.now() >= self.expira_em:
            return False
        return True