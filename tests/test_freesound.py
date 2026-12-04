from __future__ import annotations

import base64
import hashlib
import io
import json
import stat
import sys
from collections.abc import Callable
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request

import pytest

from lettore.freesound import (
    CC0_FILTER,
    LOOP_TAGS,
    Filters,
    Freesound,
    FreesoundError,
    NotConfigured,
    NotLoggedIn,
    Progress,
    Response,
    SortOrder,
    read_in_chunks,
)

Handler = Callable[[Request], Response]
CHUNK = 4


class FakeFreesound:
    """Answers like the Freesound API and remembers every request."""

    def __init__(self) -> None:
        self.requests: list[Request] = []
        self.routes: dict[str, list[Response]] = {}

    def on(self, path: str, *answers: Response) -> None:
        self.routes[path] = list(answers)

    def __call__(self, request: Request, progress: Progress | None = None) -> Response:
        self.requests.append(request)
        path = urlsplit(request.full_url).path
        answers = self.routes.get(path)
        if not answers:
            return Response(404, b'{"detail": "Not found"}')
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        if progress:
            read_in_chunks(io.BytesIO(answer.body), answer.length, progress, size=CHUNK)
        return answer

    def last(self, path: str) -> Request:
        return [r for r in self.requests if urlsplit(r.full_url).path == path][-1]


def ok(body: object) -> Response:
    return Response(200, json.dumps(body).encode())


def form(request: Request) -> dict[str, str]:
    assert isinstance(request.data, bytes)
    return {k: v[0] for k, v in parse_qs(request.data.decode()).items()}


SOUND = {
    "id": 123,
    "name": "Rain on window.wav",
    "duration": 41.5,
    "username": "rainmaker",
    "license": "http://creativecommons.org/publicdomain/zero/1.0/",
    "url": "https://freesound.org/people/rainmaker/sounds/123/",
    "type": "wav",
    "tags": ["rain", "loop"],
    "previews": {
        "preview-hq-mp3": "https://cdn.freesound.org/previews/0/123-hq.mp3",
        "preview-lq-mp3": "https://cdn.freesound.org/previews/0/123-lq.mp3",
    },
}


@pytest.fixture
def server() -> FakeFreesound:
    return FakeFreesound()


@pytest.fixture
def clock() -> list[float]:
    return [1_000_000.0]


@pytest.fixture
def account(tmp_path: Path) -> Path:
    return tmp_path / "config" / "freesound.json"


@pytest.fixture
def fs(server: FakeFreesound, clock: list[float], account: Path) -> Freesound:
    client = Freesound(account, transport=server, now=lambda: clock[0])
    client.configure("client-1", "key-1")
    return client


def logged_in(fs: Freesound, server: FakeFreesound, expires_in: int = 86400) -> None:
    server.on(
        "/apiv2/oauth2/access_token/",
        ok({"access_token": "acc-1", "refresh_token": "ref-1", "expires_in": expires_in}),
    )
    fs.login_url()
    fs.finish_login("code-1")


def test_search_asks_only_cc0_sounds_with_the_api_key(fs: Freesound, server: FakeFreesound) -> None:
    server.on("/apiv2/search/", ok({"count": 1, "next": None, "results": [SOUND]}))

    page = fs.search("rain loop")

    query = parse_qs(urlsplit(server.last("/apiv2/search/").full_url).query)
    assert query["query"] == ["rain loop"]
    assert query["filter"] == [CC0_FILTER] == ['license:"Creative Commons 0"']
    assert server.last("/apiv2/search/").get_header("Authorization") == "Token key-1"
    assert page.total == 1 and not page.more
    result = page.results[0]
    assert (result.id, result.name, result.duration_s, result.author) == (
        123,
        "Rain on window.wav",
        41.5,
        "rainmaker",
    )
    assert result.preview == "https://cdn.freesound.org/previews/0/123-hq.mp3"
    assert result.page == "https://freesound.org/people/rainmaker/sounds/123/"


def search_query(server: FakeFreesound) -> dict[str, list[str]]:
    return parse_qs(urlsplit(server.last("/apiv2/search/").full_url).query)


