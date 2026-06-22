from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from typing import Iterable

from django.conf import settings

from invoices.gemini import GeminiAuthenticationError, looks_like_gemini_auth_error
from invoices.models import Classificacao, InvoiceExtraction, MovimentoContas, ParcelaContas, Pessoa


@dataclass(frozen=True)
class RetrievedDocument:
    source: str
    title: str
    text: str
    score: float


@dataclass(frozen=True)
class AnalyticalAnswer:
    answer: str
    sources: list[RetrievedDocument]


class RAGAgent:
    SIMPLE = "simple"
    EMBEDDINGS = "embeddings"
    supported_modes = {SIMPLE, EMBEDDINGS}
    gemini_key_warning = "A chave do GEMINI estourou ou está incorreta. Altere sua chave de API."

    def __init__(self, api_key: str | None = None) -> None:
        self.api_key = str(api_key or "").strip()

    def run_query(self, user_query: str, mode: str = SIMPLE) -> dict:
        query = self._safe_str(user_query)
        selected_mode = mode if mode in self.supported_modes else self.SIMPLE
        if not query:
            raise ValueError("Digite uma pergunta para consultar o banco de dados.")

        documents = self._database_documents()
        analytical = self._answer_from_database(query)
        if analytical is not None:
            retrieved = analytical.sources
            answer, provider = self._generate_analytical_response(query, analytical, selected_mode)
        else:
            retrieved = self._retrieve(query, documents, selected_mode)
            answer, provider = self._generate_response(query, retrieved, selected_mode)

        return {
            "success": True,
            "query": query,
            "mode": selected_mode,
            "provider": provider,
            "answer": answer,
            "sources": [
                {
                    "source": item.source,
                    "title": item.title,
                    "score": round(item.score, 4),
                    "text": item.text,
                }
                for item in retrieved
            ],
        }

    def _answer_from_database(self, query: str) -> AnalyticalAnswer | None:
        tokens = set(self._tokens(query))
        movement_type = self._movement_type_from_query(tokens)
        explicit_documents = self._explicit_document_numbers(query)
        is_total = bool(tokens & {"soma", "somar", "total", "valor", "quanto", "saldo", "montante"})
        is_count = bool(tokens & {"quantas", "quantos", "quantidade", "numero", "qtd"})
        is_largest = bool(tokens & {"maior", "maiores", "alto", "altos", "mais", "custando", "custa", "cara", "caro", "caras", "caros", "onerosa", "oneroso"})
        is_installment = bool(tokens & {"parcela", "parcelas", "vencimento", "vencimentos", "vencer", "duplicata"})
        is_people = bool(tokens & {"fornecedor", "fornecedores", "cliente", "clientes", "faturado", "faturados", "pessoa", "pessoas"})
        is_classification = bool(tokens & {"classificacao", "classificacoes", "categoria", "categorias", "despesa", "despesas", "receita", "receitas"})
        asks_financial_account = bool(tokens & {"conta", "contas", "pagar", "receber", "movimento", "movimentos", "lancamento", "lancamentos"})

        if explicit_documents:
            explicit_answer = self._explicit_documents_answer(query, explicit_documents)
            if explicit_answer is not None:
                return explicit_answer

        if not any([is_total, is_count, is_largest, is_installment, is_people, is_classification, asks_financial_account]):
            return None

        movements = list(
            MovimentoContas.objects.select_related("pessoa", "faturado")
            .prefetch_related("classificacoes", "parcelas")
            .filter(ativo=True)
            .order_by("-data_emissao", "-id")
        )
        if movement_type:
            movements = [item for item in movements if item.tipo == movement_type]

        extraction_rows = self._extraction_rows(movement_type)

        if is_largest and movements:
            return self._largest_movements_answer(movements, movement_type)
        if is_largest:
            return self._largest_extractions_answer(extraction_rows, movement_type)
        if is_installment and movements:
            return self._installments_answer(movements, movement_type)
        if is_installment:
            return AnalyticalAnswer(
                answer="Parcelas detalhadas dependem de movimentos lancados. Nao encontrei movimentos ativos para esta consulta.",
                sources=self._extraction_sources(extraction_rows[:8]),
            )
        if is_people:
            if movements:
                return self._people_answer(movements, movement_type, tokens)
            return self._people_extractions_answer(extraction_rows, movement_type, tokens)
        if is_classification and not is_total and not is_count and movements:
            return self._classification_answer(movements, movement_type)
        if is_classification and not is_total and not is_count:
            return self._classification_extractions_answer(extraction_rows, movement_type)
        if is_count and movements:
            return self._count_answer(movements, movement_type)
        if is_count:
            return self._count_extractions_answer(extraction_rows, movement_type)
        if (is_total or asks_financial_account) and movements:
            return self._total_answer(movements, movement_type)
        if is_total or asks_financial_account:
            return self._total_extractions_answer(extraction_rows, movement_type)

        return None

    def _movement_type_from_query(self, tokens: set[str]) -> str:
        receber_tokens = {"receber", "receita", "receitas", "cliente", "clientes", "venda", "vendas", "faturamento"}
        pagar_tokens = {"pagar", "despesa", "despesas", "fornecedor", "fornecedores", "compra", "compras", "custo", "custos"}
        receber_score = len(tokens & receber_tokens)
        pagar_score = len(tokens & pagar_tokens)
        if receber_score > pagar_score:
            return MovimentoContas.Tipo.ARECEBER
        if pagar_score > receber_score:
            return MovimentoContas.Tipo.APAGAR
        return ""

    def _total_answer(self, movements: list[MovimentoContas], movement_type: str) -> AnalyticalAnswer:
        total = sum((item.valor_total for item in movements), Decimal("0.00"))
        label = self._movement_label(movement_type)
        answer = (
            f"A soma de {label} nos lancamentos ativos e de {self._format_currency(total)}. "
            f"Considerei {len(movements)} movimento(s) cadastrado(s) em MovimentoContas."
        )
        return AnalyticalAnswer(answer=answer, sources=self._movement_sources(movements[:8]))

    def _count_answer(self, movements: list[MovimentoContas], movement_type: str) -> AnalyticalAnswer:
        label = self._movement_label(movement_type)
        total = sum((item.valor_total for item in movements), Decimal("0.00"))
        answer = (
            f"Existem {len(movements)} movimento(s) ativo(s) de {label}. "
            f"O valor somado desses registros e {self._format_currency(total)}."
        )
        return AnalyticalAnswer(answer=answer, sources=self._movement_sources(movements[:8]))

    def _largest_movements_answer(self, movements: list[MovimentoContas], movement_type: str) -> AnalyticalAnswer:
        ranked = sorted(movements, key=lambda item: item.valor_total, reverse=True)[:5]
        label = self._movement_label(movement_type)
        if not ranked:
            return AnalyticalAnswer(
                answer=f"Nao encontrei movimentos ativos de {label} para listar maiores valores.",
                sources=[],
            )
        lines = [
            f"{index}. {item.numero_documento} - {item.pessoa.razao_social} - {self._format_currency(item.valor_total)}"
            for index, item in enumerate(ranked, start=1)
        ]
        return AnalyticalAnswer(
            answer=f"Maiores movimentos de {label}:\n" + "\n".join(lines),
            sources=self._movement_sources(ranked),
        )

    def _installments_answer(self, movements: list[MovimentoContas], movement_type: str) -> AnalyticalAnswer:
        movement_ids = [item.id for item in movements]
        parcels = list(
            ParcelaContas.objects.select_related("movimento", "movimento__pessoa")
            .filter(ativo=True, movimento_id__in=movement_ids)
            .order_by("data_vencimento", "numero", "id")[:10]
        )
        label = self._movement_label(movement_type)
        if not parcels:
            return AnalyticalAnswer(
                answer=f"Nao encontrei parcelas ativas vinculadas a {label}.",
                sources=[],
            )
        lines = [
            (
                f"{item.identificacao or item.numero}: {item.movimento.numero_documento}, "
                f"vencimento {item.data_vencimento}, valor {self._format_currency(item.valor)}"
            )
            for item in parcels
        ]
        sources = [self._movement_document(item.movimento, score=1.0) for item in parcels]
        return AnalyticalAnswer(
            answer=f"Parcelas encontradas para {label}:\n" + "\n".join(lines),
            sources=self._unique_sources(sources),
        )

    def _people_answer(self, movements: list[MovimentoContas], movement_type: str, tokens: set[str]) -> AnalyticalAnswer:
        use_billed = bool(tokens & {"cliente", "clientes", "faturado", "faturados"})
        totals: dict[int, dict] = {}
        for movement in movements:
            person = movement.faturado if use_billed else movement.pessoa
            if person.id not in totals:
                totals[person.id] = {"person": person, "total": Decimal("0.00"), "count": 0}
            totals[person.id]["total"] += movement.valor_total
            totals[person.id]["count"] += 1

        ranked = sorted(totals.values(), key=lambda item: item["total"], reverse=True)[:8]
        role = "faturados/clientes" if use_billed else "fornecedores/pessoas"
        label = self._movement_label(movement_type)
        if not ranked:
            return AnalyticalAnswer(answer=f"Nao encontrei {role} em movimentos ativos de {label}.", sources=[])

        lines = [
            (
                f"{index}. {item['person'].razao_social} - {item['count']} movimento(s) - "
                f"{self._format_currency(item['total'])}"
            )
            for index, item in enumerate(ranked, start=1)
        ]
        return AnalyticalAnswer(
            answer=f"Resumo por {role} em {label}:\n" + "\n".join(lines),
            sources=self._movement_sources(movements[:8]),
        )

    def _classification_answer(self, movements: list[MovimentoContas], movement_type: str) -> AnalyticalAnswer:
        totals: dict[str, dict] = {}
        for movement in movements:
            classifications = list(movement.classificacoes.all())
            if not classifications:
                classifications = [None]
            for classification in classifications:
                name = classification.descricao if classification else "SEM CLASSIFICACAO"
                if name not in totals:
                    totals[name] = {"total": Decimal("0.00"), "count": 0}
                totals[name]["total"] += movement.valor_total
                totals[name]["count"] += 1

        ranked = sorted(totals.items(), key=lambda item: item[1]["total"], reverse=True)[:8]
        label = self._movement_label(movement_type)
        if not ranked:
            return AnalyticalAnswer(answer=f"Nao encontrei classificacoes em movimentos ativos de {label}.", sources=[])

        lines = [
            f"{index}. {name} - {data['count']} movimento(s) - {self._format_currency(data['total'])}"
            for index, (name, data) in enumerate(ranked, start=1)
        ]
        return AnalyticalAnswer(
            answer=f"Resumo por classificacao em {label}:\n" + "\n".join(lines),
            sources=self._movement_sources(movements[:8]),
        )

    def _extraction_rows(self, movement_type: str) -> list[dict]:
        rows = []
        seen = set()
        extractions = InvoiceExtraction.objects.select_related("movimento").filter(status=InvoiceExtraction.Status.SUCCESS).order_by("-created_at")[:100]
        for extraction in extractions:
            inferred_type = self._infer_extraction_movement_type(extraction)
            if movement_type and inferred_type != movement_type:
                continue
            data = extraction.result_json or {}
            number = data.get("numero_nota_fiscal", "") if isinstance(data, dict) else ""
            supplier = (data.get("fornecedor") or {}).get("razao_social", "") if isinstance(data, dict) else ""
            billed = ((data.get("faturado") or {}).get("nome_completo") or (data.get("faturado") or {}).get("razao_social", "")) if isinstance(data, dict) else ""
            value = self._decimal_from_data(data.get("valor_total") if isinstance(data, dict) else 0)
            classifications = "; ".join(
                self._safe_str(item.get("categoria"))
                for item in data.get("classificacoes_despesa", [])
                if isinstance(item, dict)
            ) if isinstance(data, dict) else ""
            signature = (
                extraction.movimento_id or "",
                inferred_type,
                number,
                supplier,
                billed,
                value.quantize(Decimal("0.01")),
                classifications,
            )
            if signature in seen:
                continue
            seen.add(signature)
            rows.append(
                {
                    "extraction": extraction,
                    "type": inferred_type,
                    "value": value,
                    "supplier": supplier,
                    "billed": billed,
                    "number": number,
                    "classifications": classifications,
                }
            )
        return rows

    def _infer_extraction_movement_type(self, extraction: InvoiceExtraction) -> str:
        if extraction.movimento_id and extraction.movimento:
            return extraction.movimento.tipo
        if extraction.movement_type in {MovimentoContas.Tipo.APAGAR, MovimentoContas.Tipo.ARECEBER}:
            return extraction.movement_type
        data = extraction.result_json or {}
        classifications = data.get("classificacoes_despesa", []) if isinstance(data, dict) else []
        text = " ".join(
            self._safe_str(item.get("categoria")) + " " + self._safe_str(item.get("justificativa"))
            for item in classifications
            if isinstance(item, dict)
        ).lower()
        if any(token in text for token in ("receita", "provento", "venda", "faturamento")):
            return MovimentoContas.Tipo.ARECEBER
        return MovimentoContas.Tipo.APAGAR

    def _total_extractions_answer(self, rows: list[dict], movement_type: str) -> AnalyticalAnswer:
        total = sum((item["value"] for item in rows), Decimal("0.00"))
        label = self._movement_label(movement_type)
        return AnalyticalAnswer(
            answer=(
                f"Encontrei {len(rows)} extracao(oes) de nota fiscal classificada(s) como {label}, "
                f"somando {self._format_currency(total)}. "
                "Esses registros ainda nao aparecem como movimentos lancados em MovimentoContas; "
                "para virar conta oficial, execute a etapa de lancamento da extracao."
            ),
            sources=self._extraction_sources(rows[:8]),
        )

    def _count_extractions_answer(self, rows: list[dict], movement_type: str) -> AnalyticalAnswer:
        total = sum((item["value"] for item in rows), Decimal("0.00"))
        label = self._movement_label(movement_type)
        return AnalyticalAnswer(
            answer=(
                f"Encontrei {len(rows)} extracao(oes) de nota fiscal classificada(s) como {label}, "
                f"somando {self._format_currency(total)}. "
                "Esses registros ainda nao foram lancados em MovimentoContas."
            ),
            sources=self._extraction_sources(rows[:8]),
        )

    def _largest_extractions_answer(self, rows: list[dict], movement_type: str) -> AnalyticalAnswer:
        ranked = sorted(rows, key=lambda item: item["value"], reverse=True)[:5]
        label = self._movement_label(movement_type)
        if not ranked:
            return AnalyticalAnswer(
                answer=f"Nao encontrei movimentos lancados nem extracoes compativeis com {label}.",
                sources=[],
            )
        lines = [
            f"{index}. Nota {item['number'] or item['extraction'].id} - {item['supplier']} - {self._format_currency(item['value'])}"
            for index, item in enumerate(ranked, start=1)
        ]
        return AnalyticalAnswer(
            answer=f"Nao encontrei movimentos lancados. Maiores extracoes de {label}:\n" + "\n".join(lines),
            sources=self._extraction_sources(ranked),
        )

    def _people_extractions_answer(self, rows: list[dict], movement_type: str, tokens: set[str]) -> AnalyticalAnswer:
        use_billed = bool(tokens & {"cliente", "clientes", "faturado", "faturados"})
        key = "billed" if use_billed else "supplier"
        totals: dict[str, dict] = {}
        for row in rows:
            name = row[key] or "NAO IDENTIFICADO"
            if name not in totals:
                totals[name] = {"total": Decimal("0.00"), "count": 0}
            totals[name]["total"] += row["value"]
            totals[name]["count"] += 1
        ranked = sorted(totals.items(), key=lambda item: item[1]["total"], reverse=True)[:8]
        label = self._movement_label(movement_type)
        if not ranked:
            return AnalyticalAnswer(answer=f"Nao encontrei pessoas nas extracoes de {label}.", sources=[])
        lines = [
            f"{index}. {name} - {data['count']} extracao(oes) - {self._format_currency(data['total'])}"
            for index, (name, data) in enumerate(ranked, start=1)
        ]
        return AnalyticalAnswer(
            answer=f"Nao encontrei movimentos lancados. Resumo por pessoa nas extracoes de {label}:\n" + "\n".join(lines),
            sources=self._extraction_sources(rows[:8]),
        )

    def _classification_extractions_answer(self, rows: list[dict], movement_type: str) -> AnalyticalAnswer:
        totals: dict[str, dict] = {}
        for row in rows:
            names = [item.strip() for item in row["classifications"].split(";") if item.strip()] or ["SEM CLASSIFICACAO"]
            for name in names:
                if name not in totals:
                    totals[name] = {"total": Decimal("0.00"), "count": 0}
                totals[name]["total"] += row["value"]
                totals[name]["count"] += 1
        ranked = sorted(totals.items(), key=lambda item: item[1]["total"], reverse=True)[:8]
        label = self._movement_label(movement_type)
        if not ranked:
            return AnalyticalAnswer(answer=f"Nao encontrei classificacoes nas extracoes de {label}.", sources=[])
        lines = [
            f"{index}. {name} - {data['count']} extracao(oes) - {self._format_currency(data['total'])}"
            for index, (name, data) in enumerate(ranked, start=1)
        ]
        return AnalyticalAnswer(
            answer=f"Nao encontrei movimentos lancados. Resumo por classificacao nas extracoes de {label}:\n" + "\n".join(lines),
            sources=self._extraction_sources(rows[:8]),
        )

    def _retrieve(self, query: str, documents: list[RetrievedDocument], mode: str) -> list[RetrievedDocument]:
        if mode == self.EMBEDDINGS:
            return self._retrieve_by_embeddings(query, documents)
        return self._retrieve_simple(query, documents)

    def _retrieve_simple(self, query: str, documents: list[RetrievedDocument]) -> list[RetrievedDocument]:
        query_tokens = set(self._expanded_tokens(query))
        ranked = []
        for document in documents:
            document_tokens = self._expanded_tokens(document.text)
            score = sum(1 for token in query_tokens if token in document_tokens)
            if score:
                ranked.append(
                    RetrievedDocument(
                        source=document.source,
                        title=document.title,
                        text=document.text,
                        score=float(score),
                    )
                )

        if not ranked:
            ranked = [
                RetrievedDocument(
                    source=document.source,
                    title=document.title,
                    text=document.text,
                    score=0.0,
                )
                for document in documents[:5]
            ]

        return sorted(ranked, key=lambda item: item.score, reverse=True)[:5]

    def _retrieve_by_embeddings(self, query: str, documents: list[RetrievedDocument]) -> list[RetrievedDocument]:
        query_vector = self._text_vector(query)
        ranked = []
        for document in documents:
            score = self._cosine_similarity(query_vector, self._text_vector(document.text))
            if score > 0:
                ranked.append(
                    RetrievedDocument(
                        source=document.source,
                        title=document.title,
                        text=document.text,
                        score=score,
                    )
                )

        if not ranked:
            ranked = [
                RetrievedDocument(
                    source=document.source,
                    title=document.title,
                    text=document.text,
                    score=0.0,
                )
                for document in documents[:5]
            ]

        return sorted(ranked, key=lambda item: item.score, reverse=True)[:5]

    def _generate_response(self, user_query: str, retrieved: list[RetrievedDocument], mode: str) -> tuple[str, str]:
        context = self._context_text(retrieved)
        api_key = self._gemini_api_key()
        if api_key:
            try:
                return self._generate_with_gemini(user_query, context, mode), "gemini"
            except GeminiAuthenticationError:
                raise
            except Exception:
                return f"{self.gemini_key_warning}\n\n{self._fallback_answer(user_query, retrieved, mode)}", "local (database)"

        return f"{self.gemini_key_warning}\n\n{self._fallback_answer(user_query, retrieved, mode)}", "local (database)"

    def _generate_analytical_response(self, user_query: str, analytical: AnalyticalAnswer, mode: str) -> tuple[str, str]:
        context = (
            "Resultado calculado diretamente no banco de dados. "
            "Preserve os numeros, totais, quantidades e entidades exatamente como estao.\n\n"
            f"Resposta calculada: {analytical.answer}\n\n"
            f"Fontes:\n{self._context_text(analytical.sources)}"
        )
        api_key = self._gemini_api_key()
        if api_key:
            try:
                return self._generate_with_gemini(user_query, context, mode), "gemini"
            except GeminiAuthenticationError:
                raise
            except Exception:
                return f"{self.gemini_key_warning}\n\n{analytical.answer}", "local (database)"

        return f"{self.gemini_key_warning}\n\n{analytical.answer}", "local (database)"

    def _generate_with_gemini(self, user_query: str, context: str, mode: str) -> str:
        from google import genai

        client = genai.Client(api_key=self._gemini_api_key())
        prompt = f"""
Voce e um assistente de gestao administrativo-financeira.
Responda em portugues do Brasil, de forma clara, objetiva e fundamentada apenas nos dados recuperados do banco.
Se os dados nao forem suficientes, diga quais informacoes faltam.
Se a pergunta citar mais de um documento, responda cada um em secao separada e nao reutilize o mesmo resumo para documentos diferentes.

Modo RAG utilizado: {mode}

Dados recuperados do banco:
{context}

Pergunta do usuario:
{user_query}
"""
        try:
            response = client.models.generate_content(
                model=getattr(settings, "GEMINI_RAG_MODEL", "gemini-3.1-flash-lite"),
                contents=prompt,
            )
            return (response.text or "").strip() or self._fallback_answer(user_query, [], mode)
        except Exception as exc:
            if looks_like_gemini_auth_error(exc):
                raise GeminiAuthenticationError("Chave do Gemini inválida ou expirada.") from exc
            raise

    def _fallback_answer(self, user_query: str, retrieved: list[RetrievedDocument], mode: str) -> str:
        if not retrieved:
            return (
                "Nao encontrei registros suficientes no banco para responder com seguranca. "
                f"A pergunta consultada foi: {user_query}"
            )

        source_lines = []
        for item in retrieved[:3]:
            source_lines.append(f"- {item.title}: {item.text}")

        mode_label = "RAG com embeddings" if mode == self.EMBEDDINGS else "RAG simples"
        return (
            f"Consulta respondida com {mode_label} usando os dados recuperados do banco. "
            "Principais evidencias encontradas:\n"
            + "\n".join(source_lines)
            + "\n\nUsei somente os registros retornados pela recuperacao para fundamentar esta resposta."
        )

    def _explicit_documents_answer(self, query: str, document_numbers: list[str]) -> AnalyticalAnswer | None:
        movements = list(
            MovimentoContas.objects.select_related("pessoa", "faturado")
            .prefetch_related("classificacoes", "parcelas")
            .filter(ativo=True)
        )
        movements_by_number = {self._document_key(item.numero_documento): item for item in movements if self._document_key(item.numero_documento)}

        extractions = list(
            InvoiceExtraction.objects.filter(status=InvoiceExtraction.Status.SUCCESS).order_by("-created_at")[:100]
        )
        extractions_by_number: dict[str, InvoiceExtraction] = {}
        for extraction in extractions:
            data = extraction.result_json or {}
            number = self._safe_str(data.get("numero_nota_fiscal")) if isinstance(data, dict) else ""
            key = self._document_key(number)
            if key and key not in extractions_by_number:
                extractions_by_number[key] = extraction

        sections = []
        sources = []
        query_tokens = set(self._tokens(query))
        wants_food_detail = bool(query_tokens & {"praga", "pragas", "doenca", "doencas"})
        wants_human_detail = bool(query_tokens & {"humano", "humanos", "saude"})

        for number in document_numbers:
            key = self._document_key(number)
            movement = movements_by_number.get(key)
            if movement is not None:
                sections.append(self._describe_movement_for_query(movement, wants_food_detail=wants_food_detail, wants_human_detail=wants_human_detail))
                sources.append(self._movement_document(movement, score=1.0))
                continue

            extraction = extractions_by_number.get(key)
            if extraction is not None:
                sections.append(self._describe_extraction_for_query(extraction, wants_food_detail=wants_food_detail, wants_human_detail=wants_human_detail))
                sources.append(
                    RetrievedDocument(
                        source=f"InvoiceExtraction:{extraction.id}",
                        title=f"Extracao {extraction.id} - {extraction.file_name}",
                        text=f"Nota {number}.",
                        score=1.0,
                    )
                )
                continue

            sections.append(f"{number}: nao localizado em movimentos ativos nem extracoes concluidas.")

        if not sections:
            return None

        return AnalyticalAnswer(answer="\n\n".join(sections), sources=self._unique_sources(sources))

    def _describe_movement_for_query(self, movement: MovimentoContas, *, wants_food_detail: bool, wants_human_detail: bool) -> str:
        data = movement.dados_extraidos or {}
        products = self._product_descriptions(data)
        classifications = ", ".join(item.descricao for item in movement.classificacoes.all()) or "SEM CLASSIFICACAO"
        product_lines = [f"- {item}" for item in products] or ["- Sem itens identificados"]
        target_lines = self._product_targets(products)
        if not target_lines:
            target_lines = ["Nao foi possivel inferir alvo fitossanitario apenas pelo nome dos produtos."]
        human_line = "Nao existe evidencia suficiente no nome dos produtos para afirmar dano aos seres humanos; isso depende da FISPQ/rotulo." if wants_human_detail else "Seguranca humana nao avaliada nesta consulta."
        if wants_food_detail:
            human_line = "Nao foi identificado alvo fitossanitario especifico para os seres humanos; a inferencia depende do nome do produto e da FISPQ."
        return (
            f"Documento {movement.numero_documento}:\n"
            f"- Tipo: {self._movement_label(movement.tipo)}\n"
            f"- Pessoa: {movement.pessoa.razao_social}\n"
            f"- Faturado: {movement.faturado.razao_social}\n"
            f"- Emissao: {movement.data_emissao}\n"
            f"- Valor total: {self._format_currency(movement.valor_total)}\n"
            f"- Classificacao: {classifications}\n"
            f"- Itens:\n" + "\n".join(product_lines) + "\n"
            f"- Alvo inferido:\n" + "\n".join(f"  * {line}" for line in target_lines) + "\n"
            f"- Nota de seguranca: {human_line}"
        )

    def _describe_extraction_for_query(self, extraction: InvoiceExtraction, *, wants_food_detail: bool, wants_human_detail: bool) -> str:
        data = extraction.result_json or {}
        supplier = (data.get("fornecedor") or {}).get("razao_social", "") if isinstance(data, dict) else ""
        billed = ((data.get("faturado") or {}).get("nome_completo") or (data.get("faturado") or {}).get("razao_social", "")) if isinstance(data, dict) else ""
        classifications = "; ".join(
            self._safe_str(item.get("categoria"))
            for item in data.get("classificacoes_despesa", [])
            if isinstance(item, dict)
        )
        products = self._product_descriptions(data)
        product_lines = [f"- {item}" for item in products] or ["- Sem itens identificados"]
        target_lines = self._product_targets(products)
        if not target_lines:
            target_lines = ["Nao foi possivel inferir alvo fitossanitario apenas pelo nome dos produtos."]
        human_line = "Nao existe evidencia suficiente no nome dos produtos para afirmar dano aos seres humanos; isso depende da FISPQ/rotulo." if wants_human_detail else "Seguranca humana nao avaliada nesta consulta."
        if wants_food_detail:
            human_line = "Nao foi identificado alvo fitossanitario especifico para os seres humanos; a inferencia depende do nome do produto e da FISPQ."
        return (
            f"Documento {self._safe_str(data.get('numero_nota_fiscal')) or extraction.id}:\n"
            f"- Fornecedor: {supplier or 'Sem'}\n"
            f"- Faturado: {billed or 'Sem'}\n"
            f"- Valor total: {self._format_currency(self._decimal_from_data(data.get('valor_total')))}\n"
            f"- Classificacao: {classifications or 'Sem'}\n"
            f"- Itens:\n" + "\n".join(product_lines) + "\n"
            f"- Alvo inferido:\n" + "\n".join(f"  * {line}" for line in target_lines) + "\n"
            f"- Nota de seguranca: {human_line}"
        )

    def _product_descriptions(self, data: dict) -> list[str]:
        products = data.get("produtos", []) if isinstance(data, dict) else []
        descriptions = []
        for item in products:
            if not isinstance(item, dict):
                continue
            name = self._safe_str(item.get("descricao") or item.get("item") or item.get("nome"))
            if not name:
                continue
            lot = self._safe_str(item.get("lote") or item.get("numero_lote"))
            extra = self._safe_str(item.get("observacao") or item.get("observacoes"))
            chunks = [name]
            if lot:
                chunks.append(f"Lote: {lot}")
            if extra:
                chunks.append(extra)
            descriptions.append(" | ".join(chunks))
        return descriptions

    def _product_targets(self, products: list[str]) -> list[str]:
        targets = []
        seen = set()
        for product in products:
            normalized = self._normalize_text(product)
            if any(token in normalized for token in ("fungicida", "fungicidas")):
                target = "Doencas fungicas"
            elif any(token in normalized for token in ("herbicida", "herbicidas")):
                target = "Plantas daninhas"
            elif any(token in normalized for token in ("inseticida", "inseticidas", "pesticida", "pesticidas")):
                target = "Pragas"
            elif any(token in normalized for token in ("neutralizador", "condicionador", "corretivo", "melhorador")):
                target = "Correcao de solo / ajuste de acidez"
            else:
                target = "Nao identificado pelo nome do produto"
            if target not in seen:
                seen.add(target)
                targets.append(target)
        return targets

    def _normalize_text(self, value: str) -> str:
        normalized = self._safe_str(value).lower()
        normalized = unicodedata.normalize("NFKD", normalized)
        normalized = "".join(char for char in normalized if not unicodedata.combining(char))
        normalized = re.sub(r"[^a-z0-9 ]+", " ", normalized)
        return " ".join(normalized.split())

    def _explicit_document_numbers(self, query: str) -> list[str]:
        pattern = re.compile(
            r"\b(?:\d{3}(?:\.\d{3}){2}(?:-\d+)?|\d{6,}|[0-9A-Za-z]{3,}(?:[./-][0-9A-Za-z]{2,})+)\b"
        )
        numbers = []
        seen = set()
        for match in pattern.findall(self._safe_str(query)):
            if match in seen:
                continue
            seen.add(match)
            numbers.append(match)
        return numbers

    def _document_key(self, value: str) -> str:
        normalized = self._safe_str(value).upper()
        normalized = re.sub(r"[^0-9A-Z]+", "", normalized)
        return normalized

    def _movement_sources(self, movements: list[MovimentoContas]) -> list[RetrievedDocument]:
        return [self._movement_document(item, score=1.0) for item in movements]

    def _extraction_sources(self, rows: list[dict]) -> list[RetrievedDocument]:
        sources = []
        for row in rows:
            extraction = row["extraction"]
            sources.append(
                RetrievedDocument(
                    source=f"InvoiceExtraction:{extraction.id}",
                    title=f"Extracao {extraction.id} - {extraction.file_name}",
                    text=(
                        f"Nota {row['number']}. Tipo inferido {row['type']} ({self._movement_label(row['type'])}). "
                        f"Fornecedor {row['supplier']}. Faturado {row['billed']}. "
                        f"Valor total {self._money(row['value'])}. Classificacoes {row['classifications']}."
                    ),
                    score=1.0,
                )
            )
        return sources

    def _movement_document(self, movement: MovimentoContas, score: float = 1.0) -> RetrievedDocument:
        classes = ", ".join(item.descricao for item in movement.classificacoes.all())
        parcels = self._parcels_text(movement.parcelas.all())
        return RetrievedDocument(
            source=f"MovimentoContas:{movement.id}",
            title=f"Movimento {movement.id} - {movement.numero_documento}",
            text=(
                f"Movimento {movement.numero_documento}. Tipo {movement.tipo} ({self._movement_label(movement.tipo)}). "
                f"Pessoa {movement.pessoa.razao_social}. Faturado {movement.faturado.razao_social}. "
                f"Data de emissao {movement.data_emissao}. Valor total {self._money(movement.valor_total)}. "
                f"Classificacoes {classes}. Parcelas {parcels}. Observacoes {movement.observacoes}."
            ),
            score=score,
        )

    def _unique_sources(self, sources: list[RetrievedDocument]) -> list[RetrievedDocument]:
        unique = []
        seen = set()
        for source in sources:
            if source.source in seen:
                continue
            seen.add(source.source)
            unique.append(source)
        return unique

    def _movement_label(self, movement_type: str) -> str:
        if movement_type == MovimentoContas.Tipo.APAGAR:
            return "contas a pagar"
        if movement_type == MovimentoContas.Tipo.ARECEBER:
            return "contas a receber"
        return "todos os movimentos"

    def _format_currency(self, value: Decimal) -> str:
        quantized = Decimal(value).quantize(Decimal("0.01"))
        integer, decimal = f"{quantized:.2f}".split(".")
        chunks = []
        while integer:
            chunks.insert(0, integer[-3:])
            integer = integer[:-3]
        return f"R$ {'.'.join(chunks)},{decimal}"

    def _database_documents(self) -> list[RetrievedDocument]:
        documents: list[RetrievedDocument] = []

        for extraction in InvoiceExtraction.objects.order_by("-created_at")[:40]:
            data = extraction.result_json or {}
            supplier = data.get("fornecedor", {}) if isinstance(data, dict) else {}
            billed = data.get("faturado", {}) if isinstance(data, dict) else {}
            products = data.get("produtos", []) if isinstance(data, dict) else []
            classifications = data.get("classificacoes_despesa", []) if isinstance(data, dict) else []
            products_text = "; ".join(self._safe_str(item.get("descricao")) for item in products if isinstance(item, dict))
            classifications_text = "; ".join(
                self._safe_str(item.get("categoria")) for item in classifications if isinstance(item, dict)
            )
            documents.append(
                RetrievedDocument(
                    source=f"InvoiceExtraction:{extraction.id}",
                    title=f"Extracao {extraction.id} - {extraction.file_name}",
                    text=(
                        f"Arquivo {extraction.file_name}. Status {extraction.status}. Provedor {extraction.provider}. "
                        f"Nota {data.get('numero_nota_fiscal', '') if isinstance(data, dict) else ''}. "
                        f"Fornecedor {supplier.get('razao_social', '')}. Faturado {billed.get('nome_completo', '') or billed.get('razao_social', '')}. "
                        f"Valor total {data.get('valor_total', '') if isinstance(data, dict) else ''}. "
                        f"Produtos {products_text}. Classificacoes {classifications_text}."
                    ),
                    score=0.0,
                )
            )

        for movement in MovimentoContas.objects.select_related("pessoa", "faturado").prefetch_related("classificacoes").order_by("-created_at")[:40]:
            documents.append(self._movement_document(movement, score=0.0))

        for person in Pessoa.objects.order_by("razao_social")[:30]:
            documents.append(
                RetrievedDocument(
                    source=f"Pessoa:{person.id}",
                    title=f"Pessoa {person.id} - {person.razao_social}",
                    text=(
                        f"Pessoa {person.razao_social}. Fantasia {person.nome_fantasia}. "
                        f"Documento {person.cnpj or person.cpf}. Municipio {person.municipio}. UF {person.uf}. "
                        f"Fornecedor {person.is_fornecedor}. Cliente {person.is_cliente}. Faturado {person.is_faturado}. "
                        f"Ativo {person.ativo}."
                    ),
                    score=0.0,
                )
            )

        for classification in Classificacao.objects.order_by("tipo", "descricao")[:30]:
            documents.append(
                RetrievedDocument(
                    source=f"Classificacao:{classification.id}",
                    title=f"Classificacao {classification.id} - {classification.descricao}",
                    text=(
                        f"Classificacao {classification.descricao}. Tipo {classification.tipo}. "
                        f"Ativo {classification.ativo}."
                    ),
                    score=0.0,
                )
            )

        return documents

    def _parcels_text(self, parcels: Iterable[ParcelaContas]) -> str:
        return "; ".join(
            f"{item.identificacao or item.numero} vencimento {item.data_vencimento} valor {self._money(item.valor)}"
            for item in parcels
        )

    def _context_text(self, retrieved: list[RetrievedDocument]) -> str:
        if not retrieved:
            return "Nenhum dado recuperado."
        return "\n".join(
            f"[{index}] Fonte: {item.source}; Titulo: {item.title}; Score: {item.score:.4f}; Conteudo: {item.text}"
            for index, item in enumerate(retrieved, start=1)
        )

    def _text_vector(self, text: str) -> Counter:
        return Counter(self._expanded_tokens(text))

    def _cosine_similarity(self, left: Counter, right: Counter) -> float:
        if not left or not right:
            return 0.0
        common = set(left) & set(right)
        numerator = sum(left[token] * right[token] for token in common)
        left_norm = math.sqrt(sum(value * value for value in left.values()))
        right_norm = math.sqrt(sum(value * value for value in right.values()))
        if not left_norm or not right_norm:
            return 0.0
        return numerator / (left_norm * right_norm)

    def _tokens(self, text: str) -> list[str]:
        normalized = unicodedata.normalize("NFKD", self._safe_str(text).lower())
        normalized = "".join(char for char in normalized if not unicodedata.combining(char))
        normalized = re.sub(r"[^a-z0-9]+", " ", normalized)
        return [token for token in normalized.split() if len(token) > 2]

    def _expanded_tokens(self, text: str) -> list[str]:
        tokens = self._tokens(text)
        expanded = list(tokens)
        synonyms = {
            "apagar": ["pagar", "despesa", "fornecedor", "conta"],
            "pagar": ["apagar", "despesa", "fornecedor", "conta"],
            "despesa": ["pagar", "apagar", "custo"],
            "areceber": ["receber", "receita", "cliente", "conta"],
            "receber": ["areceber", "receita", "cliente", "conta"],
            "receita": ["receber", "areceber", "faturamento"],
            "valor": ["total", "soma", "montante"],
            "total": ["valor", "soma", "montante"],
            "soma": ["total", "valor", "somar"],
            "classificacao": ["categoria", "despesa", "receita"],
            "categoria": ["classificacao"],
            "vencimento": ["parcela", "duplicata", "vencer"],
            "parcela": ["vencimento", "duplicata"],
        }
        for token in tokens:
            expanded.extend(synonyms.get(token, []))
        return expanded

    def _money(self, value: Decimal) -> str:
        return f"{value:.2f}"

    def _decimal_from_data(self, value) -> Decimal:
        if isinstance(value, Decimal):
            return value
        if value in (None, ""):
            return Decimal("0.00")
        cleaned = str(value).replace("R$", "").replace(" ", "").replace(".", "").replace(",", ".")
        try:
            return Decimal(cleaned)
        except Exception:
            return Decimal("0.00")

    def _safe_str(self, value) -> str:
        if value is None:
            return ""
        return str(value).strip()

    def _gemini_api_key(self) -> str:
        if self.api_key:
            return self.api_key
        return str(getattr(settings, "GEMINI_API_KEY", "") or "").strip()
