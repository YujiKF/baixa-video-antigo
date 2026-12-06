# AGENTS.md

App local (stdlib `http.server` + yt-dlp como biblioteca). Arquivos: `app.py` (backend),
`index.html` (frontend único, sem build), `tests/test_app.py`.

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
```

## Testes e lint

```bash
pytest -q        # sem rede: yt-dlp é mockado
ruff check .
```

Ambos devem passar antes de qualquer commit. Rodar o app: `python app.py --no-browser`.

## Convenções

- Python 3.10+; só stdlib além do yt-dlp. Não reimplementar extratores.
- Mensagens ao usuário em pt-BR.
- Qualquer arquivo servido deve passar por `resolve_download` (sem path traversal).
- Novos domínios aceitos: `ALLOWED_DOMAINS` em `app.py` (+ teste em `validate_url`).
