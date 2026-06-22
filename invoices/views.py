from __future__ import annotations

from urllib.parse import urlencode

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render

from .agents import RAGAgent
from .forms import ClassificacaoForm, MovimentoContasForm, PessoaForm
from .gemini import (
    GeminiAuthenticationError,
    GeminiValidationError,
    SESSION_GEMINI_FORCE_GATE,
    clear_gemini_api_key,
    get_effective_gemini_api_key,
    get_session_gemini_api_key,
    get_session_portal_username,
    is_portal_authenticated,
    pop_gemini_flash_error,
    store_gemini_api_key,
    store_portal_session,
    validate_gemini_api_key,
    validate_portal_credentials,
)
from .models import Classificacao, MovimentoContas, Pessoa
from .services import InvoiceExtractionService


PAGE_SIZE = 25


def _require_portal_access(request: HttpRequest) -> HttpResponse | None:
    if not is_portal_authenticated(request) or not get_session_gemini_api_key(request):
        return redirect("invoices:gemini_gate")
    return None


def gemini_gate(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        request.session[SESSION_GEMINI_FORCE_GATE] = True
        clear_gemini_api_key(request)
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "").strip()
        gemini_api_key = request.POST.get("gemini_api_key", "").strip()
        if not username or not password:
            messages.error(request, "Informe usuario e senha para continuar.")
        elif not gemini_api_key:
            messages.error(request, "Informe a chave do Gemini para continuar.")
        else:
            try:
                validate_portal_credentials(username, password)
                validated_key = validate_gemini_api_key(gemini_api_key)
                store_portal_session(request, username)
                store_gemini_api_key(request, validated_key)
                messages.success(request, "Acesso liberado com sucesso.")
                return redirect("invoices:index")
            except GeminiAuthenticationError as exc:
                clear_gemini_api_key(request, str(exc))
                messages.error(request, str(exc))
            except GeminiValidationError as exc:
                clear_gemini_api_key(request, str(exc))
                messages.error(request, str(exc))

    if is_portal_authenticated(request) and get_session_gemini_api_key(request):
        request.session.pop(SESSION_GEMINI_FORCE_GATE, None)
        return redirect("invoices:index")

    request.session[SESSION_GEMINI_FORCE_GATE] = True
    flash_error = pop_gemini_flash_error(request)
    return render(
        request,
        "invoices/gemini_gate.html",
        {
            "flash_error": flash_error,
            "username": get_session_portal_username(request),
        },
    )


def gemini_reset(request: HttpRequest) -> HttpResponse:
    clear_gemini_api_key(request)
    messages.info(request, "Sessao encerrada. Informe seus dados para continuar.")
    return redirect("invoices:gemini_gate")


def index(request: HttpRequest) -> HttpResponse:
    redirect_response = _require_portal_access(request)
    if redirect_response is not None:
        return redirect_response
    if request.session.get(SESSION_GEMINI_FORCE_GATE) and not get_session_gemini_api_key(request):
        return redirect("invoices:gemini_gate")
    return render(request, "invoices/index.html")


def pessoas_list(request: HttpRequest) -> HttpResponse:
    redirect_response = _require_portal_access(request)
    if redirect_response is not None:
        return redirect_response
    filters = {
        "q": request.GET.get("q", "").strip(),
        "role": request.GET.get("role", "").strip(),
        "status": request.GET.get("status", "").strip() or "ativo",
    }
    if request.GET.get("action") == "all":
        filters = {"q": "", "role": "", "status": "ativo"}
    should_load = _should_load_table(request, filters)
    page_obj = None

    if should_load:
        queryset = Pessoa.objects.all()
        queryset = _filter_status(queryset, filters["status"])
        queryset = _filter_people(queryset, filters)
        queryset = _apply_sort(
            request,
            queryset,
            {
                "nome": "razao_social",
                "documento": "cnpj",
                "municipio": "municipio",
                "uf": "uf",
                "status": "ativo",
                "id": "id",
            },
            "nome",
        )
        page_obj = _paginate(request, queryset)

    return render(
        request,
        "invoices/maintenance/pessoas_list.html",
        {
            "filters": filters,
            "page_obj": page_obj,
            "empty_result_message": _empty_result_message(filters),
            "pagination": _pagination_context(request, page_obj),
            "headers": _table_headers(
                request,
                [
                    ("id", "ID"),
                    ("nome", "Nome"),
                    ("documento", "Documento"),
                    ("municipio", "Municipio"),
                    ("uf", "UF"),
                    ("status", "Status"),
                ],
            ),
        },
    )


