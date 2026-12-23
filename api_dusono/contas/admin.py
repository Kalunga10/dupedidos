from django import forms
from django.contrib import admin, messages
from .models import ApiClientKey, Parceiro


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
        exclude = ("senha",)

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
    fields = ("nome_cliente", "prefixo", "ativo", "expira_em", "ultimo_uso", "criado_em")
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
                "fields": ("razao_social", "nome_fantasia", "cnpj", "limite_credito", "ativo"),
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
            _, raw_key = parceiro.gerar_api_key()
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
    list_display = ("nome_cliente", "parceiro", "prefixo", "ativo", "expira_em", "ultimo_uso", "criado_em")
    list_filter = ("ativo", "parceiro__estado")
    search_fields = ("nome_cliente", "prefixo", "parceiro__razao_social", "parceiro__cnpj")
    readonly_fields = ("prefixo", "chave_hash", "criado_em", "ultimo_uso")
    actions = ["rotacionar_chaves", "revogar_chaves"]

    @admin.action(description="Rotacionar chave (gera uma nova e invalida a anterior)")
    def rotacionar_chaves(self, request, queryset):
        for chave in queryset:
            raw_key = chave.rotacionar_chave()
            self.message_user(
                request,
                f"Nova API Key para {chave.nome_cliente} (copie agora): {raw_key}",
                level=messages.WARNING,
            )

    @admin.action(description="Revogar (desativar) chaves selecionadas")
    def revogar_chaves(self, request, queryset):
        atualizados = queryset.update(ativo=False)
        self.message_user(request, f"{atualizados} chave(s) revogada(s).", level=messages.SUCCESS)