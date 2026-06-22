from __future__ import annotations

import json

from django.db.models import Q
from django.http import HttpRequest, JsonResponse, QueryDict
from django.views.decorators.csrf import csrf_exempt

from .agents import RAGAgent
from .agents.extraction import PdfExtractionAgent
from .gemini import (
    GeminiAuthenticationError,
    GeminiValidationError,
    clear_gemini_api_key,
    get_effective_gemini_api_key,
    store_gemini_api_key,
    validate_gemini_api_key,
)
from .services import InvoiceExtractionService
from .forms import ClassificacaoForm, MovimentoContasForm, PessoaForm
from .models import Classificacao, MovimentoContas, Pessoa


def _json_body(request: HttpRequest) -> dict:
    if not request.body:
        return {}
    try:
        parsed = json.loads(request.body.decode("utf-8"))
    except Exception:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _json_response(data: dict, status: int = 200) -> JsonResponse:
    return JsonResponse(data, status=status, json_dumps_params={"ensure_ascii": False})


def _request_data(request: HttpRequest) -> dict:
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        data = _json_body(request)
        if data:
            if isinstance(data.get("classificacoes"), list):
                return _to_querydict(data)
            return data
        if request.POST:
            return request.POST
    return request.GET.dict()


def _to_querydict(data: dict) -> QueryDict:
    querydict = QueryDict("", mutable=True)
    for key, value in data.items():
        if isinstance(value, list):
            querydict.setlist(key, [str(item) for item in value])
        elif value is None:
            querydict[key] = ""
        else:
            querydict[key] = str(value)
    return querydict


def _serialize_pessoa(pessoa: Pessoa) -> dict:
    return {
        "id": pessoa.id,
        "razao_social": pessoa.razao_social,
        "nome_fantasia": pessoa.nome_fantasia or "",
        "cpf": pessoa.cpf or "",
        "cnpj": pessoa.cnpj or "",
        "inscricao_estadual": pessoa.inscricao_estadual or "",
        "endereco": pessoa.endereco or "",
        "numero": pessoa.numero or "",
        "bairro": pessoa.bairro or "",
        "municipio": pessoa.municipio or "",
        "uf": pessoa.uf or "",
        "cep": pessoa.cep or "",
        "telefone": pessoa.telefone or "",
        "is_cliente": pessoa.is_cliente,
        "is_fornecedor": pessoa.is_fornecedor,
        "is_faturado": pessoa.is_faturado,
        "ativo": pessoa.ativo,
    }


def _serialize_classificacao(classificacao: Classificacao) -> dict:
    return {
        "id": classificacao.id,
        "tipo": classificacao.tipo,
        "descricao": classificacao.descricao,
        "ativo": classificacao.ativo,
    }


def _serialize_conta(conta: MovimentoContas) -> dict:
    return {
        "id": conta.id,
        "tipo": conta.tipo,
        "numero_documento": conta.numero_documento,
        "data_emissao": conta.data_emissao.isoformat(),
        "valor_total": str(conta.valor_total),
        "observacoes": conta.observacoes or "",
        "ativo": conta.ativo,
        "pessoa": _serialize_pessoa(conta.pessoa),
        "faturado": _serialize_pessoa(conta.faturado),
        "classificacoes": [_serialize_classificacao(item) for item in conta.classificacoes.all()],
    }


def _serialize_form_errors(form) -> dict:
    return {field: list(errors) for field, errors in form.errors.items()}


def _paginate_queryset(queryset, request: HttpRequest):
    try:
        page = max(1, int(request.GET.get("page", "1")))
    except Exception:
        page = 1
    try:
        page_size = max(1, min(100, int(request.GET.get("page_size", "25"))))
    except Exception:
        page_size = 25
    start = (page - 1) * page_size
    end = start + page_size
    return queryset[start:end], page, page_size


def _filter_status(queryset, status: str):
    if status == "inativo":
        return queryset.filter(ativo=False)
    if status == "todos":
        return queryset
    return queryset.filter(ativo=True)


def _apply_sort(queryset, sort: str, direction: str, allowed: dict[str, str], default: str):
    field = allowed.get(sort, allowed[default])
    if direction == "desc":
        field = f"-{field}"
    return queryset.order_by(field, "id")