def pessoa_create(request: HttpRequest) -> HttpResponse:
    redirect_response = _require_portal_access(request)
    if redirect_response is not None:
        return redirect_response
    form = PessoaForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        pessoa = form.save(commit=False)
        pessoa.ativo = True
        pessoa.save()
        messages.success(request, "Pessoa cadastrada com status ativo.")
        return redirect("invoices:pessoas_list")
    return render(request, "invoices/maintenance/pessoa_form.html", {"form": form, "title": "Nova Pessoa"})


def pessoa_update(request: HttpRequest, pk: int) -> HttpResponse:
    redirect_response = _require_portal_access(request)
    if redirect_response is not None:
        return redirect_response
    pessoa = get_object_or_404(Pessoa, pk=pk)
    form = PessoaForm(request.POST or None, instance=pessoa)
    if request.method == "POST" and form.is_valid():
        updated = form.save(commit=False)
        updated.ativo = pessoa.ativo
        updated.save()
        messages.success(request, "Pessoa atualizada.")
        return redirect("invoices:pessoas_list")
    return render(request, "invoices/maintenance/pessoa_form.html", {"form": form, "title": "Editar Pessoa", "object": pessoa})


def pessoa_delete(request: HttpRequest, pk: int) -> HttpResponse:
    redirect_response = _require_portal_access(request)
    if redirect_response is not None:
        return redirect_response
    pessoa = get_object_or_404(Pessoa, pk=pk)
    if request.method == "POST":
        pessoa.inativar()
        messages.success(request, "Pessoa inativada.")
        return redirect("invoices:pessoas_list")
    return render(
        request,
        "invoices/maintenance/confirm_delete.html",
        {"title": "Inativar Pessoa", "object_name": pessoa.razao_social, "back_url": "invoices:pessoas_list"},
    )


def classificacoes_list(request: HttpRequest) -> HttpResponse:
    redirect_response = _require_portal_access(request)
    if redirect_response is not None:
        return redirect_response
    filters = {
        "q": request.GET.get("q", "").strip(),
        "tipo": request.GET.get("tipo", "").strip(),
        "status": request.GET.get("status", "").strip() or "ativo",
    }
    if request.GET.get("action") == "all":
        filters = {"q": "", "tipo": "", "status": "ativo"}
    should_load = _should_load_table(request, filters)
    page_obj = None

    if should_load:
        queryset = Classificacao.objects.all()
        queryset = _filter_status(queryset, filters["status"])
        if filters["tipo"] in {Classificacao.Tipo.RECEITA, Classificacao.Tipo.DESPESA}:
            queryset = queryset.filter(tipo=filters["tipo"])
        queryset = _filter_by_terms(queryset, filters["q"], ("descricao", "tipo"))
        queryset = _apply_sort(
            request,
            queryset,
            {"id": "id", "tipo": "tipo", "descricao": "descricao", "status": "ativo"},
            "tipo",
        )
        page_obj = _paginate(request, queryset)

    return render(
        request,
        "invoices/maintenance/classificacoes_list.html",
        {
            "filters": filters,
            "page_obj": page_obj,
            "empty_result_message": _empty_result_message(filters),
            "pagination": _pagination_context(request, page_obj),
            "tipo_choices": Classificacao.Tipo.choices,
            "headers": _table_headers(request, [("id", "ID"), ("tipo", "Tipo"), ("descricao", "Descricao"), ("status", "Status")]),
        },
    )


def classificacao_create(request: HttpRequest) -> HttpResponse:
    redirect_response = _require_portal_access(request)
    if redirect_response is not None:
        return redirect_response
    form = ClassificacaoForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        classificacao = form.save(commit=False)
        classificacao.ativo = True
        classificacao.save()
        messages.success(request, "Classificacao cadastrada com status ativo.")
        return redirect("invoices:classificacoes_list")
    return render(request, "invoices/maintenance/classificacao_form.html", {"form": form, "title": "Nova Classificacao"})


def classificacao_update(request: HttpRequest, pk: int) -> HttpResponse:
    redirect_response = _require_portal_access(request)
    if redirect_response is not None:
        return redirect_response
    classificacao = get_object_or_404(Classificacao, pk=pk)
    form = ClassificacaoForm(request.POST or None, instance=classificacao)
    if request.method == "POST" and form.is_valid():
        updated = form.save(commit=False)
        updated.ativo = classificacao.ativo
        updated.save()
        messages.success(request, "Classificacao atualizada.")
        return redirect("invoices:classificacoes_list")
    return render(
        request,
        "invoices/maintenance/classificacao_form.html",
        {"form": form, "title": "Editar Classificacao", "object": classificacao},
    )


