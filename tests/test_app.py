"""Testes sem rede: yt-dlp é substituído por um falso."""

import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest
import yt_dlp

import app

# --------------------------------------------------------------------------- validate_url


@pytest.mark.parametrize(
    "url",
    [
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "https://m.youtube.com/watch?v=abc",
        "http://youtube.com/shorts/abc",
        "https://youtu.be/abc",
        "https://www.instagram.com/reel/abc/",
        "https://www.tiktok.com/@user/video/123",
        "https://vm.tiktok.com/ZMabc/",
        "  https://youtu.be/abc  \n",
        "HTTPS://YouTube.com/watch?v=abc",
    ],
)
def test_validate_url_accepts(url):
    assert app.validate_url(url) == url.strip()


@pytest.mark.parametrize(
    "url",
    [
        "",
        "   ",
        None,
        123,
        "youtube.com/watch?v=abc",  # sem esquema
        "ftp://youtube.com/abc",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "https://example.com/video",
        "https://evil.com/youtube.com",
        "https://youtube.com.evil.com/watch",
        "https://notyoutube.com/watch",
        "https://evil.com\\@youtube.com/",
        "https://user:pass@youtube.com/watch",
        "https://youtube.com:8080/watch",
        "https://youtube.com/a b",
        "https://youtube.com/" + "a" * 3000,
    ],
)
def test_validate_url_rejects(url):
    with pytest.raises(app.InvalidURL):
        app.validate_url(url)


def test_validate_url_message_is_clear():
    with pytest.raises(app.InvalidURL, match="YouTube, Instagram ou TikTok"):
        app.validate_url("https://example.com/x")


# --------------------------------------------------------------------------- nomes / paths


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Meu vídeo legal", "Meu vídeo legal"),
        ("a/b\\c:d*e?f\"g<h>i|j", "a b c d e f g h i j"),
        ("../../etc/passwd", "etc passwd"),
        ("..", "video"),
        ("", "video"),
        (None, "video"),
        ("  .oculto.  ", "oculto"),
        ("bad\x00name\n\t", "badname"),
        ("CON", "_CON"),
        ("nome‮gpj", "nomegpj"),
    ],
)
def test_safe_filename(raw, expected):
    assert app.safe_filename(raw) == expected


def test_safe_filename_limits_bytes():
    name = app.safe_filename("ã" * 500)
    assert len(name.encode()) <= app.MAX_NAME_BYTES
    assert name


@pytest.fixture
def dl_dir(tmp_path, monkeypatch):
    d = tmp_path / "dl"
    monkeypatch.setenv("BAIXA_DIR", str(d))
    monkeypatch.delenv("BAIXA_COOKIES", raising=False)
    return app.download_dir()


def test_resolve_download_inside_dir(dl_dir):
    (dl_dir / "ok.mp4").write_bytes(b"x")
    assert app.resolve_download("ok.mp4") == dl_dir / "ok.mp4"
    assert app.resolve_download("nao-existe.mp4") is None


def test_resolve_download_blocks_traversal(dl_dir):
    secret = dl_dir.parent / "secret.txt"
    secret.write_text("segredo")
    (dl_dir / ".escondido").write_text("x")
    (dl_dir / "sub").mkdir()
    for name in ["../secret.txt", "..", "/etc/passwd", "sub/../../secret.txt",
                 "..\\secret.txt", "a\0b", "", ".escondido", "sub"]:
        assert app.resolve_download(name) is None, name


def test_resolve_download_blocks_symlink_escape(dl_dir):
    secret = dl_dir.parent / "secret.txt"
    secret.write_text("segredo")
    (dl_dir / "link.txt").symlink_to(secret)
    assert app.resolve_download("link.txt") is None


# --------------------------------------------------------------------------- servidor + fake yt-dlp


