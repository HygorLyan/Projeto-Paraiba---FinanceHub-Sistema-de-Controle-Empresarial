from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation

from django import forms
from django.db.models import Q

from .models import Classificacao, MovimentoContas, Pessoa


class PessoaForm(forms.ModelForm):
    class Meta:
        model = Pessoa
        fields = (
            "razao_social",
            "nome_fantasia",
            "cpf",
            "cnpj",
            "inscricao_estadual",
            "endereco",
            "numero",
            "bairro",
            "municipio",
            "uf",
            "cep",
            "telefone",
            "is_fornecedor",
            "is_cliente",
            "is_faturado",
        )
        widgets = {
            "razao_social": forms.TextInput(attrs={"placeholder": "Razao social ou nome completo"}),
            "nome_fantasia": forms.TextInput(attrs={"placeholder": "Nome fantasia"}),
            "cpf": forms.TextInput(attrs={"placeholder": "000.000.000-00", "data-mask": "cpf"}),
            "cnpj": forms.TextInput(attrs={"placeholder": "00.000.000/0000-00", "data-mask": "cnpj"}),
            "inscricao_estadual": forms.TextInput(attrs={"placeholder": "Inscricao estadual", "data-mask": "alnum"}),
            "endereco": forms.TextInput(attrs={"placeholder": "Endereco"}),
            "numero": forms.TextInput(attrs={"placeholder": "Numero", "data-mask": "alnum"}),
            "bairro": forms.TextInput(attrs={"placeholder": "Bairro"}),
            "municipio": forms.TextInput(attrs={"placeholder": "Municipio"}),
            "uf": forms.TextInput(attrs={"maxlength": 2, "placeholder": "UF"}),
            "cep": forms.TextInput(attrs={"placeholder": "00000-000", "data-mask": "cep"}),
            "telefone": forms.TextInput(attrs={"placeholder": "(00) 00000-0000", "data-mask": "phone"}),
        }

    def clean(self):
        cleaned = super().clean()
        if not any(cleaned.get(field) for field in ("is_fornecedor", "is_cliente", "is_faturado")):
            raise forms.ValidationError("Selecione ao menos um papel: fornecedor, cliente ou faturado.")
        return cleaned

    def clean_uf(self):
        return (self.cleaned_data.get("uf") or "").strip().upper()[:2]

    def clean_cpf(self):
        return self._document_digits(self.cleaned_data.get("cpf"))

    def clean_cnpj(self):
        return self._document_alnum(self.cleaned_data.get("cnpj"))

    def clean_cep(self):
        return self._document_digits(self.cleaned_data.get("cep"))

    def clean_telefone(self):
        return self._document_digits(self.cleaned_data.get("telefone"))

    def clean_inscricao_estadual(self):
        return self._document_alnum(self.cleaned_data.get("inscricao_estadual"))

    def clean_numero(self):
        return self._document_alnum(self.cleaned_data.get("numero"))

    def _document_digits(self, value: object) -> str:
        digits = re.sub(r"\D+", "", str(value or ""))
        return digits

    def _document_alnum(self, value: object) -> str:
        cleaned = re.sub(r"[^0-9A-Za-z]+", "", str(value or ""))
        return cleaned.upper()


class ClassificacaoForm(forms.ModelForm):
    class Meta:
        model = Classificacao
        fields = ("tipo", "descricao")
        widgets = {
            "descricao": forms.TextInput(attrs={"placeholder": "Descricao da classificacao"}),
        }


class MovimentoContasForm(forms.ModelForm):
    MIN_EMISSION_DATE = date(1910, 1, 1)
    MAX_TOTAL_VALUE = Decimal("999999999999.00")

    valor_total = forms.CharField(
        label="Valor total",
        widget=forms.TextInput(
            attrs={
                "inputmode": "decimal",
                "placeholder": "R$ 0,00",
                "data-money-input": "true",
                "autocomplete": "off",
            }
        ),
    )

    class Meta:
        model = MovimentoContas
        fields = (
            "tipo",
            "pessoa",
            "faturado",
            "numero_documento",
            "data_emissao",
            "valor_total",
            "classificacoes",
            "observacoes",
        )
        widgets = {
            "data_emissao": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date", "min": "1910-01-01"}),
            "observacoes": forms.Textarea(attrs={"rows": 4, "placeholder": "Observacoes do movimento"}),
            "classificacoes": forms.CheckboxSelectMultiple(attrs={"data-classification-group": "true"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["data_emissao"].widget.attrs["max"] = date.today().isoformat()
        pessoa_filter = Q(ativo=True)
        faturado_filter = Q(ativo=True)
        classification_filter = Q(ativo=True)
        if self.instance and self.instance.pk:
            pessoa_filter |= Q(pk=self.instance.pessoa_id)
            faturado_filter |= Q(pk=self.instance.faturado_id)
            classification_filter |= Q(pk__in=self.instance.classificacoes.values_list("pk", flat=True))
        self.fields["pessoa"].queryset = Pessoa.objects.filter(pessoa_filter).order_by("razao_social", "id")
        self.fields["faturado"].queryset = Pessoa.objects.filter(faturado_filter).order_by("razao_social", "id")
        self.fields["classificacoes"].queryset = Classificacao.objects.filter(classification_filter).order_by("tipo", "descricao", "id")
        self.fields["classificacoes"].required = True
        self.fields["classificacoes"].error_messages["required"] = "Selecione ao menos uma classificacao."

    def clean_data_emissao(self):
        value = self.cleaned_data["data_emissao"]
        if value < self.MIN_EMISSION_DATE:
            raise forms.ValidationError("Data de emissao nao pode ser anterior a 01/01/1910.")
        if value > date.today():
            raise forms.ValidationError("Data de emissao nao pode ser futura.")
        return value

    def clean_valor_total(self):
        raw_value = self.data.get(self.add_prefix("valor_total"), self.initial.get("valor_total", ""))
        normalized = self._normalize_money(raw_value)
        if normalized <= 0:
            raise forms.ValidationError("Valor total deve ser maior que zero.")
        if normalized > self.MAX_TOTAL_VALUE:
            raise forms.ValidationError("Valor total deve ser no maximo R$ 999.999.999.999,00.")
        return normalized

    def clean_classificacoes(self):
        values = self.cleaned_data["classificacoes"]
        if not values:
            raise forms.ValidationError("Selecione ao menos uma classificacao.")
        return values

    def _normalize_money(self, value: object) -> Decimal:
        text = str(value or "").strip()
        # Remove common currency characters and whitespace
        text = text.replace("R$", "").replace(" ", "").replace("(", "").replace(")", "")
        # If there's a single comma assume it's the decimal separator and remove thousands dots
        if "," in text and text.count(",") == 1:
            text = text.replace(".", "").replace(",", ".")
        else:
            # remove any comma used as thousand separator
            text = text.replace(",", "")
        # keep only digits and dot
        text = re.sub(r"[^0-9.]", "", text)
        try:
            if text in ("", "."):
                numeric = Decimal("0")
            else:
                numeric = Decimal(text)
            normalized = numeric.quantize(Decimal("0.01"))
        except (InvalidOperation, ValueError):
            raise forms.ValidationError("Informe um valor total válido.")
        return normalized