def classificacao_delete(request: HttpRequest, pk: int) -> HttpResponse:
    redirect_response = _require_portal_access(request)
    if redirect_response is not None:
        return redirect_response
    classificacao = get_object_or_404(Classificacao, pk=pk)
    if request.method == "POST":
        classificacao.inativar()
        messages.success(request, "Classificacao inativada.")
        return redirect("invoices:classificacoes_list")
    return render(
        request,
        "invoices/maintenance/confirm_delete.html",
        {"title": "Inativar Classificacao", "object_name": classificacao.descricao, "back_url": "invoices:classificacoes_list"},
    )


def contas_list(request: HttpRequest) -> HttpResponse:
    redirect_response = _require_portal_access(request)
    if redirect_response is not None:
        return redirect_response
    filters = {
        "q": request.GET.get("q", "").strip(),
        "tipo": request.GET.get("tipo", "").strip(),
        "classificacao": request.GET.get("classificacao", "").strip(),
        "status": request.GET.get("status", "").strip() or "ativo",
    }
    if request.GET.get("action") == "all":
        filters = {"q": "", "tipo": "", "classificacao": "", "status": "ativo"}
    should_load = _should_load_table(request, filters)
    page_obj = None

    if should_load:
        queryset = MovimentoContas.objects.select_related("pessoa", "faturado").prefetch_related("classificacoes")
        queryset = _filter_status(queryset, filters["status"])
        if filters["tipo"] in {MovimentoContas.Tipo.APAGAR, MovimentoContas.Tipo.ARECEBER}:
            queryset = queryset.filter(tipo=filters["tipo"])
        if filters["classificacao"]:
            queryset = queryset.filter(classificacoes__descricao__icontains=filters["classificacao"])
        queryset = _filter_by_terms(
            queryset,
            filters["q"],
            ("numero_documento", "tipo", "pessoa__razao_social", "faturado__razao_social", "classificacoes__descricao", "observacoes"),
        ).distinct()
        queryset = _apply_sort(
            request,
            queryset,
            {
                "id": "id",
                "tipo": "tipo",
                "numero": "numero_documento",
                "pessoa": "pessoa__razao_social",
                "faturado": "faturado__razao_social",
                "emissao": "data_emissao",
                "valor": "valor_total",
                "status": "ativo",
            },
            "emissao",
        )
        page_obj = _paginate(request, queryset)

    return render(
        request,
        "invoices/maintenance/contas_list.html",
        {
            "filters": filters,
            "page_obj": page_obj,
            "empty_result_message": _empty_result_message(filters),
            "pagination": _pagination_context(request, page_obj),
            "tipo_choices": MovimentoContas.Tipo.choices,
            "headers": _table_headers(
                request,
                [
                    ("id", "ID"),
                    ("tipo", "Tipo"),
                    ("numero", "Documento"),
                    ("pessoa", "Pessoa"),
                    ("faturado", "Faturado"),
                    ("emissao", "Emissao"),
                    ("valor", "Valor"),
                    ("status", "Status"),
                ],
            ),
        },
    )


def conta_create(request: HttpRequest) -> HttpResponse:
    redirect_response = _require_portal_access(request)
    if redirect_response is not None:
        return redirect_response
    form = MovimentoContasForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        movimento = form.save(commit=False)
        movimento.ativo = True
        movimento.save()
        form.save_m2m()
        messages.success(request, "Conta cadastrada com status ativo.")
        return redirect("invoices:contas_list")
    return render(request, "invoices/maintenance/conta_form.html", _account_form_context(form, "Nova Conta"))


def conta_update(request: HttpRequest, pk: int) -> HttpResponse:
    redirect_response = _require_portal_access(request)
    if redirect_response is not None:
        return redirect_response
    movimento = get_object_or_404(MovimentoContas, pk=pk)
    form = MovimentoContasForm(request.POST or None, instance=movimento)
    if request.method == "POST" and form.is_valid():
        updated = form.save(commit=False)
        updated.ativo = movimento.ativo
        updated.save()
        form.save_m2m()
        messages.success(request, "Conta atualizada.")
        return redirect("invoices:contas_list")
    return render(request, "invoices/maintenance/conta_form.html", _account_form_context(form, "Editar Conta", movimento))


