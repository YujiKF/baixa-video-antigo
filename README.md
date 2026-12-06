# baixa-video

App local para baixar vídeos do **YouTube**, **Instagram** e **TikTok**: abra, cole o link e
baixe o arquivo. Tudo roda na sua máquina (o servidor escuta só em `127.0.0.1`). Usa o
[yt-dlp](https://github.com/yt-dlp/yt-dlp) como biblioteca.

## Como usar

1. **Baixe o projeto**: no GitHub, botão **Code > Download ZIP** (e extraia a pasta), ou
   `git clone` do repositório.
2. **Tenha o Python 3.10 ou mais novo** ([python.org/downloads](https://www.python.org/downloads/);
   no Windows, marque "Add python.exe to PATH" ao instalar). Nada mais para instalar:
   o ffmpeg já vem embutido.
3. **Dê duplo clique** em `iniciar.bat` (Windows) ou `iniciar.command` (macOS), ou rode
   `./iniciar.sh` (Linux/macOS).

Na primeira vez ele prepara tudo sozinho (cria a pasta `.venv` e instala as dependências;
precisa de internet). Nas próximas só abre. O navegador abre em <http://127.0.0.1:8000>
(ou na próxima porta livre até 8010) e a janela mostra o endereço e a pasta onde os arquivos
são salvos. **Feche a janela para parar.**

> macOS: se o duplo clique no `.command` for bloqueado, clique com o botão direito > Abrir.
> Linux: se `python3 -m venv` falhar, instale `python3-venv` (`sudo apt install python3-venv`).

## Recursos

- **Vídeo (MP4)** na melhor qualidade disponível, ou **só áudio (MP3)**.
- Mostra o progresso e, no final, um link para salvar o arquivo.
- Aceita apenas links `http(s)` de `youtube.com`, `youtu.be`, `instagram.com` e `tiktok.com`
  (incluindo `m.`, `www.`, `vm.tiktok.com` etc.).

## Opções

Os lançadores repassam argumentos ao `app.py`, por exemplo `./iniciar.sh --no-browser --port 9000`.

| Opção          | Efeito                                                          |
| -------------- | --------------------------------------------------------------- |
| `--no-browser` | não abre o navegador                                            |
| `--port 9000`  | usa só essa porta (padrão: `8000`, ou a próxima livre até `8010`) |

Variáveis de ambiente:

| Variável         | Padrão        | Descrição                                          |
| ---------------- | ------------- | -------------------------------------------------- |
| `BAIXA_DIR`      | `./downloads` | pasta onde os arquivos são salvos                  |
| `BAIXA_COOKIES`  | _(vazio)_     | caminho de um `cookies.txt` (veja abaixo)          |

Exemplo: `BAIXA_DIR=~/Videos BAIXA_COOKIES=~/cookies.txt ./iniciar.sh`

## ffmpeg

Opcional: o pacote `imageio-ffmpeg` (instalado pelos lançadores) traz um ffmpeg embutido, usado
quando não há `ffmpeg` no PATH. Se houver um instalado no sistema, ele tem prioridade. Se
nenhum dos dois funcionar (plataforma sem binário), o MP3 fica indisponível e o MP4 usa o
melhor formato único já em MP4, de qualidade menor no YouTube.

## Instalação manual

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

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
  `pip install -U yt-dlp` (com o `.venv` ativo).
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
