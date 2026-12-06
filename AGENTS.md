# AGENTS.md

App local (stdlib `http.server` + yt-dlp como biblioteca). Arquivos: `app.py` (backend),
`index.html` (frontend único, sem build), `tests/test_app.py`, lançadores `iniciar.bat` /
`iniciar.sh` / `iniciar.command` (criam `.venv`, instalam `requirements.txt` e rodam o app).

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

- Python 3.10+; só stdlib além de yt-dlp e imageio-ffmpeg (ffmpeg embutido: `ffmpeg_location()`;
  ffmpeg do PATH tem prioridade). Não reimplementar extratores.
- Lançadores: `.bat` em CRLF, `.sh`/`.command` em LF e executáveis (ver `.gitattributes`);
  reinstalam dependências só quando `requirements.txt` muda (cópia em `.venv/`).
- Sem `--port`, o app tenta as portas 8000..8010.
- Mensagens ao usuário em pt-BR.
- Qualquer arquivo servido deve passar por `resolve_download` (sem path traversal).
- Novos domínios aceitos: `ALLOWED_DOMAINS` em `app.py` (+ teste em `validate_url`).