@csrf_exempt
def gemini_validate(request: HttpRequest) -> JsonResponse:
    if request.method != "POST":
        return _json_response({"error": "Metodo nao permitido."}, status=405)

    data = _request_data(request)
    gemini_api_key = str(data.get("gemini_api_key", "") or "").strip()
    try:
        validated_key = validate_gemini_api_key(gemini_api_key)
    except GeminiAuthenticationError as exc:
        clear_gemini_api_key(request, str(exc))
        return _json_response({"valid": False, "error": str(exc)}, status=400)
    except GeminiValidationError as exc:
        return _json_response({"valid": False, "error": str(exc)}, status=400)

    store_gemini_api_key(request, validated_key)
    return _json_response({"valid": True})


@csrf_exempt
def invoice_extract_api(request: HttpRequest) -> JsonResponse:
    if request.method != "POST":
        return _json_response({"error": "Metodo nao permitido."}, status=405)

    uploaded_pdf = request.FILES.get("pdf")
    if uploaded_pdf is None:
        return _json_response(
            {
                "error": "Arquivo PDF obrigatorio.",
                "detail": "Envie o campo 'pdf' com o arquivo para extracao.",
            },
            status=400,
        )

    content_type = (uploaded_pdf.content_type or "").lower()
    name = uploaded_pdf.name or ""
    if content_type != "application/pdf" and not name.lower().endswith(".pdf"):
        return _json_response({"error": "Formato do arquivo invalido.", "detail": "Envie um arquivo PDF no campo 'pdf'."}, status=400)

    service = InvoiceExtractionService(gemini_api_key=get_effective_gemini_api_key(request))
    try:
        payload = service.extract(uploaded_pdf)
        return _json_response(payload)
    except GeminiAuthenticationError as exc:
        clear_gemini_api_key(request, str(exc))
        return _json_response({"error": "Chave do Gemini invalida ou expirada.", "detail": str(exc)}, status=428)
    except ValueError as exc:
        service.persistence_agent.save_error(uploaded_pdf, str(exc))
        return _json_response({"error": "Falha ao extrair dados do PDF.", "detail": str(exc)}, status=400)
    except Exception as exc:
        service.persistence_agent.save_error(uploaded_pdf, str(exc), provider="system")
        return _json_response({"error": "Erro interno ao processar o arquivo.", "detail": str(exc)}, status=500)


@csrf_exempt
def invoice_analyze_api(request: HttpRequest, extraction_id: int) -> JsonResponse:
    if request.method != "POST":
        return _json_response({"error": "Metodo nao permitido."}, status=405)

    service = InvoiceExtractionService(gemini_api_key=get_effective_gemini_api_key(request))
    try:
        payload = service.analyze(extraction_id)
        return _json_response(payload)
    except ValueError as exc:
        return _json_response({"error": str(exc)}, status=404)
    except Exception as exc:
        return _json_response({"error": "Erro interno ao analisar documento.", "detail": str(exc)}, status=500)


@csrf_exempt
def invoice_launch_api(request: HttpRequest, extraction_id: int) -> JsonResponse:
    if request.method != "POST":
        return _json_response({"error": "Metodo nao permitido."}, status=405)

    service = InvoiceExtractionService(gemini_api_key=get_effective_gemini_api_key(request))
    try:
        payload = service.launch(extraction_id)
        return _json_response(payload)
    except ValueError as exc:
        return _json_response({"error": str(exc)}, status=404)
    except Exception as exc:
        return _json_response({"error": "Erro interno ao executar lancamento.", "detail": str(exc)}, status=500)


@csrf_exempt
def rag_query_api(request: HttpRequest) -> JsonResponse:
    if request.method != "POST":
        return _json_response({"error": "Metodo nao permitido."}, status=405)

    data = _request_data(request)
    query = str(data.get("query", "") or "").strip()
    mode = str(data.get("mode", RAGAgent.SIMPLE) or "").strip()
    try:
        payload = RAGAgent(api_key=get_effective_gemini_api_key(request)).run_query(query, mode)
        return _json_response(payload)
    except GeminiAuthenticationError as exc:
        clear_gemini_api_key(request, str(exc))
        return _json_response({"error": "Chave do Gemini invalida ou expirada.", "detail": str(exc)}, status=428)
    except ValueError as exc:
        return _json_response({"error": str(exc)}, status=400)
    except Exception as exc:
        return _json_response({"error": "Erro interno ao consultar o RAG.", "detail": str(exc)}, status=500)