def conta_delete(request: HttpRequest, pk: int) -> HttpResponse:
    redirect_response = _require_portal_access(request)
    if redirect_response is not None:
        return redirect_response
    movimento = get_object_or_404(MovimentoContas, pk=pk)
    if request.method == "POST":
        movimento.inativar()
        messages.success(request, "Conta inativada.")
        return redirect("invoices:contas_list")
    return render(
        request,
        "invoices/maintenance/confirm_delete.html",
        {"title": "Inativar Conta", "object_name": str(movimento), "back_url": "invoices:contas_list"},
    )


def _account_form_context(form: MovimentoContasForm, title: str, obj: MovimentoContas | None = None) -> dict:
    selected_ids = _selected_classification_ids(form, obj)
    groups = []
    classifications = form.fields["classificacoes"].queryset
    for value, label in Classificacao.Tipo.choices:
        items = [
            {
                "id": classificacao.id,
                "description": classificacao.descricao,
                "checked": classificacao.id in selected_ids,
            }
            for classificacao in classifications
            if classificacao.tipo == value
        ]
        if items:
            groups.append({"type": value, "label": label, "items": items})
    return {"form": form, "title": title, "object": obj, "classification_groups": groups}


def _selected_classification_ids(form: MovimentoContasForm, obj: MovimentoContas | None = None) -> set[int]:
    if form.is_bound:
        raw_ids = form.data.getlist(form.add_prefix("classificacoes"))
        return {int(item) for item in raw_ids if str(item).isdigit()}
    if obj and obj.pk:
        return set(obj.classificacoes.values_list("id", flat=True))
    return set()


def _should_load_table(request: HttpRequest, filters: dict[str, str]) -> bool:
    if request.GET.get("action") in {"search", "all"}:
        return True
    return any(value for key, value in filters.items() if key != "status")


def _empty_result_message(filters: dict[str, str]) -> str:
    query = filters.get("q", "").strip()
    if query:
        return f'Nenhum registro encontrado para "{query}". Ajuste a busca ou clique em Todos ativos.'
    return "Nenhum registro encontrado para os filtros informados. Ajuste a busca ou clique em Todos ativos."


def _filter_status(queryset, status: str):
    if status == "inativo":
        return queryset.filter(ativo=False)
    if status == "todos":
        return queryset
    return queryset.filter(ativo=True)


def _filter_by_terms(queryset, query: str, fields: tuple[str, ...]):
    terms = [item for item in query.split() if item]
    for term in terms:
        term_filter = Q()
        for field in fields:
            term_filter |= Q(**{f"{field}__icontains": term})
        queryset = queryset.filter(term_filter)
    return queryset


def _filter_people(queryset, filters: dict[str, str]):
    queryset = _filter_by_terms(
        queryset,
        filters["q"],
        ("razao_social", "nome_fantasia", "cpf", "cnpj", "municipio", "uf"),
    )
    role = filters["role"]
    if role == "fornecedor":
        return queryset.filter(is_fornecedor=True)
    if role == "cliente":
        return queryset.filter(is_cliente=True)
    if role == "faturado":
        return queryset.filter(is_faturado=True)
    return queryset


def _apply_sort(request: HttpRequest, queryset, allowed: dict[str, str], default: str):
    sort_key = request.GET.get("sort", default)
    direction = request.GET.get("dir", "asc")
    field = allowed.get(sort_key, allowed[default])
    if direction == "desc":
        field = f"-{field}"
    return queryset.order_by(field, "id")


def _paginate(request: HttpRequest, queryset):
    paginator = Paginator(queryset, PAGE_SIZE)
    return paginator.get_page(request.GET.get("page") or 1)


def _table_headers(request: HttpRequest, headers: list[tuple[str, str]]) -> list[dict[str, str]]:
    current_sort = request.GET.get("sort", "")
    current_dir = request.GET.get("dir", "asc")
    result = []
    for key, label in headers:
        next_dir = "desc" if current_sort == key and current_dir != "desc" else "asc"
        result.append(
            {
                "key": key,
                "label": label,
                "url": _query_url(request, {"sort": key, "dir": next_dir, "page": ""}),
                "active": current_sort == key,
                "direction": current_dir if current_sort == key else "",
            }
        )
    return result


def _pagination_context(request: HttpRequest, page_obj) -> dict:
    if page_obj is None:
        return {}
    return {
        "previous_url": _query_url(request, {"page": str(page_obj.previous_page_number())}) if page_obj.has_previous() else "",
        "next_url": _query_url(request, {"page": str(page_obj.next_page_number())}) if page_obj.has_next() else "",
    }


def _query_url(request: HttpRequest, overrides: dict[str, str]) -> str:
    params = request.GET.copy()
    for key, value in overrides.items():
        if value == "":
            params.pop(key, None)
        else:
            params[key] = value
    return f"?{urlencode(params, doseq=True)}"


