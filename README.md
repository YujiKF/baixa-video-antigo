# baixa-video

App local para baixar vídeos do **YouTube**, **Instagram** e **TikTok**: você roda um comando,
abre uma página no navegador, cola o link e baixa o arquivo. Tudo roda na sua máquina
(o servidor escuta só em `127.0.0.1`). Usa o [yt-dlp](https://github.com/yt-dlp/yt-dlp) como
biblioteca.

- **Vídeo (MP4)** na melhor qualidade disponível, ou **só áudio (MP3)**.
- Mostra o progresso e, no final, um link para salvar o arquivo.
- Aceita apenas links `http(s)` de `youtube.com`, `youtu.be`, `instagram.com` e `tiktok.com`
  (incluindo `m.`, `www.`, `vm.tiktok.com` etc.).

## Requisitos

- Python 3.10 ou superior.
- **ffmpeg** (recomendado). Sem ele:
  - o MP3 fica indisponível (a página avisa);
  - o MP4 usa o melhor formato único já em MP4, que costuma ter qualidade menor no YouTube
    (vídeo e áudio de alta qualidade vêm separados e precisam ser juntados pelo ffmpeg).

  Instalação: `sudo apt install ffmpeg` (Debian/Ubuntu), `brew install ffmpeg` (macOS) ou
  `winget install ffmpeg` (Windows).

## Instalação

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Como rodar

```bash
python app.py
```

Abre <http://127.0.0.1:8000> no navegador automaticamente. Opções:

| Opção          | Efeito                              |
| -------------- | ----------------------------------- |
| `--no-browser` | não abre o navegador                |
| `--port 9000`  | usa outra porta (padrão: `8000`)    |

Variáveis de ambiente:

| Variável         | Padrão        | Descrição                                          |
| ---------------- | ------------- | -------------------------------------------------- |
| `BAIXA_DIR`      | `./downloads` | pasta onde os arquivos são salvos                  |
| `BAIXA_COOKIES`  | _(vazio)_     | caminho de um `cookies.txt` (veja abaixo)          |

Exemplo: `BAIXA_DIR=~/Videos BAIXA_COOKIES=~/cookies.txt python app.py`

Os arquivos ficam na pasta de downloads; o link da página também permite salvá-los pelo
navegador.

## Instagram e cookies

O Instagram frequentemente exige login (ou limita o acesso), e o YouTube pode pedir
confirmação "não sou um robô" em alguns IPs. Nesses casos o app mostra uma mensagem pedindo
cookies. Para usá-los:

1. Exporte os cookies do navegador (logado) em formato Netscape `cookies.txt`, por exemplo com
   uma extensão como "Get cookies.txt LOCALLY". Veja também o
   [guia do yt-dlp](https://github.com/yt-dlp/yt-dlp/wiki/FAQ#how-do-i-pass-cookies-to-yt-dlp).
2. Rode com a variável apontando para o arquivo:

   ```bash
   BAIXA_COOKIES=/caminho/para/cookies.txt python app.py
   ```

O arquivo de cookies contém sua sessão: **não o compartilhe nem o coloque no Git**.
Se a variável apontar para um arquivo inexistente, o download falha com uma mensagem clara.

## Dicas

- Sites mudam com frequência; se algo parar de funcionar, atualize o extrator:
  `pip install -U yt-dlp`.
- Só o primeiro vídeo é baixado se o link for de uma playlist.

## Desenvolvimento

```bash
pip install -r requirements-dev.txt
pytest -q
ruff check .
```

## Aviso legal

Use apenas para **uso pessoal** e com conteúdo que você tem direito de baixar. Respeite os
direitos autorais e os termos de uso do YouTube, Instagram e TikTok — baixar conteúdo pode
violar esses termos. A responsabilidade pelo uso é sua.
