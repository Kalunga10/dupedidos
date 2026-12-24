import secrets
from django import forms
from django.contrib import admin, messages
from django.utils import timezone
from .models import ApiClientKey, Parceiro, UsuarioFabrica


class ParceiroAdminForm(forms.ModelForm):
    nova_senha = forms.CharField(
        label="Senha (nova ou inicial)",
        required=False,
        widget=forms.PasswordInput(render_value=False),
        help_text=(
            "Obrigatória ao cadastrar um novo parceiro. "
            "Na edição, deixe em branco para manter a senha atual."
        ),
    )

    class Meta:
        model = Parceiro
        exclude = ("senha_hash",)

    def clean(self):
        cleaned_data = super().clean()
        nova_senha = cleaned_data.get("nova_senha")
        if self.instance.pk is None and not nova_senha:
            self.add_error("nova_senha", "Informe uma senha para o novo parceiro.")
        return cleaned_data

    def save(self, commit=True):
        parceiro = super().save(commit=False)
        nova_senha = self.cleaned_data.get("nova_senha")
        if nova_senha:
            parceiro.set_senha(nova_senha)
        if commit:
            parceiro.save()
            self.save_m2m()
        return parceiro


class ApiClientKeyInline(admin.TabularInline):
    model = ApiClientKey
    extra = 0
    fields = (
        "nome_cliente",
        "escopo",
        "papel",
        "prefixo",
        "ativo",
        "expira_em",
        "ultimo_uso",
        "criado_em",
    )
    readonly_fields = ("prefixo", "ultimo_uso", "criado_em")
    can_delete = False
    show_change_link = True


@admin.register(Parceiro)
class ParceiroAdmin(admin.ModelAdmin):
    form = ParceiroAdminForm
    inlines = [ApiClientKeyInline]

    list_display = (
        "razao_social",
        "nome_fantasia",
        "cnpj",
        "cidade",
        "estado",
        "limite_credito",
        "credito_usado",
        "ativo",
    )
    list_filter = ("ativo", "estado", "cidade")
    search_fields = ("razao_social", "nome_fantasia", "cnpj", "login", "email", "responsavel")
    ordering = ("razao_social",)
    actions = ["gerar_api_key_parceiros", "ativar_parceiros", "desativar_parceiros"]

    fieldsets = (
        (
            "Empresa (Pessoa Jurídica)",
            {
                "fields": (
                    "razao_social",
                    "nome_fantasia",
                    "cnpj",
                    "limite_credito",
                    "credito_usado",
                    "ativo",
                ),
            },
        ),
        (
            "Endereço",
            {
                "fields": ("endereco", "cidade", "cep", "estado"),
            },
        ),
        (
            "Contato e Responsável",
            {
                "fields": ("telefone", "whatsapp", "responsavel", "telefone_responsavel", "email"),
            },
        ),
        (
            "Acesso ao Sistema",
            {
                "fields": ("login", "nova_senha"),
            },
        ),
        (
            "Auditoria",
            {
                "classes": ("collapse",),
                "fields": ("criado_em", "atualizado_em"),
            },
        ),
    )
    readonly_fields = ("criado_em", "atualizado_em")

    @admin.action(description="Gerar nova API Key para os parceiros selecionados")
    def gerar_api_key_parceiros(self, request, queryset):
        for parceiro in queryset:
            raw_key = f"ds_live_{secrets.token_urlsafe(24)}"
            ApiClientKey.objects.create(
                nome_cliente=f"Desktop - {parceiro.nome_fantasia or parceiro.razao_social}",
                parceiro=parceiro,
                escopo=ApiClientKey.ESCOPO_PARCEIRO,
                papel=ApiClientKey.PAPEL_NONE,
                prefixo=raw_key[:12],
                chave_hash=ApiClientKey.hash_key(raw_key),
                ativo=True,
            )
            self.message_user(
                request,
                f"API Key gerada para {parceiro.razao_social} (copie agora, não será exibida novamente): {raw_key}",
                level=messages.WARNING,
            )

    @admin.action(description="Ativar parceiros selecionados")
    def ativar_parceiros(self, request, queryset):
        atualizados = queryset.update(ativo=True)
        self.message_user(request, f"{atualizados} parceiro(s) ativado(s).", level=messages.SUCCESS)

    @admin.action(description="Desativar parceiros selecionados")
    def desativar_parceiros(self, request, queryset):
        atualizados = queryset.update(ativo=False)
        self.message_user(request, f"{atualizados} parceiro(s) desativado(s).", level=messages.SUCCESS)