@pytest.mark.parametrize(
    ("filters", "expected"),
    [
        (Filters(), CC0_FILTER),
        (Filters(kind="loop"), f"{CC0_FILTER} {LOOP_TAGS}"),
        (Filters(kind="colpo"), f"{CC0_FILTER} single_event:true"),
        (Filters(kind="sparso"), CC0_FILTER),
        (Filters(min_s=1, max_s=30), f"{CC0_FILTER} duration:[1 TO 30]"),
        (Filters(min_s=120), f"{CC0_FILTER} duration:[120 TO *]"),
        (Filters(max_s=2.5), f"{CC0_FILTER} duration:[* TO 2.5]"),
        (
            Filters(kind="loop", max_s=60),
            f"{CC0_FILTER} {LOOP_TAGS} duration:[* TO 60]",
        ),
    ],
)
def test_search_filters_by_kind_and_duration_and_stays_cc0(
    fs: Freesound, server: FakeFreesound, filters: Filters, expected: str
) -> None:
    server.on("/apiv2/search/", ok({"count": 0, "next": None, "results": []}))

    fs.search("rain", filters=filters)

    assert search_query(server)["filter"] == [expected]


@pytest.mark.parametrize("sort", ["score", "downloads_desc", "rating_desc", "duration_asc"])
def test_search_sorts_as_asked(fs: Freesound, server: FakeFreesound, sort: SortOrder) -> None:
    server.on("/apiv2/search/", ok({"count": 0, "next": None, "results": []}))

    fs.search("rain", filters=Filters(sort=sort))

    assert search_query(server)["sort"] == [sort]


def test_search_results_carry_the_waveform_image(fs: Freesound, server: FakeFreesound) -> None:
    waveform = "https://cdn.freesound.org/displays/0/123_wave_M.png"
    with_image = {**SOUND, "images": {"waveform_m": waveform, "spectral_m": "…"}}
    server.on("/apiv2/search/", ok({"count": 2, "next": None, "results": [with_image, SOUND]}))

    page = fs.search("rain")

    assert "images" in search_query(server)["fields"][0].split(",")
    assert [r.waveform for r in page.results] == [waveform, None]


def test_search_results_carry_the_file_size(fs: Freesound, server: FakeFreesound) -> None:
    sized = {**SOUND, "filesize": 11_534_336}
    server.on("/apiv2/search/", ok({"count": 2, "next": None, "results": [sized, SOUND]}))

    page = fs.search("rain")

    assert "filesize" in search_query(server)["fields"][0].split(",")
    assert [r.size_bytes for r in page.results] == [11_534_336, None]


def test_similar_keeps_only_cc0_sounds(fs: Freesound, server: FakeFreesound) -> None:
    by_nc = {**SOUND, "id": 124, "license": "http://creativecommons.org/licenses/by-nc/4.0/"}
    server.on(
        "/apiv2/sounds/123/similar/", ok({"count": 2, "next": "…", "results": [SOUND, by_nc]})
    )

    page = fs.similar(123, page=2)

    query = parse_qs(urlsplit(server.last("/apiv2/sounds/123/similar/").full_url).query)
    assert query["page"] == ["2"]
    assert "license" in query["fields"][0].split(",")
    assert [r.id for r in page.results] == [123]
    assert page.total == 1 and page.more


def test_similar_of_a_sound_without_analysis_says_so(fs: Freesound, server: FakeFreesound) -> None:
    with pytest.raises(FreesoundError, match="simili"):
        fs.similar(999)


def test_search_says_when_there_are_more_pages(fs: Freesound, server: FakeFreesound) -> None:
    server.on("/apiv2/search/", ok({"count": 40, "next": "https://…?page=2", "results": [SOUND]}))
    assert fs.search("rain", page=1).more


def test_search_without_credentials_is_not_configured(server: FakeFreesound, account: Path) -> None:
    with pytest.raises(NotConfigured):
        Freesound(account, transport=server).search("rain")


def test_wrong_api_key_says_so(fs: Freesound, server: FakeFreesound) -> None:
    server.on("/apiv2/search/", Response(401, b'{"detail": "Invalid token."}'))
    with pytest.raises(FreesoundError, match="chiave"):
        fs.search("rain")


def test_too_many_requests_says_to_wait(fs: Freesound, server: FakeFreesound) -> None:
    server.on("/apiv2/search/", Response(429, b"{}"))
    with pytest.raises(FreesoundError, match="riprova"):
        fs.search("rain")


def test_unreachable_freesound_is_an_error_not_a_crash(account: Path) -> None:
    def offline(request: Request) -> Response:
        raise OSError("no network")

    fs = Freesound(account, transport=offline)
    fs.configure("client-1", "key-1")
    with pytest.raises(FreesoundError, match="raggiungibile"):
        fs.search("rain")


