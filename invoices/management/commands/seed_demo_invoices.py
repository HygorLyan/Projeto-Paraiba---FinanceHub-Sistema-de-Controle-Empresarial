from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from invoices.models import Classificacao, InvoiceExtraction, MovimentoContas, ParcelaContas, Pessoa


class Command(BaseCommand):
    help = "Insere notas fiscais PDF simuladas, extrações e movimentos financeiros para testes locais."

    supplier_names = [
        "AGREX DO BRASIL LTDA",
        "ELBA CALCARIO LTDA",
        "RIVEMA MAQUINAS AGRICOLAS E PECAS LTDA",
        "CTVA PROTECAO DE CULTIVOS LTDA",
        "EMPRESA FORNECEDORA LTDA",
        "COOPERATIVA AGRO PARAIBA",
        "TRANSPORTES SERTAO LTDA",
        "OFICINA TRATOR NORDESTE LTDA",
    ]
    billed_names = [
        "FULANO DA SILVA",
        "BELTRANO DE SOUZA",
        "CLIENTE EXEMPLO",
        "FAZENDA BOA SAFRA LTDA",
        "SITIO LAGOA VERDE",
        "AGROPECUARIA PARAIBA LTDA",
    ]
    expense_products = [
        ("Oleo Diesel S10", "MANUTENCAO E OPERACAO"),
        ("Neutralizador de acidez do solo", "MANUTENCAO E OPERACAO"),
        ("Fertilizante 15.15.15", "INSUMOS AGRICOLAS"),
        ("Calcario dolomitico granulado", "INSUMOS AGRICOLAS"),
        ("Kit cabo aco e fixacoes", "MANUTENCAO E OPERACAO"),
        ("Material hidraulico para irrigacao", "INFRAESTRUTURA E UTILIDADES"),
        ("Frete de insumos agricolas", "SERVICOS OPERACIONAIS"),
        ("Seguro agricola safra", "SEGUROS E PROTECAO"),
        ("Taxa e emolumento fiscal", "IMPOSTOS E TAXAS"),
    ]
    revenue_products = [
        ("Venda de soja em graos", "RECEITA OPERACIONAL"),
        ("Prestacao de servico agricola", "RECEITA OPERACIONAL"),
        ("Faturamento de consultoria rural", "RECEITA OPERACIONAL"),
        ("Venda de milho ensacado", "RECEITA OPERACIONAL"),
    ]

    def add_arguments(self, parser) -> None:
        parser.add_argument("--count", type=int, default=200, help="Quantidade de notas simuladas a criar.")
        parser.add_argument("--prefix", default="DEMO", help="Prefixo dos documentos gerados.")

    @transaction.atomic
    def handle(self, *args, **options) -> None:
        count = max(1, int(options["count"]))
        prefix = str(options["prefix"]).strip().upper() or "DEMO"

        created_extractions = 0
        created_movements = 0

        for index in range(1, count + 1):
            movement_type = MovimentoContas.Tipo.APAGAR if index % 4 else MovimentoContas.Tipo.ARECEBER
            product_name, classification_name = self._product_for(index, movement_type)
            supplier = self._person_for(index, self.supplier_names, role="fornecedor")
            billed = self._person_for(index + 3, self.billed_names, role="faturado")
            classification = self._classification_for(movement_type, classification_name)

            issue_date = date(2024, 1, 1) + timedelta(days=index % 330)
            amount = self._amount_for(index, movement_type)
            document_number = f"{prefix}-{movement_type}-{index:04d}"
            file_name = f"{prefix.lower()}-nota-{index:04d}.pdf"

            data = self._result_json(
                document_number=document_number,
                issue_date=issue_date,
                amount=amount,
                supplier=supplier,
                billed=billed,
                product_name=product_name,
                classification_name=classification_name,
                movement_type=movement_type,
            )

            extraction, extraction_created = InvoiceExtraction.objects.get_or_create(
                file_name=file_name,
                defaults={
                    "file_size": 120_000 + (index * 137),
                    "provider": "demo",
                    "status": InvoiceExtraction.Status.SUCCESS,
                    "result_json": data,
                    "movement_type": movement_type,
                },
            )
            if extraction_created:
                created_extractions += 1
            else:
                extraction.result_json = data
                extraction.provider = "demo"
                extraction.status = InvoiceExtraction.Status.SUCCESS
                extraction.movement_type = movement_type
                extraction.save(update_fields=["result_json", "provider", "status", "movement_type", "updated_at"])

            movement, movement_created = MovimentoContas.objects.get_or_create(
                tipo=movement_type,
                numero_documento=document_number,
                defaults={
                    "pessoa": supplier,
                    "faturado": billed,
                    "data_emissao": issue_date,
                    "valor_total": amount,
                    "observacoes": "Registro demonstrativo criado diretamente no banco para testes RAG.",
                    "dados_extraidos": data,
                    "ativo": True,
                },
            )
            if movement_created:
                created_movements += 1
            else:
                movement.pessoa = supplier
                movement.faturado = billed
                movement.data_emissao = issue_date
                movement.valor_total = amount
                movement.observacoes = "Registro demonstrativo criado diretamente no banco para testes RAG."
                movement.dados_extraidos = data
                movement.ativo = True
                movement.save()

            movement.classificacoes.set([classification])
            self._sync_installment(movement, issue_date + timedelta(days=30), amount)
            if extraction.movimento_id != movement.id:
                extraction.movimento = movement
                extraction.save(update_fields=["movimento", "updated_at"])

        self.stdout.write(
            self.style.SUCCESS(
                f"Seed concluido: {created_extractions} extracao(oes) nova(s), "
                f"{created_movements} movimento(s) novo(s), total solicitado {count}."
            )
        )

    def _person_for(self, index: int, names: list[str], role: str) -> Pessoa:
        name = names[index % len(names)]
        if role == "fornecedor":
            document = f"88{index % len(names):012d}"
            person, _ = Pessoa.objects.get_or_create(
                cnpj=document,
                defaults={
                    "razao_social": name,
                    "nome_fantasia": name[:40],
                    "municipio": "Joao Pessoa",
                    "uf": "PB",
                    "is_fornecedor": True,
                    "ativo": True,
                },
            )
            if not person.is_fornecedor or not person.ativo:
                person.is_fornecedor = True
                person.ativo = True
                person.save(update_fields=["is_fornecedor", "ativo", "updated_at"])
            return person

        document = f"777{index % len(names):08d}"
        person, _ = Pessoa.objects.get_or_create(
            cpf=document,
            defaults={
                "razao_social": name,
                "nome_fantasia": "",
                "municipio": "Campina Grande",
                "uf": "PB",
                "is_faturado": True,
                "ativo": True,
            },
        )
        if not person.is_faturado or not person.ativo:
            person.is_faturado = True
            person.ativo = True
            person.save(update_fields=["is_faturado", "ativo", "updated_at"])
        return person

    def _classification_for(self, movement_type: str, name: str) -> Classificacao:
        classification_type = Classificacao.Tipo.DESPESA if movement_type == MovimentoContas.Tipo.APAGAR else Classificacao.Tipo.RECEITA
        classification, _ = Classificacao.objects.get_or_create(
            tipo=classification_type,
            descricao=name,
            defaults={"ativo": True},
        )
        if not classification.ativo:
            classification.ativo = True
            classification.save(update_fields=["ativo", "updated_at"])
        return classification

    def _product_for(self, index: int, movement_type: str) -> tuple[str, str]:
        products = self.expense_products if movement_type == MovimentoContas.Tipo.APAGAR else self.revenue_products
        return products[index % len(products)]

    def _amount_for(self, index: int, movement_type: str) -> Decimal:
        base = Decimal("850.00") + Decimal((index * 137) % 9500)
        cents = Decimal((index * 29) % 100) / Decimal("100")
        multiplier = Decimal("1.35") if movement_type == MovimentoContas.Tipo.ARECEBER else Decimal("1.00")
        return (base * multiplier + cents).quantize(Decimal("0.01"))

    def _sync_installment(self, movement: MovimentoContas, due_date: date, amount: Decimal) -> None:
        ParcelaContas.objects.update_or_create(
            movimento=movement,
            numero=1,
            defaults={
                "identificacao": f"MOV-{movement.id}-P1",
                "data_vencimento": due_date,
                "valor": amount,
                "ativo": True,
            },
        )

    def _result_json(
        self,
        *,
        document_number: str,
        issue_date: date,
        amount: Decimal,
        supplier: Pessoa,
        billed: Pessoa,
        product_name: str,
        classification_name: str,
        movement_type: str,
    ) -> dict:
        return {
            "fornecedor": {
                "razao_social": supplier.razao_social,
                "fantasia": supplier.nome_fantasia,
                "cnpj": supplier.cnpj or "",
                "municipio": supplier.municipio,
                "uf": supplier.uf,
            },
            "faturado": {
                "nome_completo": billed.razao_social,
                "cpf": billed.cpf or "",
                "cnpj": billed.cnpj or "",
                "municipio": billed.municipio,
                "uf": billed.uf,
            },
            "numero_nota_fiscal": document_number,
            "serie": "1",
            "chave_acesso": f"25{abs(hash(document_number)) % 10**42:042d}",
            "natureza_operacao": "Compra de insumos" if movement_type == MovimentoContas.Tipo.APAGAR else "Venda de mercadoria",
            "data_emissao": issue_date.isoformat(),
            "data_saida_entrada": issue_date.isoformat(),
            "produtos": [
                {
                    "codigo": document_number[-4:],
                    "descricao": product_name,
                    "ncm": "27101921",
                    "cst": "060",
                    "cfop": "5102",
                    "unidade": "UN",
                    "quantidade": 1,
                    "valor_unitario": float(amount),
                    "valor_total": float(amount),
                }
            ],
            "parcelas": [
                {
                    "numero": 1,
                    "descricao": f"Duplicata {document_number}",
                    "data_vencimento": (issue_date + timedelta(days=30)).isoformat(),
                    "valor": float(amount),
                }
            ],
            "valor_total": float(amount),
            "valor_produtos": float(amount),
            "valor_frete": 0.0,
            "valor_desconto": 0.0,
            "classificacoes_despesa": [
                {
                    "categoria": classification_name,
                    "justificativa": "Classificacao demonstrativa gerada para massa de testes.",
                }
            ],
        }
