# Manual de Acesso

## Ambiente local com Docker

1. Copie `.env.example` para `.env`.
2. Ajuste `PORTAL_LOGIN_USERNAME`, `PORTAL_LOGIN_PASSWORD` e `GEMINI_API_KEY` conforme o ambiente.
3. Suba os containers:

```powershell
docker compose up --build
```

4. Acesse:

```text
http://localhost:8001
```

## Fluxo inicial

- A tela principal exige login com usuario e senha antes de liberar o painel.
- A tela principal faz upload e extração de PDF.
- A consulta RAG fica em `/rag/`.
- O cadastro administrativo fica em:
  - `/contas/`
  - `/pessoas/`
  - `/classificacoes/`

## API para integracoes

Se precisar consumir a API fora do Django, use `/api/v1/` e envie a chave do Gemini em `X-Gemini-Api-Key`.

## Dados de teste

Para gerar massa demonstrativa:

```powershell
docker compose exec web python manage.py seed_demo_invoices --count 200
```

## Login

O acesso administrativo usa `admin` / `admin` por padrão na tela inicial.

Se precisar do admin do Django:

```powershell
docker compose exec web python manage.py createsuperuser
```

## Observações

- Não versionar `GEMINI_API_KEY`.
- Em ambiente sem chave, o sistema usa fallback local para extração e RAG.
