from django.contrib import admin

from .models import Classificacao, InvoiceExtraction, MovimentoContas, ParcelaContas, Pessoa


@admin.register(InvoiceExtraction)
class InvoiceExtractionAdmin(admin.ModelAdmin):
    list_display = ("file_name", "status", "provider", "created_at")
    list_filter = ("status", "provider", "created_at")
    search_fields = ("file_name",)
    readonly_fields = ("created_at", "updated_at")


@admin.register(Pessoa)
class PessoaAdmin(admin.ModelAdmin):
    list_display = ("razao_social", "cnpj", "cpf", "is_fornecedor", "is_cliente", "is_faturado", "ativo")
    list_filter = ("ativo", "is_fornecedor", "is_cliente", "is_faturado", "uf")
    search_fields = ("razao_social", "nome_fantasia", "cnpj", "cpf")
    readonly_fields = ("created_at", "updated_at")


@admin.register(Classificacao)
class ClassificacaoAdmin(admin.ModelAdmin):
    list_display = ("tipo", "descricao", "ativo")
    list_filter = ("tipo", "ativo")
    search_fields = ("descricao",)
    readonly_fields = ("created_at", "updated_at")


class ParcelaContasInline(admin.TabularInline):
    model = ParcelaContas
    extra = 0


@admin.register(MovimentoContas)
class MovimentoContasAdmin(admin.ModelAdmin):
    list_display = ("numero_documento", "tipo", "pessoa", "faturado", "data_emissao", "valor_total", "ativo")
    list_filter = ("tipo", "ativo", "data_emissao", "classificacoes")
    search_fields = ("numero_documento", "pessoa__razao_social", "faturado__razao_social")
    readonly_fields = ("created_at", "updated_at")
    filter_horizontal = ("classificacoes",)
    inlines = (ParcelaContasInline,)