def rag_query(request: HttpRequest) -> HttpResponse:
    redirect_response = _require_portal_access(request)
    if redirect_response is not None:
        return redirect_response
    if request.session.get(SESSION_GEMINI_FORCE_GATE) and not get_session_gemini_api_key(request):
        return redirect("invoices:gemini_gate")

    context = {
        "query": "",
        "mode": RAGAgent.SIMPLE,
        "result": None,
        "error": "",
    }

    if request.method == "POST":
        context["query"] = request.POST.get("query", "").strip()
        context["mode"] = request.POST.get("mode", RAGAgent.SIMPLE)
        try:
            context["result"] = RAGAgent(api_key=get_effective_gemini_api_key(request)).run_query(context["query"], context["mode"])
        except GeminiAuthenticationError as exc:
            clear_gemini_api_key(request, str(exc))
            messages.error(request, str(exc))
            return redirect("invoices:gemini_gate")
        except ValueError as exc:
            context["error"] = str(exc)
        except Exception as exc:
            context["error"] = f"Erro interno ao consultar o RAG: {exc}"

    return render(request, "invoices/rag_query.html", context)


def extract_invoice(request: HttpRequest) -> JsonResponse:
    if request.session.get(SESSION_GEMINI_FORCE_GATE) and not get_session_gemini_api_key(request):
        return JsonResponse(
            {
                "error": "Chave do Gemini obrigatória.",
                "detail": "Informe a chave do Gemini na tela inicial para continuar.",
                "redirect_url": "/",
            },
            status=428,
        )

    if request.method != "POST":
        return JsonResponse(
            {"error": "Metodo nao permitido.", "detail": "Utilize POST em /api/invoices/extract/."},
            status=405,
        )

    uploaded_pdf = request.FILES.get("pdf")
    if uploaded_pdf is None:
        return JsonResponse(
            {
                "error": "Arquivo PDF é obrigatório.",
                "detail": "Envie o campo 'pdf' com o arquivo para extracao.",
            },
            status=400,
        )

    content_type = (uploaded_pdf.content_type or "").lower()
    name = uploaded_pdf.name or ""
    if content_type != "application/pdf" and not name.lower().endswith(".pdf"):
        return JsonResponse({"error": "Formato do arquivo inválido.", "detail": "Envie um arquivo PDF no campo 'pdf'."}, status=400)

    service = InvoiceExtractionService(gemini_api_key=get_effective_gemini_api_key(request))
    try:
        payload = service.extract(uploaded_pdf)
        return JsonResponse(payload)
    except GeminiAuthenticationError as exc:
        clear_gemini_api_key(request, str(exc))
        return JsonResponse(
            {
                "error": "Chave do Gemini inválida ou expirada.",
                "detail": str(exc),
                "redirect_url": "/",
            },
            status=428,
        )
    except ValueError as exc:
        service.persistence_agent.save_error(uploaded_pdf, str(exc))
        return JsonResponse(
            {"error": "Falha ao extrair dados do PDF.", "detail": str(exc)},
            status=400,
        )
    except Exception as exc:
        service.persistence_agent.save_error(uploaded_pdf, str(exc), provider="system")
        return JsonResponse(
            {"error": "Erro interno ao processar o arquivo.", "detail": str(exc)},
            status=500,
        )


def analyze_invoice(request: HttpRequest, extraction_id: int) -> JsonResponse:
    if request.method != "POST":
        return JsonResponse(
            {"error": "Metodo nao permitido.", "detail": "Utilize POST em /api/invoices/analyze/<id>/."},
            status=405,
        )

    service = InvoiceExtractionService(gemini_api_key=get_effective_gemini_api_key(request))
    try:
        payload = service.analyze(extraction_id)
        return JsonResponse(payload)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=404)
    except Exception as exc:
        return JsonResponse({"error": "Erro interno ao analisar documento.", "detail": str(exc)}, status=500)


def launch_invoice(request: HttpRequest, extraction_id: int) -> JsonResponse:
    if request.method != "POST":
        return JsonResponse(
            {"error": "Metodo nao permitido.", "detail": "Utilize POST em /api/invoices/launch/<id>/."},
            status=405,
        )

    service = InvoiceExtractionService(gemini_api_key=get_effective_gemini_api_key(request))
    try:
        payload = service.launch(extraction_id)
        return JsonResponse(payload)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=404)
    except Exception as exc:
        return JsonResponse({"error": "Erro interno ao executar lancamento.", "detail": str(exc)}, status=500)