def test_login_uses_pkce_and_saves_the_tokens(
    fs: Freesound, server: FakeFreesound, clock: list[float], account: Path
) -> None:
    url = urlsplit(fs.login_url())
    query = {k: v[0] for k, v in parse_qs(url.query).items()}
    assert url.netloc == "freesound.org" and url.path == "/apiv2/oauth2/authorize/"
    assert query["client_id"] == "client-1" and query["response_type"] == "code"
    assert query["code_challenge_method"] == "S256" and query["state"]
    # Freesound mostra il codice sulla sua pagina; senza redirect_uri: «Access has been denied»
    shown_code_page = "https://freesound.org/home/app_permissions/permission_granted/"
    assert query["redirect_uri"] == shown_code_page

    server.on(
        "/apiv2/oauth2/access_token/",
        ok({"access_token": "acc-1", "refresh_token": "ref-1", "expires_in": 86400}),
    )
    fs.finish_login("  code-1 \n")

    sent = form(server.last("/apiv2/oauth2/access_token/"))
    assert sent["grant_type"] == "authorization_code" and sent["code"] == "code-1"
    assert sent["redirect_uri"] == shown_code_page
    challenge = base64.urlsafe_b64encode(hashlib.sha256(sent["code_verifier"].encode()).digest())
    assert challenge.rstrip(b"=").decode() == query["code_challenge"]
    assert fs.status() == {"configurato": True, "collegato": True}
    saved = json.loads(account.read_text())
    assert saved["access_token"] == "acc-1" and saved["expires_at"] == clock[0] + 86400
    if sys.platform != "win32":  # Windows non ha i permessi POSIX: chmod 0o600 non fa niente
        assert stat.S_IMODE(account.stat().st_mode) == 0o600


def test_finish_login_without_starting_it_is_refused(fs: Freesound) -> None:
    with pytest.raises(FreesoundError, match="Accedi"):
        fs.finish_login("code-1")


def test_rejected_code_is_an_error(fs: Freesound, server: FakeFreesound) -> None:
    server.on("/apiv2/oauth2/access_token/", Response(400, b'{"error": "invalid_grant"}'))
    fs.login_url()
    with pytest.raises(FreesoundError, match="codice"):
        fs.finish_login("old-code")
    assert fs.status()["collegato"] is False


def test_configure_again_forgets_the_login(fs: Freesound, server: FakeFreesound) -> None:
    logged_in(fs, server)
    fs.configure("client-2", "key-2")
    assert fs.status() == {"configurato": True, "collegato": False}


def test_download_gets_the_original_with_the_access_token(
    fs: Freesound, server: FakeFreesound
) -> None:
    logged_in(fs, server)
    server.on("/apiv2/sounds/123/", ok(SOUND))
    server.on("/apiv2/sounds/123/download/", Response(200, b"RIFF-original"))

    sound = fs.download(123)

    assert server.last("/apiv2/sounds/123/download/").get_header("Authorization") == "Bearer acc-1"
    assert (sound.filename, sound.data, sound.preview) == (
        "Rain on window.wav",
        b"RIFF-original",
        False,
    )
    assert sound.author == "rainmaker" and sound.page == SOUND["url"]


def test_download_reports_progress_against_the_file_size(
    fs: Freesound, server: FakeFreesound
) -> None:
    logged_in(fs, server)
    server.on("/apiv2/sounds/123/", ok({**SOUND, "filesize": 13}))
    server.on("/apiv2/sounds/123/download/", Response(200, b"RIFF-original"))
    seen: list[tuple[int, int | None]] = []

    fs.download(123, progress=lambda done, total: seen.append((done, total)))

    # the fake server answers in pieces of CHUNK bytes and does not say the length
    assert seen == [(0, 13), (4, 13), (8, 13), (12, 13), (13, 13)]


def test_download_progress_trusts_the_length_the_server_sends(
    fs: Freesound, server: FakeFreesound
) -> None:
    logged_in(fs, server)
    server.on("/apiv2/sounds/123/", ok({**SOUND, "filesize": 999}))
    server.on("/apiv2/sounds/123/download/", Response(200, b"RIFF", length=4))
    seen: list[tuple[int, int | None]] = []

    fs.download(123, progress=lambda done, total: seen.append((done, total)))

    assert seen[-1] == (4, 4)


def test_read_in_chunks_reports_every_piece() -> None:
    seen: list[tuple[int, int | None]] = []

    data = read_in_chunks(io.BytesIO(b"x" * 10), 10, lambda d, t: seen.append((d, t)), size=4)

    assert data == b"x" * 10
    assert seen == [(0, 10), (4, 10), (8, 10), (10, 10)]


