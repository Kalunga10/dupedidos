import hashlib
import hmac
from decimal import Decimal
from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import models


class Parceiro(models.Model):
    razao_social = models.CharField(max_length=200)
    nome_fantasia = models.CharField(max_length=200, blank=True, default="")
    cnpj = models.CharField(max_length=20, blank=True, default="")
    endereco = models.CharField(max_length=255, blank=True, default="")
    cidade = models.CharField(max_length=120, blank=True, default="")
    cep = models.CharField(max_length=15, blank=True, default="")
    estado = models.CharField(max_length=2, blank=True, default="")
    telefone = models.CharField(max_length=30, blank=True, default="")
    whatsapp = models.CharField(max_length=30, blank=True, default="")
    responsavel = models.CharField(max_length=150, blank=True, default="")
    telefone_responsavel = models.CharField(max_length=30, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    login = models.CharField(max_length=120, unique=True)
    senha_hash = models.CharField(max_length=255, blank=True, default="")
    limite_credito = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    credito_usado = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    ativo = models.BooleanField(default=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Parceiro"
        verbose_name_plural = "Parceiros"
        ordering = ["id"]

    def __str__(self):
        return self.nome_fantasia or self.razao_social

    def set_senha(self, senha_plana: str) -> None:
        self.senha_hash = make_password(senha_plana or "")

    def verificar_senha(self, senha_plana: str) -> bool:
        if not self.senha_hash or not senha_plana:
            return False
        return check_password(senha_plana, self.senha_hash)


class ApiClientKey(models.Model):
    ESCOPO_PARCEIRO = "parceiro"
    ESCOPO_FABRICA = "fabrica"
    ESCOPO_ADMIN = "admin"
    ESCOPO_CHOICES = (
        (ESCOPO_PARCEIRO, "Parceiro (loja única)"),
        (ESCOPO_FABRICA, "Fábrica (operação interna)"),
        (ESCOPO_ADMIN, "Administrador (multi-loja)"),
    )

    PAPEL_NONE = ""
    PAPEL_CONFERENTE = "conferente"
    PAPEL_GERENTE = "gerente"
    PAPEL_CHOICES = (
        (PAPEL_NONE, "Não aplicável"),
        (PAPEL_CONFERENTE, "Conferente"),
        (PAPEL_GERENTE, "Gerente"),
    )

    nome_cliente = models.CharField(max_length=120)
    prefixo = models.CharField(max_length=16, blank=True, default="")
    chave_hash = models.CharField(max_length=64, unique=True)
    parceiro = models.ForeignKey(
        Parceiro,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="api_keys",
        help_text="Deixe em branco para chaves de fábrica ou administrativas (escopo=fabrica/admin).",
    )
    escopo = models.CharField(
        max_length=20,
        choices=ESCOPO_CHOICES,
        default=ESCOPO_PARCEIRO,
    )
    papel = models.CharField(
        max_length=20,
        choices=PAPEL_CHOICES,
        blank=True,
        default=PAPEL_NONE,
        help_text="Usado quando escopo=fabrica (conferente ou gerente).",
    )
    ativo = models.BooleanField(default=True)
    expira_em = models.DateTimeField(null=True, blank=True)
    ultimo_uso = models.DateTimeField(null=True, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "API Client Key"
        verbose_name_plural = "API Client Keys"
        ordering = ["id"]

    def __str__(self):
        alvo = self.parceiro_id if self.parceiro_id is not None else self.escopo.upper()
        detalhe = f":{self.papel}" if self.papel else ""
        return f"{self.nome_cliente} ({alvo}) [{self.escopo}{detalhe}]"

    @property
    def is_admin(self) -> bool:
        if self.escopo == self.ESCOPO_ADMIN and self.parceiro_id is None:
            return True
        return self.escopo == self.ESCOPO_FABRICA and self.papel == self.PAPEL_GERENTE

    @property
    def is_fabrica(self) -> bool:
        return self.escopo in (self.ESCOPO_FABRICA, self.ESCOPO_ADMIN)

    @property
    def is_conferente(self) -> bool:
        return self.escopo == self.ESCOPO_FABRICA and self.papel in (
            self.PAPEL_CONFERENTE,
            self.PAPEL_GERENTE,
        )

    @property
    def is_gerente(self) -> bool:
        return self.is_admin

    @staticmethod
    def hash_key(raw_key: str) -> str:
        return hashlib.sha256((raw_key or "").strip().encode("utf-8")).hexdigest()

    def verificar_chave(self, raw_key: str) -> bool:
        if not self.ativo or not raw_key:
            return False
        calculado = self.hash_key(raw_key)
        return hmac.compare_digest(self.chave_hash, calculado)


class UsuarioFabrica(models.Model):
    PAPEL_CONFERENTE = ApiClientKey.PAPEL_CONFERENTE
    PAPEL_GERENTE = ApiClientKey.PAPEL_GERENTE
    PAPEL_CHOICES = (
        (PAPEL_CONFERENTE, "Conferente"),
        (PAPEL_GERENTE, "Gerente"),
    )

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="perfil_fabrica",
    )
    papel = models.CharField(
        max_length=20,
        choices=PAPEL_CHOICES,
        default=PAPEL_CONFERENTE,
    )
    ativo = models.BooleanField(default=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Usuário da Fábrica"
        verbose_name_plural = "Usuários da Fábrica"
        ordering = ["id"]

    def __str__(self):
        return f"{self.user.get_username()} ({self.papel})"

    @property
    def is_gerente(self) -> bool:
        return self.ativo and self.papel == self.PAPEL_GERENTE

    @property
    def is_conferente(self) -> bool:
        return self.ativo and self.papel in (self.PAPEL_CONFERENTE, self.PAPEL_GERENTE)