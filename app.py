"""baixa-video: app local para baixar vídeos do YouTube, Instagram e TikTok.

Uso: python app.py [--port N] [--no-browser]

Só usa a biblioteca padrão (http.server) + yt-dlp como biblioteca.
"""

import argparse
import json
import mimetypes
import os
import re
import shutil
import sys
import threading
import unicodedata
import uuid
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

import yt_dlp

BASE_DIR = Path(__file__).resolve().parent
ALLOWED_DOMAINS = ("youtube.com", "youtu.be", "instagram.com", "tiktok.com")
FORMATS = ("mp4", "mp3")
MAX_BODY = 4096
MAX_URL_LEN = 2048
MAX_NAME_BYTES = 150
_RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {
    f"LPT{i}" for i in range(1, 10)
}
_PARTIAL_SUFFIXES = (".part", ".ytdl", ".temp", ".tmp")

JOBS: dict[str, dict] = {}
_LOCK = threading.Lock()


class InvalidURL(ValueError):
    """Link rejeitado; a mensagem já é legível para o usuário (pt-BR)."""


# --------------------------------------------------------------------------- config


def download_dir() -> Path:
    path = Path(os.environ.get("BAIXA_DIR") or BASE_DIR / "downloads").expanduser()
    path.mkdir(parents=True, exist_ok=True)
    return path.resolve()


def ffmpeg_location() -> str | None:
    """Caminho do ffmpeg embutido (imageio-ffmpeg) se não houver um no PATH; senão None."""
    if shutil.which("ffmpeg"):
        return None
    try:
        import imageio_ffmpeg

        exe = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001 - pacote ausente ou binário indisponível: sem ffmpeg
        return None
    return exe if exe and Path(exe).is_file() else None


def has_ffmpeg() -> bool:
    return shutil.which("ffmpeg") is not None or ffmpeg_location() is not None


# --------------------------------------------------------------------------- validação


def validate_url(raw: object) -> str:
    """Devolve a URL limpa ou levanta InvalidURL."""
    if not isinstance(raw, str) or not raw.strip():
        raise InvalidURL("Cole o link do vídeo.")
    url = raw.strip()
    if len(url) > MAX_URL_LEN or any(c.isspace() or ord(c) < 32 or c == "\\" for c in url):
        raise InvalidURL("Link inválido.")
    try:
        parts = urlsplit(url)
        host = parts.hostname
        port = parts.port
    except ValueError:
        raise InvalidURL("Link inválido.") from None
    if parts.scheme not in ("http", "https") or not host:
        raise InvalidURL("O link deve começar com http:// ou https://.")
    if parts.username or parts.password or port not in (None, 80, 443):
        raise InvalidURL("Link inválido.")
    host = host.lower().rstrip(".")
    if not any(host == d or host.endswith("." + d) for d in ALLOWED_DOMAINS):
        raise InvalidURL("Site não suportado. Use links do YouTube, Instagram ou TikTok.")
    return url


def safe_filename(name: object, default: str = "video") -> str:
    """Nome de arquivo (sem extensão) seguro: sem separadores, controles ou reservados."""
    text = unicodedata.normalize("NFC", str(name or ""))
    text = "".join(c for c in text if unicodedata.category(c)[0] != "C")
    text = re.sub(r'[<>:"/\\|?*]', " ", text)
    text = re.sub(r"\s+", " ", text).strip(" .")
    while len(text.encode("utf-8")) > MAX_NAME_BYTES:
        text = text[:-1]
    text = text.strip(" .")
    if not text:
        return default
    if text.split(".")[0].upper() in _RESERVED_NAMES:
        text = "_" + text
    return text


def resolve_download(name: str) -> Path | None:
    """Caminho de um arquivo dentro da pasta de downloads, ou None se for inválido."""
    if not name or name.startswith(".") or any(c in name for c in "/\\\0"):
        return None
    root = download_dir()
    path = (root / name).resolve()
    if path.parent != root or not path.is_file():
        return None
    return path


# --------------------------------------------------------------------------- jobs


def _update(job_id: str, **fields) -> None:
    with _LOCK:
        job = JOBS[job_id]
        if "progress" in fields:  # só avança
            fields["progress"] = max(job["progress"], fields["progress"])
        job.update(fields)


def friendly_error(exc: Exception, url: str) -> str:
    msg = re.sub(r"\x1b\[[0-9;]*m", "", str(exc))
    msg = re.sub(r"^(ERROR:\s*)+", "", msg.strip())
    low = msg.lower()
    if "unsupported url" in low:
        return "Link não suportado: não encontrei um vídeo nesse endereço."
    if any(k in low for k in ("login", "cookies", "sign in", "rate-limit", "empty media")):
        return (
            "A plataforma exigiu login ou limitou o acesso. Configure a variável "
            "BAIXA_COOKIES com um cookies.txt (veja o README)."
        )
    if "private" in low:
        return "Este vídeo é privado."
    if "unavailable" in low or "not available" in low or "does not exist" in low:
        return "Vídeo indisponível (removido, privado ou bloqueado na sua região)."
    if "ffmpeg" in low:
        return "ffmpeg não encontrado. Instale o ffmpeg para esta opção."
    return "Não foi possível baixar: " + (msg[:200] or "erro desconhecido")


