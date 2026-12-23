from django.db import models


class Produto(models.Model):
    codigo = models.CharField(max_length=40, unique=True)
    nome = models.CharField(max_length=160)
    categoria = models.CharField(max_length=80, blank=True, default="")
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