def test_download_of_a_format_the_engine_cannot_read_takes_the_hq_preview(
    fs: Freesound, server: FakeFreesound
) -> None:
    logged_in(fs, server)
    server.on("/apiv2/sounds/123/", ok({**SOUND, "name": "Rain", "type": "ogg"}))
    server.on("/previews/0/123-hq.mp3", Response(200, b"ID3-preview"))

    sound = fs.download(123)

    assert (sound.filename, sound.data, sound.preview) == ("Rain.mp3", b"ID3-preview", True)
    assert not [r for r in server.requests if r.full_url.endswith("/download/")]


@pytest.mark.parametrize(
    ("name", "kind", "expected"),
    [
        ("Rain on window.wav", "wav", "Rain on window.wav"),
        ("Rain on window", "flac", "Rain on window.flac"),
        ("../../.hidden/rain.WAV", "wav", "rain.wav"),
        ("", "wav", "Freesound 123.wav"),
        ("x" * 200, "aiff", "x" * 80 + ".aiff"),
        # names Windows cannot create: forbidden characters, devices, trailing space or dot
        ("CON?.wav", "wav", "CON_.wav"),
        ("nul.WAV", "wav", "nul_.wav"),
        ("com1", "wav", "com1_.wav"),
        ("LPT9.backup", "wav", "LPT9_.backup.wav"),
        ("Con .wav", "wav", "Con_.wav"),
        ("console", "wav", "console.wav"),
        ("a:b|c.wav", "wav", "a b c.wav"),
        ('say "hi" <now>*', "wav", "say  hi   now.wav"),
        ("nome. ", "wav", "nome.wav"),
        ("nome . . ", "flac", "nome.flac"),
        ("tab\there\x00\x1f", "wav", "tab here.wav"),
        ("?*|<>", "wav", "Freesound 123.wav"),
        ("\x01\x02", "wav", "Freesound 123.wav"),
        (". .", "wav", "Freesound 123.wav"),
    ],
)
def test_download_file_name_is_plain_and_safe(
    fs: Freesound, server: FakeFreesound, name: str, kind: str, expected: str
) -> None:
    logged_in(fs, server)
    server.on("/apiv2/sounds/123/", ok({**SOUND, "name": name, "type": kind}))
    server.on("/apiv2/sounds/123/download/", Response(200, b"data"))
    assert fs.download(123).filename == expected


def test_download_refreshes_an_expired_token_first(
    fs: Freesound, server: FakeFreesound, clock: list[float]
) -> None:
    logged_in(fs, server, expires_in=3600)
    clock[0] += 3600
    server.on(
        "/apiv2/oauth2/access_token/",
        ok({"access_token": "acc-2", "refresh_token": "ref-2", "expires_in": 86400}),
    )
    server.on("/apiv2/sounds/123/", ok(SOUND))
    server.on("/apiv2/sounds/123/download/", Response(200, b"data"))

    fs.download(123)

    sent = form(server.last("/apiv2/oauth2/access_token/"))
    assert sent["grant_type"] == "refresh_token" and sent["refresh_token"] == "ref-1"
    assert server.last("/apiv2/sounds/123/download/").get_header("Authorization") == "Bearer acc-2"


def test_download_refused_once_refreshes_and_retries(fs: Freesound, server: FakeFreesound) -> None:
    logged_in(fs, server)
    server.on(
        "/apiv2/oauth2/access_token/",
        ok({"access_token": "acc-2", "refresh_token": "ref-2", "expires_in": 86400}),
    )
    server.on("/apiv2/sounds/123/", ok(SOUND))
    server.on("/apiv2/sounds/123/download/", Response(401, b"{}"), Response(200, b"data"))

    assert fs.download(123).data == b"data"


def test_download_with_a_revoked_login_asks_to_log_in_again(
    fs: Freesound, server: FakeFreesound
) -> None:
    logged_in(fs, server)
    server.on("/apiv2/oauth2/access_token/", Response(400, b'{"error": "invalid_grant"}'))
    server.on("/apiv2/sounds/123/", ok(SOUND))
    server.on("/apiv2/sounds/123/download/", Response(401, b"{}"))

    with pytest.raises(NotLoggedIn):
        fs.download(123)
    assert fs.status()["collegato"] is False


def test_download_without_login_is_not_logged_in(fs: Freesound, server: FakeFreesound) -> None:
    server.on("/apiv2/sounds/123/", ok(SOUND))
    with pytest.raises(NotLoggedIn):
        fs.download(123)