class FakeYDL:
    """Imita yt_dlp.YoutubeDL: escreve o arquivo no outtmpl e chama os hooks."""

    last_opts: dict = {}
    title = "Meu vídeo/../legal"
    error: Exception | None = None
    ext = "mp4"

    def __init__(self, opts):
        type(self).last_opts = opts
        self.opts = opts

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def extract_info(self, url, download=True):
        if type(self).error:
            raise type(self).error
        for hook in self.opts["progress_hooks"]:
            hook({"status": "downloading", "downloaded_bytes": 50, "total_bytes": 100})
        ext = "mp3" if self.opts.get("postprocessors") else type(self).ext
        out = Path(self.opts["outtmpl"].replace("%(ext)s", ext))
        out.write_bytes(b"conteudo")
        for hook in self.opts["progress_hooks"]:
            hook({"status": "finished"})
        return {"title": type(self).title}


@pytest.fixture
def fake_ydl(monkeypatch):
    FakeYDL.error = None
    FakeYDL.title = "Meu vídeo/../legal"
    FakeYDL.ext = "mp4"
    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    monkeypatch.setattr(app, "has_ffmpeg", lambda: True)
    return FakeYDL


@pytest.fixture
def base_url(dl_dir):
    server = app.make_server(0)
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    )
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def request(base, path, body=None, headers=None, method=None):
    data = json.dumps(body).encode() if body is not None else None
    hdrs = {"Content-Type": "application/json"} if data is not None else {}
    hdrs.update(headers or {})
    req = urllib.request.Request(base + path, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, resp.read(), resp.headers
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(), exc.headers


def post_download(base, url, fmt="mp4"):
    status, body, _ = request(base, "/api/download", {"url": url, "format": fmt})
    return status, json.loads(body)


def wait_job(base, job_id, timeout=5):
    end = time.time() + timeout
    while time.time() < end:
        _, body, _ = request(base, f"/api/status/{job_id}")
        job = json.loads(body)
        if job["status"] in ("done", "error"):
            return job
        time.sleep(0.02)
    raise AssertionError("job não terminou")


def test_index_served(base_url):
    status, body, headers = request(base_url, "/")
    assert status == 200
    assert "text/html" in headers["Content-Type"]
    assert b"baixa-video" in body


def test_download_mp4_full_flow(base_url, fake_ydl, dl_dir):
    status, data = post_download(base_url, "https://youtu.be/abc")
    assert status == 202
    job = wait_job(base_url, data["id"])
    assert job["status"] == "done"
    assert job["progress"] == 100
    assert job["filename"] == "Meu vídeo .. legal.mp4"
    assert (dl_dir / "Meu vídeo .. legal.mp4").exists()
    assert not list(dl_dir.glob(f"{data['id']}.*"))  # sem restos temporários
    # opções do yt-dlp: mp4 com merge e sem playlist
    assert fake_ydl.last_opts["merge_output_format"] == "mp4"
    assert fake_ydl.last_opts["noplaylist"] is True
    # link de download funciona e força "attachment"
    status, body, headers = request(base_url, job["url"])
    assert status == 200
    assert body == b"conteudo"
    assert headers["Content-Disposition"].startswith("attachment")
    assert "video/mp4" in headers["Content-Type"]


def test_download_mp3(base_url, fake_ydl, dl_dir):
    _, data = post_download(base_url, "https://youtu.be/abc", "mp3")
    job = wait_job(base_url, data["id"])
    assert job["status"] == "done"
    assert job["filename"].endswith(".mp3")
    pp = fake_ydl.last_opts["postprocessors"][0]
    assert pp["key"] == "FFmpegExtractAudio"
    assert pp["preferredcodec"] == "mp3"


def test_mp3_without_ffmpeg_is_rejected(base_url, fake_ydl, monkeypatch):
    monkeypatch.setattr(app, "has_ffmpeg", lambda: False)
    status, data = post_download(base_url, "https://youtu.be/abc", "mp3")
    assert status == 400
    assert "ffmpeg" in data["error"]


def test_mp4_without_ffmpeg_uses_single_format(base_url, fake_ydl, monkeypatch):
    monkeypatch.setattr(app, "has_ffmpeg", lambda: False)
    _, data = post_download(base_url, "https://youtu.be/abc")
    assert wait_job(base_url, data["id"])["status"] == "done"
    assert fake_ydl.last_opts["format"] == "b[ext=mp4]/b"
    assert "merge_output_format" not in fake_ydl.last_opts


def test_duplicate_titles_get_unique_names(base_url, fake_ydl, dl_dir):
    names = set()
    for _ in range(2):
        _, data = post_download(base_url, "https://youtu.be/abc")
        names.add(wait_job(base_url, data["id"])["filename"])
    assert names == {"Meu vídeo .. legal.mp4", "Meu vídeo .. legal (2).mp4"}


def test_invalid_url_returns_clear_error(base_url, fake_ydl):
    status, data = post_download(base_url, "https://example.com/video")
    assert status == 400
    assert "Site não suportado" in data["error"]
    status, data = post_download(base_url, "")
    assert status == 400


def test_invalid_format_and_body(base_url, fake_ydl):
    status, _ = post_download(base_url, "https://youtu.be/abc", "avi")
    assert status == 400
    status, _, _ = request(base_url, "/api/download", headers={"Content-Type": "application/json"},
                           method="POST")
    assert status == 400
    status, _, _ = request(base_url, "/api/download", body=[1, 2])
    assert status == 400


def test_post_requires_json_content_type(base_url, fake_ydl):
    status, _, _ = request(
        base_url, "/api/download", body={"url": "https://youtu.be/a"},
        headers={"Content-Type": "text/plain"},
    )
    assert status == 415


def test_ytdlp_error_becomes_readable_message(base_url, fake_ydl):
    fake_ydl.error = yt_dlp.utils.DownloadError("ERROR: Unsupported URL: https://youtube.com/x")
    _, data = post_download(base_url, "https://youtube.com/x")
    job = wait_job(base_url, data["id"])
    assert job["status"] == "error"
    assert "não suportado" in job["message"]
    assert "ERROR" not in job["message"]


def test_instagram_login_error_mentions_cookies(base_url, fake_ydl):
    fake_ydl.error = yt_dlp.utils.DownloadError(
        "ERROR: [Instagram] abc: Requested content is not available, rate-limit reached or "
        "login required. Use --cookies"
    )
    _, data = post_download(base_url, "https://www.instagram.com/reel/abc/")
    job = wait_job(base_url, data["id"])
    assert job["status"] == "error"
    assert "BAIXA_COOKIES" in job["message"]


def test_cookies_env_is_passed_to_ytdlp(base_url, fake_ydl, tmp_path, monkeypatch):
    cookies = tmp_path / "cookies.txt"
    cookies.write_text("# Netscape HTTP Cookie File\n")
    monkeypatch.setenv("BAIXA_COOKIES", str(cookies))
    _, data = post_download(base_url, "https://www.instagram.com/reel/abc/")
    assert wait_job(base_url, data["id"])["status"] == "done"
    assert fake_ydl.last_opts["cookiefile"] == str(cookies)


def test_missing_cookies_file_is_reported(base_url, fake_ydl, tmp_path, monkeypatch):
    monkeypatch.setenv("BAIXA_COOKIES", str(tmp_path / "nope.txt"))
    _, data = post_download(base_url, "https://www.instagram.com/reel/abc/")
    job = wait_job(base_url, data["id"])
    assert job["status"] == "error"
    assert "BAIXA_COOKIES" in job["message"]


def test_unknown_job_is_404(base_url):
    status, _, _ = request(base_url, "/api/status/naoexiste")
    assert status == 404


def test_files_endpoint_blocks_traversal(base_url, dl_dir):
    (dl_dir.parent / "secret.txt").write_text("segredo")
    (dl_dir / "ok.mp4").write_bytes(b"ok")
    assert request(base_url, "/files/ok.mp4")[0] == 200
    for path in ["/files/..%2Fsecret.txt", "/files/%2e%2e%2fsecret.txt", "/files/../secret.txt",
                 "/files/%2Fetc%2Fpasswd", "/files/..%5Csecret.txt", "/files/", "/files/nope"]:
        status, body, _ = request(base_url, path)
        assert status == 404, path
        assert b"segredo" not in body


def test_rejects_foreign_host_header(base_url):
    status, _, _ = request(base_url, "/api/config", headers={"Host": "evil.example.com"})
    assert status == 403
    assert request(base_url, "/api/config", headers={"Host": "localhost:8000"})[0] == 200


def test_config_reports_ffmpeg(base_url, monkeypatch):
    monkeypatch.setattr(app, "has_ffmpeg", lambda: False)
    _, body, _ = request(base_url, "/api/config")
    assert json.loads(body) == {"ffmpeg": False}


# --------------------------------------------------------------------------- ffmpeg embutido


def _fake_imageio(monkeypatch, exe):
    import sys
    import types

    mod = types.ModuleType("imageio_ffmpeg")
    mod.get_ffmpeg_exe = exe if callable(exe) else (lambda: exe)
    monkeypatch.setitem(sys.modules, "imageio_ffmpeg", mod)


def test_ffmpeg_in_path_takes_precedence(monkeypatch):
    monkeypatch.setattr(app.shutil, "which", lambda name: "/usr/bin/ffmpeg")
    _fake_imageio(monkeypatch, lambda: pytest.fail("não deveria consultar o imageio-ffmpeg"))
    assert app.ffmpeg_location() is None
    assert app.has_ffmpeg()


def test_ffmpeg_falls_back_to_imageio(monkeypatch, tmp_path):
    exe = tmp_path / "ffmpeg-embutido"
    exe.write_bytes(b"")
    monkeypatch.setattr(app.shutil, "which", lambda name: None)
    _fake_imageio(monkeypatch, str(exe))
    assert app.ffmpeg_location() == str(exe)
    assert app.has_ffmpeg()


@pytest.mark.parametrize("broken", ["missing_file", "raises", "not_installed"])
def test_ffmpeg_unavailable_keeps_fallback(monkeypatch, tmp_path, broken):
    import sys

    monkeypatch.setattr(app.shutil, "which", lambda name: None)
    if broken == "missing_file":
        _fake_imageio(monkeypatch, str(tmp_path / "nao-existe"))
    elif broken == "raises":

        def boom():
            raise RuntimeError("sem binário")

        _fake_imageio(monkeypatch, boom)
    else:
        monkeypatch.setitem(sys.modules, "imageio_ffmpeg", None)  # import falha
    assert app.ffmpeg_location() is None
    assert not app.has_ffmpeg()
    opts = app.build_ydl_opts("mp4", "x.%(ext)s", lambda d: None)
    assert opts["format"] == "b[ext=mp4]/b"
    assert "ffmpeg_location" not in opts


def test_embedded_ffmpeg_is_passed_to_ytdlp(monkeypatch):
    monkeypatch.setattr(app, "ffmpeg_location", lambda: "/x/ffmpeg-embutido")
    for fmt in ("mp4", "mp3"):
        opts = app.build_ydl_opts(fmt, "x.%(ext)s", lambda d: None)
        assert opts["ffmpeg_location"] == "/x/ffmpeg-embutido"
    assert app.build_ydl_opts("mp4", "x", lambda d: None)["merge_output_format"] == "mp4"


# --------------------------------------------------------------------------- porta


def test_bind_server_explicit_port_does_not_fall_back():
    first = app.make_server(0)
    try:
        busy = first.server_address[1]
        with pytest.raises(OSError):
            app.bind_server(busy)
    finally:
        first.server_close()


def test_bind_server_tries_next_ports(monkeypatch):
    tried = []

    def fake_make(port=8000):
        tried.append(port)
        if port < 8003:
            raise OSError("ocupada")
        return port

    monkeypatch.setattr(app, "make_server", fake_make)
    assert app.bind_server(None) == 8003
    assert tried == [8000, 8001, 8002, 8003]


def test_bind_server_gives_up_after_8010(monkeypatch):
    tried = []

    def fake_make(port=8000):
        tried.append(port)
        raise OSError("ocupada")

    monkeypatch.setattr(app, "make_server", fake_make)
    with pytest.raises(OSError):
        app.bind_server(None)
    assert tried == list(range(8000, 8011))
