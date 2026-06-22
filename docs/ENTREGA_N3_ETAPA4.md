# Entrega N3 - Etapa 4

## Escopo implementado

- Interface grafica para manutencao de contas.
- Interface grafica para manutencao de pessoas:
  - fornecedor;
  - cliente;
  - faturado.
- Interface grafica para manutencao de classificacoes:
  - receita;
  - despesa.
- Listagens iniciam vazias e carregam dados apenas por busca ou pelo botao "Todos ativos".
- Busca por multiplos termos.
- Ordenacao por coluna nas tabelas.
- Indicadores visuais para status, tipo de conta, papel da pessoa e classificacoes.
- Acoes por linha:
  - Editar;
  - Excluir logicamente.
- Create sempre grava `ativo=True`.
- Update preserva o status atual.
- Delete altera `ativo=False`.
- CPF/CNPJ sao normalizados para somente digitos no cadastro.
- A listagem de contas exibe classificacoes vinculadas ao movimento.
- Script de massa para navegabilidade e RAG:
  - `python manage.py seed_demo_invoices --count 200`

## Rotas principais

- Upload e extracao: `/`
- Consulta RAG: `/rag/`
- Manter contas: `/contas/`
- Manter pessoas: `/pessoas/`
- Manter classificacoes: `/classificacoes/`

## Docker

Subir o projeto:

```powershell
docker compose up --build
```

Aplicacao:

```text
http://localhost:8001
```

PostgreSQL:

```text
localhost:5437
```

Gerar 200 registros demonstrativos:

```powershell
docker compose exec web python manage.py seed_demo_invoices --count 200
```

Rodar testes principais:

```powershell
docker compose exec web python manage.py test invoices.tests.MaintenanceViewsTests invoices.tests.RAGAgentTests
```

## Acesso inicial

As telas de manutencao do projeto nao exigem login nesta versao.

Para criar usuario administrativo do Django, se necessario:

```powershell
docker compose exec web python manage.py createsuperuser
```

## Chave LLM

Nao versionar `GEMINI_API_KEY`.

Para executar sem chave, deixe a variavel vazia. O projeto usa fallback local/mock para extracao e resposta local do RAG quando a chave nao esta configurada.

Para executar com chave em ambiente local ou servidor, configure somente no ambiente:

```text
GEMINI_API_KEY=<valor real fora do Git>
```

## Links de entrega

- GitHub: preencher com a URL do repositorio publicado.
- Servidor: preencher com a URL do deploy.
- Docker: usar `docker-compose.yml` deste projeto.
