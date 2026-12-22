"""La modalità browser (Linux): il server sa se la pagina è ancora lì e come chiudersi.

L'orologio è finto: il test fa avanzare il tempo a mano, nessuna attesa vera.
"""

from __future__ import annotations

from lettore.api.browser_session import HEARTBEAT_TIMEOUT_S, BrowserSession, watch


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def make_session(clock: FakeClock) -> BrowserSession:
    return BrowserSession(token="segreto", on_quit=lambda: None, clock=clock)


def test_session_never_expires_before_the_first_page_connects() -> None:
    clock = FakeClock()
    session = make_session(clock)

    clock.advance(HEARTBEAT_TIMEOUT_S * 10)  # il browser può metterci quanto vuole

    assert not session.expired()


def test_session_expires_when_the_beat_stops_for_longer_than_the_timeout() -> None:
    clock = FakeClock()
    session = make_session(clock)
    session.beat()

    clock.advance(HEARTBEAT_TIMEOUT_S - 1)
    assert not session.expired()
    clock.advance(2)
    assert session.expired()


def test_a_new_beat_resets_the_countdown() -> None:
    clock = FakeClock()
    session = make_session(clock)
    session.beat()
    clock.advance(HEARTBEAT_TIMEOUT_S - 1)

    session.beat()
    clock.advance(HEARTBEAT_TIMEOUT_S - 1)

    assert not session.expired()


def test_an_open_websocket_keeps_the_session_alive_even_without_beats() -> None:
    """Una scheda in secondo piano rallenta i timer, ma il WebSocket resta aperto."""
    clock = FakeClock()
    session = make_session(clock)
    session.websocket_opened()

    clock.advance(HEARTBEAT_TIMEOUT_S * 10)

    assert not session.expired()


def test_closing_the_last_websocket_starts_the_countdown() -> None:
    clock = FakeClock()
    session = make_session(clock)
    session.websocket_opened()
    session.websocket_opened()  # due schede
    clock.advance(HEARTBEAT_TIMEOUT_S * 10)

    session.websocket_closed()
    clock.advance(HEARTBEAT_TIMEOUT_S * 10)
    assert not session.expired()  # ne resta una

    session.websocket_closed()
    clock.advance(HEARTBEAT_TIMEOUT_S - 1)
    assert not session.expired()
    clock.advance(2)
    assert session.expired()


class Playing:
    """Il motore: suona o no, lo decide il test."""

    def __init__(self) -> None:
        self.on = False

    def __call__(self) -> bool:
        return self.on


def test_session_does_not_expire_while_the_engine_is_playing() -> None:
    """Una scheda scartata dal browser in background non chiude l'app a metà partita."""
    clock = FakeClock()
    playing = Playing()
    session = BrowserSession("segreto", lambda: None, clock=clock, is_playing=playing)
    session.beat()
    playing.on = True

    for _ in range(10):  # molte ore di musica, senza un battito
        clock.advance(HEARTBEAT_TIMEOUT_S * 10)
        assert not session.expired()


def test_countdown_restarts_when_the_music_stops() -> None:
    clock = FakeClock()
    playing = Playing()
    session = BrowserSession("segreto", lambda: None, clock=clock, is_playing=playing)
    session.beat()
    playing.on = True
    clock.advance(HEARTBEAT_TIMEOUT_S * 10)
    assert not session.expired()

    playing.on = False
    clock.advance(HEARTBEAT_TIMEOUT_S - 1)
    assert not session.expired()  # il conto riparte da quando ha smesso, non da prima
    clock.advance(2)
    assert session.expired()


def test_music_without_any_page_ever_connected_still_never_expires() -> None:
    clock = FakeClock()
    playing = Playing()
    playing.on = True
    session = BrowserSession("segreto", lambda: None, clock=clock, is_playing=playing)

    clock.advance(HEARTBEAT_TIMEOUT_S * 10)

    assert not session.expired()


def test_a_failing_playing_check_does_not_keep_the_app_open_forever() -> None:
    clock = FakeClock()

    def broken() -> bool:
        raise RuntimeError("stato illeggibile")

    session = BrowserSession("segreto", lambda: None, clock=clock, is_playing=broken)
    session.beat()
    clock.advance(HEARTBEAT_TIMEOUT_S + 1)

    assert session.expired()


def test_token_check_accepts_only_the_exact_token() -> None:
    session = make_session(FakeClock())

    assert session.accepts("segreto")
    assert not session.accepts("altro")
    assert not session.accepts(None)
    assert not session.accepts("")


def test_token_check_refuses_a_non_ascii_header_instead_of_crashing() -> None:
    """`hmac.compare_digest` su str non ASCII solleva TypeError: sarebbe un errore 500."""
    session = make_session(FakeClock())

    assert not session.accepts("segrèto")
    assert not session.accepts("é")


class FakeDone:
    """Al posto di threading.Event: ogni attesa fa passare il tempo finto."""

    def __init__(self, clock: FakeClock) -> None:
        self.clock = clock
        self.flag = False
        self.waits = 0

    def wait(self, timeout: float) -> bool:
        self.waits += 1
        self.clock.advance(timeout)
        return self.flag

    def set(self) -> None:
        self.flag = True

    def is_set(self) -> bool:
        return self.flag


def test_watch_stops_the_app_after_the_beat_is_lost() -> None:
    clock = FakeClock()
    done = FakeDone(clock)
    session = make_session(clock)
    session.beat()

    watch(session, done, interval_s=5.0)

    assert done.is_set()
    # 60 s di silenzio con un controllo ogni 5 s: scade al tredicesimo, non prima
    assert done.waits == 13


def test_watch_ends_quietly_when_the_app_is_closed_by_someone_else() -> None:
    clock = FakeClock()
    done = FakeDone(clock)
    done.set()
    session = make_session(clock)
    session.beat()

    watch(session, done, interval_s=5.0)

    assert done.waits == 1