def build_ydl_opts(fmt: str, outtmpl: str, hook) -> dict:
    opts: dict = {
        "outtmpl": outtmpl,
        "noplaylist": True,
        "playlist_items": "1",
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "progress_hooks": [hook],
        "restrictfilenames": False,
    }
    ffmpeg = ffmpeg_location()
    if ffmpeg:
        opts["ffmpeg_location"] = ffmpeg
    if fmt == "mp3":
        opts["format"] = "bestaudio/best"
        opts["postprocessors"] = [
            {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}
        ]
    elif has_ffmpeg():
        opts["format"] = "bv*+ba/b"
        opts["format_sort"] = ["res", "ext:mp4:m4a"]
        opts["merge_output_format"] = "mp4"
    else:  # sem ffmpeg não dá para juntar vídeo+áudio: usa um formato único
        opts["format"] = "b[ext=mp4]/b"
    cookies = os.environ.get("BAIXA_COOKIES")
    if cookies:
        if not Path(cookies).expanduser().is_file():
            raise FileNotFoundError("BAIXA_COOKIES aponta para um arquivo que não existe.")
        opts["cookiefile"] = str(Path(cookies).expanduser())
    return opts


def _find_output(out_dir: Path, job_id: str, fmt: str) -> Path | None:
    files = [
        p for p in out_dir.glob(f"{job_id}.*")
        if p.is_file() and not p.name.endswith(_PARTIAL_SUFFIXES)
    ]
    preferred = [p for p in files if p.suffix == "." + fmt]
    pool = preferred or files
    return max(pool, key=lambda p: p.stat().st_size) if pool else None


def _unique_target(out_dir: Path, stem: str, suffix: str) -> Path:
    target = out_dir / f"{stem}{suffix}"
    n = 2
    while target.exists():
        target = out_dir / f"{stem} ({n}){suffix}"
        n += 1
    return target


def run_job(job_id: str, url: str, fmt: str) -> None:
    out_dir = download_dir()

    def hook(d: dict) -> None:
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            if total:
                pct = int(d.get("downloaded_bytes", 0) * 100 / total)
                _update(job_id, status="downloading", progress=min(pct, 99))
        elif d.get("status") == "finished":
            _update(job_id, status="processing", message="Processando…")

    try:
        _update(job_id, status="downloading", message="Baixando…")
        opts = build_ydl_opts(fmt, str(out_dir / f"{job_id}.%(ext)s"), hook)
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True) or {}
        if info.get("entries"):
            info = next(iter(info["entries"]), None) or {}
        produced = _find_output(out_dir, job_id, fmt)
        if produced is None:
            raise RuntimeError("Nenhum arquivo foi gerado.")
        with _LOCK:
            target = _unique_target(out_dir, safe_filename(info.get("title")), produced.suffix)
            produced.replace(target)
        _update(job_id, status="done", progress=100, message="Pronto!", filename=target.name)
    except Exception as exc:  # noqa: BLE001 - qualquer falha vira mensagem para o usuário
        for leftover in out_dir.glob(f"{job_id}.*"):
            leftover.unlink(missing_ok=True)
        _update(job_id, status="error", message=friendly_error(exc, url))


def start_job(url: str, fmt: str) -> str:
    job_id = uuid.uuid4().hex
    with _LOCK:
        JOBS[job_id] = {
            "id": job_id,
            "status": "queued",
            "progress": 0,
            "message": "Na fila…",
            "filename": None,
        }
    threading.Thread(target=run_job, args=(job_id, url, fmt), daemon=True).start()
    return job_id


def job_view(job_id: str) -> dict | None:
    with _LOCK:
        job = JOBS.get(job_id)
        if job is None:
            return None
        view = dict(job)
    view["url"] = "/files/" + quote(view["filename"]) if view["filename"] else None
    return view


# --------------------------------------------------------------------------- HTTP