@admin.register(ApiClientKey)
class ApiClientKeyAdmin(admin.ModelAdmin):
    list_display = (
        "nome_cliente",
        "parceiro",
        "escopo",
        "papel",
        "prefixo",
        "ativo",
        "expira_em",
        "ultimo_uso",
        "criado_em",
    )
    list_filter = ("escopo", "papel", "ativo", "parceiro__estado")
    search_fields = ("nome_cliente", "prefixo", "parceiro__razao_social", "parceiro__cnpj")
    readonly_fields = ("prefixo", "chave_hash", "criado_em", "ultimo_uso", "atualizado_em")
    actions = ["rotacionar_chaves", "revogar_chaves"]

    @admin.action(description="Rotacionar chave (gera uma nova e invalida a anterior)")
    def rotacionar_chaves(self, request, queryset):
        for chave in queryset:
            raw_key = f"ds_live_{secrets.token_urlsafe(24)}"
            chave.chave_hash = ApiClientKey.hash_key(raw_key)
            chave.prefixo = raw_key[:12]
            chave.atualizado_em = timezone.now()
            chave.save(update_fields=["chave_hash", "prefixo", "atualizado_em"])
            self.message_user(
                request,
                f"Nova API Key para {chave.nome_cliente} (copie agora): {raw_key}",
                level=messages.WARNING,
            )

    @admin.action(description="Revogar (desativar) chaves selecionadas")
    def revogar_chaves(self, request, queryset):
        atualizados = queryset.update(ativo=False)
        self.message_user(request, f"{atualizados} chave(s) revogada(s).", level=messages.SUCCESS)


@admin.register(UsuarioFabrica)
class UsuarioFabricaAdmin(admin.ModelAdmin):
    list_display = ("user", "papel", "ativo", "criado_em", "atualizado_em")
    list_filter = ("papel", "ativo")
    search_fields = ("user__username", "user__email", "user__first_name", "user__last_name")
    readonly_fields = ("criado_em", "atualizado_em")
    actions = ["ativar_usuarios", "desativar_usuarios", "gerar_api_key_fabrica"]

    @admin.action(description="Ativar usuários da fábrica selecionados")
    def ativar_usuarios(self, request, queryset):
        atualizados = queryset.update(ativo=True)
        self.message_user(
            request,
            f"{atualizados} usuário(s) da fábrica ativado(s).",
            level=messages.SUCCESS,
        )

    @admin.action(description="Desativar usuários da fábrica selecionados")
    def desativar_usuarios(self, request, queryset):
        atualizados = queryset.update(ativo=False)
        self.message_user(
            request,
            f"{atualizados} usuário(s) da fábrica desativado(s).",
            level=messages.SUCCESS,
        )

    @admin.action(description="Gerar API Key de fábrica para os usuários selecionados")
    def gerar_api_key_fabrica(self, request, queryset):
        for perfil in queryset:
            raw_key = f"ds_fab_{secrets.token_urlsafe(24)}"
            ApiClientKey.objects.create(
                nome_cliente=f"Fábrica ({perfil.papel}) - {perfil.user.get_username()}",
                parceiro=None,
                escopo=ApiClientKey.ESCOPO_FABRICA,
                papel=perfil.papel,
                prefixo=raw_key[:12],
                chave_hash=ApiClientKey.hash_key(raw_key),
                ativo=True,
            )
            self.message_user(
                request,
                f"API Key de fábrica ({perfil.papel}) gerada para {perfil.user.get_username()} (copie agora, não será exibida novamente): {raw_key}",
                level=messages.WARNING,
            )