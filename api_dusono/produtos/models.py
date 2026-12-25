from django.db import models


class TipoProduto(models.Model):
    nome = models.CharField(max_length=80, unique=True)
    ativo = models.BooleanField(default=True)
    atualizado_por = models.CharField(max_length=160, blank=True, default="")
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nome"]
        verbose_name = "Tipo de produto"
        verbose_name_plural = "Tipos de produto"

    def __str__(self) -> str:
        return self.nome


class Produto(models.Model):
    CATEGORIA_OURO = "OURO"
    CATEGORIA_PRATA = "PRATA"
    CATEGORIA_BRONZE = "BRONZE"

    CATEGORIA_CHOICES = [
        (CATEGORIA_OURO, "Ouro"),
        (CATEGORIA_PRATA, "Prata"),
        (CATEGORIA_BRONZE, "Bronze"),
    ]

    codigo = models.CharField(max_length=40, unique=True)
    nome = models.CharField(max_length=160)
    tipo = models.ForeignKey(
        TipoProduto,
        on_delete=models.PROTECT,
        related_name="produtos",
        blank=True,
        null=True,
    )
    categoria = models.CharField(
        max_length=20,
        choices=CATEGORIA_CHOICES,
        default=CATEGORIA_PRATA,
    )
    descricao = models.TextField(blank=True, default="")
    imagem = models.ImageField(upload_to="produtos/%Y/%m/", blank=True, null=True)
    preco_unitario = models.DecimalField(max_digits=12, decimal_places=2)
    estoque = models.PositiveIntegerField(default=0)
    ativo = models.BooleanField(default=True)
    atualizado_por = models.CharField(max_length=160, blank=True, default="")
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nome"]

    def __str__(self) -> str:
        return f"{self.codigo} - {self.nome}"