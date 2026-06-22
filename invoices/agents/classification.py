from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher


class ExpenseClassificationAgent:
    categories = [
        (
            "INSUMOS AGRICOLAS",
            [
                "semente",
                "sementes",
                "sementinha",
                "insumo",
                "insumos",
                "fertilizante",
                "fertilizantes",
                "defensivo agricola",
                "defensivos agricola",
                "fertilizante agricola",
                "fertilizantes agricola",
                "defensivo",
                "fungicida",
                "fungicidas",
                "herbicida",
                "herbicidas",
                "inseticida",
                "inseticidas",
                "pesticida",
                "pesticidas",
                "adubo",
                "adubos",
                "corretivo",
                "corretivos",
                "calcario",
                "calcário",
                "ureia",
                "nitrato",
                "fosfato",
                "potassio",
                "inoculante",
                "substrato",
                "muda",
                "mudas",
                "adubacao",
                "micronutriente",
                "biologico",
                "bioinsumo",
                "bioinsumos",
                "adubacao",
                "adubacao de plantio",
                "bioestimulante",
                "nucleo alimentar",
                "nucleo",
                "foliar",
                "adubo organico",
                "adubo químico",
                "defensivo agricola",
                "defensivos agricola",
                "fungicida",
                "fungicidas",
                "herbicida",
                "herbicidas",
                "inseticida",
                "inseticidas",
                "pesticida",
                "pesticidas",
                "biofertilizante",
                "corretivo",
                "corretivos",
                "calcario",
                "calcário",
                "ureia",
                "nitrato",
                "fosfato",
                "potassio",
                "inoculante",
                "micronutriente",
                "fertilizante agricola",
                "fertilizantes agricola",
                "adubos",
                "sementinha",
                "sementes",
            ],
        ),
        (
            "MANUTENCAO E OPERACAO",
            [
                "oleo diesel",
                "diesel",
                "combustivel",
                "combustível",
                "lubrificante",
                "lubrificantes",
                "graxa",
                "peca",
                "peça",
                "parafuso",
                "rolamento",
                "pneu",
                "camara de ar",
                "camara",
                "filtro",
                "filtros",
                "correia",
                "ferramenta",
                "ferramentas",
                "motor",
                "bomba",
                "mangueira",
                "trator",
                "manutencao",
                "manutenção",
                "reparo",
                "reparos",
                "conserto",
                "consertos",
                "revisao",
                "revisão",
                "retificacao",
                "troca de oleo",
                "troca de filtro",
                "troca de oleo do motor",
                "filtro de ar",
                "filtro de oleo",
                "fluido hidraulico",
                "fluido hidráulico",
                "hidraulica",
                "hidráulica",
                "bomba de agua",
                "sistema hidraulico",
                "sistema hidráulico",
                "neutralizador de acidez",
                "neutralizadores de acidez",
                "condicionador de solo",
                "condicionadores de solo",
                "corretivo de acidez",
                "corretivos de acidez",
                "melhorador de solo",
                "melhoradores de solo",
            ],
        ),
        (
            "RECURSOS HUMANOS",
            [
                "mao de obra",
                "mão de obra",
                "salario",
                "salário",
                "encargo",
                "folha",
                "admissao",
                "admissão",
                "terceirizacao",
                "terceirização",
                "diaria",
                "diária",
                "adicional noturno",
                "beneficio",
                "benefícios",
                "fretamento",
                "encargos trabalhistas",
                "férias",
                "ferias",
                "13o salario",
                "decimo terceiro",
            ],
        ),
        (
            "SERVICOS OPERACIONAIS",
            [
                "frete",
                "transporte",
                "colheita",
                "secagem",
                "armazenagem",
                "pulverizacao",
                "pulverização",
                "servico de transporte",
                "serviço de transporte",
                "servico operacional",
                "serviço operacional",
                "locacao de maquina",
                "locação de máquina",
                "terceirizacao agricola",
                "preparo de campo",
                "logistica",
                "frete internacional",
                "frete interno",
                "terceirizacao",
                "analise tecnica",
                "análise tecnica",
                "assistencia tecnica",
                "assistência técnica",
                "consultoria operacional",
                "serviço mecanico",
                "servicos mecanicos",
                "servico de colheita",
                "armazem",
                "processamento",
            ],
        ),
        (
            "INFRAESTRUTURA E UTILIDADES",
            [
                "energia",
                "arrendamento",
                "construcao",
                "construção",
                "reforma",
                "cimento",
                "tijolo",
                "material de construcao",
                "material de construção",
                "material hidráulico",
                "material hidraulico",
                "hidraulico",
                "hidráulico",
                "hidraulica",
                "hidráulica",
                "cano",
                "tubo",
                "torneira",
                "conexao",
                "conexão",
                "canalizacao",
                "canalização",
                "placa de cimento",
                "cimento queimado",
                "energia",
                "agua",
                "água",
                "conta de luz",
                "conta de energia",
                "energia eletrica",
                "energia elétrica",
                "internet",
                "telefone",
                "telefonia",
                "combustivel do caminhão",
                "cimento armado",
                "cimento simples",
            ],
        ),
        (
            "ADMINISTRATIVAS",
            [
                "honorario",
                "honorário",
                "contabil",
                "advocaticio",
                "advocati",
                "advocacia",
                "bancaria",
                "financeira",
                "papelaria",
                "consultoria",
                "cartorio",
                "cartório",
                "consultoria juridica",
                "consultoria jurídica",
                "advogado",
                "auditoria",
                "contabilidade",
                "material de escritorio",
                "material de escritório",
                "papelaria",
                "taxa bancária",
                "assessoria",
            ],
        ),
        (
            "SEGUROS E PROTECAO",
            [
                "seguro agricola",
                "seguro agrícola",
                "seguro de ativos",
                "seguro prestamista",
                "seguros",
                "seguradora",
                "protecao",
                "proteção",
                "rastreador",
                "rastreamento",
                "rastreador veicular",
            ],
        ),
        (
            "IMPOSTOS E TAXAS",
            [
                "itr",
                "iptu",
                "ipva",
                "incra",
                "ccir",
                "taxa",
                "taxas",
                "tributo",
                "imposto",
                "emolumento",
                "iss",
                "icms",
                "pis",
                "cofins",
                "simples nacional",
                "fiscal",
                "juros",
            ],
        ),
        (
            "INVESTIMENTOS",
            [
                "maquina",
                "máquina",
                "implemento",
                "veiculo",
                "veículo",
                "imovel",
                "imóvel",
                "infraestrutura rural",
                "colheitadeira",
                "equipamento novo",
                "equipamentos novos",
                "terra",
                "terreno",
                "obra de ampliacao",
            ],
        ),
    ]

    default_category = {
        "categoria": "ADMINISTRATIVAS",
        "justificativa": "Nao foi possivel identificar um padrao de categoria conhecido para os produtos informados.",
    }

    @property
    def official_categories(self) -> set[str]:
        return {self._normalize(category) for category, _ in self.categories}

    def classify(self, products: list[dict]) -> list[dict]:
        descriptions = [str(item.get("descricao", "")) for item in products if isinstance(item, dict)]
        if not descriptions:
            return [self.default_category]

        category_scores: dict[str, int] = {}
        category_evidence: dict[str, tuple[str, str]] = {}

        for product_text in descriptions:
            normalized_product = self._normalize_text(product_text)
            if not normalized_product:
                continue
            for category, keywords in self.categories:
                for keyword in keywords:
                    score = self._match_score(normalized_product, self._normalize(keyword))
                    if score <= 0:
                        continue
                    category_scores[category] = category_scores.get(category, 0) + score
                    if score > category_scores[category] - score:
                        category_evidence[category] = (keyword, product_text)

        if not category_scores:
            return [self.default_category]

        category = self._select_best_category(category_scores)
        if not category:
            return [self.default_category]

        keyword, source_text = category_evidence.get(category, ("Classificacao textual", descriptions[0]))
        return [
            {
                "categoria": category,
                "justificativa": f"Classificacao baseada no termo identificado: {keyword}. Origem: {self._shorten_text(source_text)}.",
            }
        ]

    def _select_best_category(self, scores: dict[str, int]) -> str | None:
        if not scores:
            return None

        top_score = max(scores.values())
        if top_score <= 0:
            return None

        tied = {category for category, score in scores.items() if score == top_score}
        if len(tied) == 1:
            return next(iter(tied))

        # Em caso de empate, seleciona ordem deterministica por total de palavras da categoria.
        return sorted(tied, key=lambda item: (len(item.split()), item))[0]

    def is_official_category(self, category: str) -> bool:
        return self._normalize(category) in self.official_categories

    def official_descriptions(self) -> list[str]:
        return [category for category, _ in self.categories]

    def has_only_official(self, classifications: list[dict]) -> bool:
        if not isinstance(classifications, list) or not classifications:
            return False
        for item in classifications:
            if not isinstance(item, dict):
                return False
            if not self.is_official_category(item.get("categoria", "")):
                return False
        return True

    def _match_score(self, normalized_text: str, normalized_keyword: str) -> int:
        if not normalized_text or not normalized_keyword:
            return 0
        if not normalized_keyword:
            return 0
        if " " in normalized_keyword:
            if normalized_keyword in normalized_text:
                words = len(normalized_keyword.split())
                return 100 + (words * 15)
            return 0

        tokens = set(normalized_text.split())
        if normalized_keyword in tokens:
            return 60
        if self._fuzzy_match_in_tokens(normalized_keyword, tokens):
            return 35
        return 0

    @classmethod
    def _fuzzy_match_in_tokens(cls, normalized_keyword: str, tokens: set[str]) -> bool:
        for token in tokens:
            if abs(len(token) - len(normalized_keyword)) > 2:
                continue
            if len(token) < 4:
                continue
            if SequenceMatcher(None, token, normalized_keyword).ratio() >= 0.85:
                return True
        return False

    @staticmethod
    def _normalize(value: str) -> str:
        value = value.lower()
        value = unicodedata.normalize("NFKD", value)
        return "".join(char for char in value if not unicodedata.combining(char))

    @classmethod
    def _normalize_text(cls, value: str) -> str:
        normalized = cls._normalize(value)
        normalized = re.sub(r"[^a-z0-9 ]+", " ", normalized)
        return " ".join(normalized.split())

    @classmethod
    def _shorten_text(cls, value: str, limit: int = 90) -> str:
        value = (value or "").strip()
        if len(value) <= limit:
            return value
        return value[: limit - 3].strip() + "..."
