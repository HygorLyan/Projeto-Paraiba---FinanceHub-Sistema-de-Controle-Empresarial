from django.urls import path

from . import api
from . import views

app_name = "invoices"

urlpatterns = [
    path("", views.gemini_gate, name="gemini_gate"),
    path("chave/limpar/", views.gemini_reset, name="gemini_reset"),
    path("app/", views.index, name="index"),
    path("rag/", views.rag_query, name="rag_query"),
    path("api/v1/gemini/validate/", api.gemini_validate, name="api_gemini_validate"),
    path("api/v1/pessoas/", api.pessoas_api, name="api_pessoas"),
    path("api/v1/pessoas/<int:pk>/", api.pessoa_detail_api, name="api_pessoa_detail"),
    path("api/v1/classificacoes/", api.classificacoes_api, name="api_classificacoes"),
    path("api/v1/classificacoes/<int:pk>/", api.classificacao_detail_api, name="api_classificacao_detail"),
    path("api/v1/contas/", api.contas_api, name="api_contas"),
    path("api/v1/contas/<int:pk>/", api.conta_detail_api, name="api_conta_detail"),
    path("api/v1/rag/query/", api.rag_query_api, name="api_rag_query"),
    path("api/v1/invoices/extract/", api.invoice_extract_api, name="api_invoice_extract"),
    path("api/v1/invoices/analyze/<int:extraction_id>/", api.invoice_analyze_api, name="api_invoice_analyze"),
    path("api/v1/invoices/launch/<int:extraction_id>/", api.invoice_launch_api, name="api_invoice_launch"),
    path("pessoas/", views.pessoas_list, name="pessoas_list"),
    path("pessoas/nova/", views.pessoa_create, name="pessoa_create"),
    path("pessoas/<int:pk>/editar/", views.pessoa_update, name="pessoa_update"),
    path("pessoas/<int:pk>/excluir/", views.pessoa_delete, name="pessoa_delete"),
    path("classificacoes/", views.classificacoes_list, name="classificacoes_list"),
    path("classificacoes/nova/", views.classificacao_create, name="classificacao_create"),
    path("classificacoes/<int:pk>/editar/", views.classificacao_update, name="classificacao_update"),
    path("classificacoes/<int:pk>/excluir/", views.classificacao_delete, name="classificacao_delete"),
    path("contas/", views.contas_list, name="contas_list"),
    path("contas/nova/", views.conta_create, name="conta_create"),
    path("contas/<int:pk>/editar/", views.conta_update, name="conta_update"),
    path("contas/<int:pk>/excluir/", views.conta_delete, name="conta_delete"),
    path("api/invoices/extract/", views.extract_invoice, name="extract_invoice"),
    path("api/invoices/analyze/<int:extraction_id>/", views.analyze_invoice, name="analyze_invoice"),
    path("api/invoices/launch/<int:extraction_id>/", views.launch_invoice, name="launch_invoice"),
]