@csrf_exempt
def pessoas_api(request: HttpRequest) -> JsonResponse:
    if request.method == "GET":
        queryset = Pessoa.objects.all()
        queryset = _filter_status(queryset, request.GET.get("status", "").strip() or "ativo")
        q = request.GET.get("q", "").strip()
        if q:
            for term in q.split():
                queryset = queryset.filter(
                    Q(razao_social__icontains=term)
                    | Q(nome_fantasia__icontains=term)
                    | Q(cpf__icontains=term)
                    | Q(cnpj__icontains=term)
                    | Q(municipio__icontains=term)
                    | Q(uf__icontains=term)
                )
        role = request.GET.get("role", "").strip()
        if role == "fornecedor":
            queryset = queryset.filter(is_fornecedor=True)
        elif role == "cliente":
            queryset = queryset.filter(is_cliente=True)
        elif role == "faturado":
            queryset = queryset.filter(is_faturado=True)
        sort = request.GET.get("sort", "").strip()
        direction = request.GET.get("direction", "asc").strip()
        queryset = _apply_sort(
            queryset,
            sort,
            direction,
            {
                "razao_social": "razao_social",
                "cpf": "cpf",
                "cnpj": "cnpj",
                "municipio": "municipio",
                "uf": "uf",
                "telefone": "telefone",
            },
            "razao_social",
        )
        count = queryset.count()
        queryset, page, page_size = _paginate_queryset(queryset, request)
        return _json_response(
            {
                "results": [_serialize_pessoa(item) for item in queryset],
                "page": page,
                "page_size": page_size,
                "count": count,
            }
        )

    if request.method == "POST":
        form = PessoaForm(_request_data(request))
        if form.is_valid():
            pessoa = form.save(commit=False)
            pessoa.ativo = True
            pessoa.save()
            return _json_response({"success": True, "item": _serialize_pessoa(pessoa)}, status=201)
        return _json_response({"success": False, "errors": _serialize_form_errors(form)}, status=400)

    return _json_response({"error": "Metodo nao permitido."}, status=405)


@csrf_exempt
def pessoa_detail_api(request: HttpRequest, pk: int) -> JsonResponse:
    pessoa = Pessoa.objects.filter(pk=pk).first()
    if pessoa is None:
        return _json_response({"error": "Pessoa nao encontrada."}, status=404)

    if request.method == "GET":
        return _json_response({"item": _serialize_pessoa(pessoa)})

    if request.method in {"PUT", "PATCH", "POST"}:
        form = PessoaForm(_request_data(request), instance=pessoa)
        if form.is_valid():
            updated = form.save(commit=False)
            updated.ativo = pessoa.ativo
            updated.save()
            return _json_response({"success": True, "item": _serialize_pessoa(updated)})
        return _json_response({"success": False, "errors": _serialize_form_errors(form)}, status=400)

    if request.method == "DELETE":
        pessoa.inativar()
        return _json_response({"success": True, "item": _serialize_pessoa(pessoa)})

    return _json_response({"error": "Metodo nao permitido."}, status=405)


@csrf_exempt
def classificacoes_api(request: HttpRequest) -> JsonResponse:
    if request.method == "GET":
        queryset = Classificacao.objects.all()
        queryset = _filter_status(queryset, request.GET.get("status", "").strip() or "ativo")
        q = request.GET.get("q", "").strip()
        if q:
            for term in q.split():
                queryset = queryset.filter(Q(descricao__icontains=term) | Q(tipo__icontains=term))
        tipo = request.GET.get("tipo", "").strip()
        if tipo in {Classificacao.Tipo.DESPESA, Classificacao.Tipo.RECEITA}:
            queryset = queryset.filter(tipo=tipo)
        sort = request.GET.get("sort", "").strip()
        direction = request.GET.get("direction", "asc").strip()
        queryset = _apply_sort(
            queryset,
            sort,
            direction,
            {
                "tipo": "tipo",
                "descricao": "descricao",
            },
            "tipo",
        )
        count = queryset.count()
        queryset, page, page_size = _paginate_queryset(queryset, request)
        return _json_response(
            {
                "results": [_serialize_classificacao(item) for item in queryset],
                "page": page,
                "page_size": page_size,
                "count": count,
            }
        )

    if request.method == "POST":
        form = ClassificacaoForm(_request_data(request))
        if form.is_valid():
            classificacao = form.save(commit=False)
            classificacao.ativo = True
            classificacao.save()
            return _json_response({"success": True, "item": _serialize_classificacao(classificacao)}, status=201)
        return _json_response({"success": False, "errors": _serialize_form_errors(form)}, status=400)

    return _json_response({"error": "Metodo nao permitido."}, status=405)