class Handler(BaseHTTPRequestHandler):
    server_version = "BaixaVideo/1.0"

    def log_message(self, format, *args):  # noqa: A002 - assinatura da stdlib
        if "/api/status/" not in self.path:
            super().log_message(format, *args)

    # -- helpers
    def _json(self, data: dict, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _host_ok(self) -> bool:
        # Bloqueia DNS rebinding: só aceita acesso via localhost.
        host = self.headers.get("Host", "")
        host = host.split("]")[0] + "]" if host.startswith("[") else host.split(":")[0]
        return host.lower() in ("127.0.0.1", "localhost", "[::1]")

    def _guard(self) -> bool:
        if self._host_ok():
            return True
        self._json({"error": "Host não permitido."}, HTTPStatus.FORBIDDEN)
        return False

    # -- rotas
    def do_GET(self):  # noqa: N802
        if not self._guard():
            return
        path = urlsplit(self.path).path
        if path in ("/", "/index.html"):
            self._serve_index()
        elif path == "/api/config":
            self._json({"ffmpeg": has_ffmpeg()})
        elif path.startswith("/api/status/"):
            view = job_view(path[len("/api/status/"):])
            if view is None:
                self._json({"error": "Tarefa não encontrada."}, HTTPStatus.NOT_FOUND)
            else:
                self._json(view)
        elif path.startswith("/files/"):
            self._serve_file(unquote(path[len("/files/"):]))
        else:
            self._json({"error": "Não encontrado."}, HTTPStatus.NOT_FOUND)

    def do_POST(self):  # noqa: N802
        if not self._guard():
            return
        if urlsplit(self.path).path != "/api/download":
            self._json({"error": "Não encontrado."}, HTTPStatus.NOT_FOUND)
            return
        # Exigir JSON impede que outros sites disparem downloads via <form>.
        if not self.headers.get("Content-Type", "").lower().startswith("application/json"):
            self._json({"error": "Content-Type deve ser application/json."}, 415)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        if not 0 < length <= MAX_BODY:
            self._json({"error": "Corpo da requisição inválido."}, HTTPStatus.BAD_REQUEST)
            return
        try:
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError
        except ValueError:
            self._json({"error": "JSON inválido."}, HTTPStatus.BAD_REQUEST)
            return
        fmt = data.get("format", "mp4")
        if fmt not in FORMATS:
            self._json({"error": "Formato inválido."}, HTTPStatus.BAD_REQUEST)
            return
        try:
            url = validate_url(data.get("url"))
        except InvalidURL as exc:
            self._json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return
        if fmt == "mp3" and not has_ffmpeg():
            self._json(
                {"error": "Para baixar só o áudio (MP3) é preciso instalar o ffmpeg."},
                HTTPStatus.BAD_REQUEST,
            )
            return
        self._json({"id": start_job(url, fmt)}, HTTPStatus.ACCEPTED)

    def _serve_index(self) -> None:
        body = (BASE_DIR / "index.html").read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _serve_file(self, name: str) -> None:
        path = resolve_download(name)
        if path is None:
            self._json({"error": "Arquivo não encontrado."}, HTTPStatus.NOT_FOUND)
            return
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        ascii_name = path.name.encode("ascii", "ignore").decode().replace('"', "") or "video"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(path.stat().st_size))
        self.send_header(
            "Content-Disposition",
            f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(path.name)}",
        )
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        with path.open("rb") as fh:
            shutil.copyfileobj(fh, self.wfile)


def make_server(port: int = 8000) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    return server


PORT_DEFAULT = 8000
PORT_TRIES = 11  # 8000..8010


def bind_server(port: int | None) -> ThreadingHTTPServer:
    """Com porta explícita, usa só ela; sem porta, tenta 8000..8010 até achar uma livre."""
    if port is not None:
        return make_server(port)
    for candidate in range(PORT_DEFAULT, PORT_DEFAULT + PORT_TRIES):
        try:
            return make_server(candidate)
        except OSError:
            continue
    raise OSError("nenhuma porta livre entre 8000 e 8010")


def main() -> None:
    parser = argparse.ArgumentParser(description="Baixa vídeos do YouTube, Instagram e TikTok.")
    parser.add_argument(
        "--port", type=int, default=None, help="porta (padrão: 8000, ou a próxima livre até 8010)"
    )
    parser.add_argument("--no-browser", action="store_true", help="não abre o navegador")
    args = parser.parse_args()
    sys.stdout.reconfigure(line_buffering=True)  # mensagens na hora

    try:
        server = bind_server(args.port)
    except OSError:
        motivo = (
            f"a porta {args.port} está ocupada ou indisponível; tente outra com --port"
            if args.port is not None
            else f"as portas {PORT_DEFAULT} a {PORT_DEFAULT + PORT_TRIES - 1} estão ocupadas"
        )
        raise SystemExit(f"Não foi possível iniciar o servidor: {motivo}.") from None
    url = f"http://127.0.0.1:{server.server_address[1]}"
    print()
    print("  baixa-video está rodando!")
    print(f"  Abra no navegador: {url}")
    print(f"  Arquivos salvos em: {download_dir()}")
    print("  Para parar: feche esta janela (ou Ctrl+C).")
    print()
    if not has_ffmpeg():
        print("Aviso: ffmpeg não encontrado — MP3 indisponível e MP4 em qualidade reduzida.")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nAté logo!")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
