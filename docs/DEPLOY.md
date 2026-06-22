# Deploy

## Estrutura atual

- Aplicacao principal: Django.
- Banco: PostgreSQL via Docker.
- Frontend: templates Django + JS local.

## Deploy em Docker

O projeto sobe com:

```powershell
docker compose up --build
```

Portas usadas:

- app: `8001`
- banco: `5437`

## Variaveis de ambiente

Configure no ambiente, nao no Git:

- `DJANGO_SECRET_KEY`
- `DATABASE_URL`
- `GEMINI_API_KEY`
- `GEMINI_EXTRACTION_MODEL`
- `GEMINI_RAG_MODEL`
- `PORTAL_LOGIN_USERNAME`
- `PORTAL_LOGIN_PASSWORD`

## Fluxo de acesso

- A raiz do sistema (`/`) abre a tela de login do portal.
- O acesso usa `admin` / `admin` por padrao, junto com a chave do Gemini.
- A chave fica armazenada apenas na sessao do usuario.
- Se a autenticacao do Gemini falhar, o sistema limpa a sessao e volta para a mesma tela com aviso.
- O painel principal fica em `/app/`.

## Contrato da API

O backend expõe uma API JSON em `/api/v1/` para consumo interno e integracoes:

- `POST /api/v1/gemini/validate/`
- `GET/POST /api/v1/pessoas/`
- `GET/PATCH/DELETE /api/v1/pessoas/<id>/`
- `GET/POST /api/v1/classificacoes/`
- `GET/PATCH/DELETE /api/v1/classificacoes/<id>/`
- `GET/POST /api/v1/contas/`
- `GET/PATCH/DELETE /api/v1/contas/<id>/`

Para integracoes externas:

- configure `FRONTEND_ORIGIN` no backend quando houver outro host acessando a API;
- envie a chave do Gemini no header `X-Gemini-Api-Key` ou valide no endpoint dedicado;
- mantenha `GEMINI_API_KEY` fora do Git.

## Publicacao

Para entrega academica, o repositório já contém:

- `Dockerfile`
- `docker-compose.yml`
- seed de massa:
  - `python manage.py seed_demo_invoices --count 200`

## Checklist rapido

1. Subir o banco.
2. Rodar migrate.
3. Rodar seed de 200 registros.
4. Validar upload, RAG e listagens.