@csrf_exempt
def classificacao_detail_api(request: HttpRequest, pk: int) -> JsonResponse:
    classificacao = Classificacao.objects.filter(pk=pk).first()
    if classificacao is None:
        return _json_response({"error": "Classificacao nao encontrada."}, status=404)

    if request.method == "GET":
        return _json_response({"item": _serialize_classificacao(classificacao)})

    if request.method in {"PUT", "PATCH", "POST"}:
        form = ClassificacaoForm(_request_data(request), instance=classificacao)
        if form.is_valid():
            updated = form.save(commit=False)
            updated.ativo = classificacao.ativo
            updated.save()
            return _json_response({"success": True, "item": _serialize_classificacao(updated)})
        return _json_response({"success": False, "errors": _serialize_form_errors(form)}, status=400)

    if request.method == "DELETE":
        classificacao.inativar()
        return _json_response({"success": True, "item": _serialize_classificacao(classificacao)})

    return _json_response({"error": "Metodo nao permitido."}, status=405)


@csrf_exempt
def contas_api(request: HttpRequest) -> JsonResponse:
    if request.method == "GET":
        queryset = MovimentoContas.objects.select_related("pessoa", "faturado").prefetch_related("classificacoes")
        queryset = _filter_status(queryset, request.GET.get("status", "").strip() or "ativo")
        tipo = request.GET.get("tipo", "").strip()
        if tipo in {MovimentoContas.Tipo.APAGAR, MovimentoContas.Tipo.ARECEBER}:
            queryset = queryset.filter(tipo=tipo)
        q = request.GET.get("q", "").strip()
        if q:
            for term in q.split():
                queryset = queryset.filter(
                    Q(numero_documento__icontains=term)
                    | Q(pessoa__razao_social__icontains=term)
                    | Q(faturado__razao_social__icontains=term)
                    | Q(classificacoes__descricao__icontains=term)
                    | Q(observacoes__icontains=term)
                )
        queryset = queryset.distinct()
        sort = request.GET.get("sort", "").strip()
        direction = request.GET.get("direction", "desc").strip()
        queryset = _apply_sort(
            queryset,
            sort,
            direction,
            {
                "tipo": "tipo",
                "numero_documento": "numero_documento",
                "pessoa": "pessoa__razao_social",
                "faturado": "faturado__razao_social",
                "data_emissao": "data_emissao",
                "valor_total": "valor_total",
                "classificacoes": "numero_documento",
            },
            "data_emissao",
        )
        count = queryset.count()
        queryset, page, page_size = _paginate_queryset(queryset, request)
        return _json_response(
            {
                "results": [_serialize_conta(item) for item in queryset],
                "page": page,
                "page_size": page_size,
                "count": count,
            }
        )

    if request.method == "POST":
        form = MovimentoContasForm(_request_data(request))
        if form.is_valid():
            conta = form.save(commit=False)
            conta.ativo = True
            conta.save()
            form.save_m2m()
            return _json_response({"success": True, "item": _serialize_conta(conta)}, status=201)
        return _json_response({"success": False, "errors": _serialize_form_errors(form)}, status=400)

    return _json_response({"error": "Metodo nao permitido."}, status=405)


@csrf_exempt
def conta_detail_api(request: HttpRequest, pk: int) -> JsonResponse:
    conta = MovimentoContas.objects.filter(pk=pk).select_related("pessoa", "faturado").prefetch_related("classificacoes").first()
    if conta is None:
        return _json_response({"error": "Conta nao encontrada."}, status=404)

    if request.method == "GET":
        return _json_response({"item": _serialize_conta(conta)})

    if request.method in {"PUT", "PATCH", "POST"}:
        form = MovimentoContasForm(_request_data(request), instance=conta)
        if form.is_valid():
            updated = form.save(commit=False)
            updated.ativo = conta.ativo
            updated.save()
            form.save_m2m()
            return _json_response({"success": True, "item": _serialize_conta(updated)})
        return _json_response({"success": False, "errors": _serialize_form_errors(form)}, status=400)

    if request.method == "DELETE":
        conta.inativar()
        return _json_response({"success": True, "item": _serialize_conta(conta)})

    return _json_response({"error": "Metodo nao permitido."}, status=405)
