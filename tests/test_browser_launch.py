"""Aprire il browser dall'app impacchettata, e la pagina dei problemi servita via HTTP."""

from __future__ import annotations

import logging
import os
import subprocess
import urllib.request
from typing import Any

import pytest

from lettore.browser_launch import clean_env, open_in_browser, serve_page

APPDIR = "/tmp/.mount_BardlooXYZ"
URL = "http://127.0.0.1:5555/?t=abc"


# --- ambiente ripulito -----------------------------------------------------------------


def test_outside_a_bundle_the_environment_is_left_alone() -> None:
    env = {"PATH": "/usr/bin", "LD_LIBRARY_PATH": "/opt/mie/lib", "PYTHONPATH": "/mio/codice"}

    assert clean_env(env, frozen=False) == env


def test_clean_env_does_not_touch_the_original() -> None:
    env = {"APPDIR": APPDIR, "PYTHONHOME": f"{APPDIR}/usr"}

    clean_env(env, frozen=False)

    assert "PYTHONHOME" in env


def test_pyinstaller_library_path_is_restored_from_the_saved_original() -> None:
    env = {"LD_LIBRARY_PATH": "/bundle:/mie/lib", "LD_LIBRARY_PATH_ORIG": "/mie/lib"}

    assert clean_env(env, frozen=True)["LD_LIBRARY_PATH"] == "/mie/lib"


def test_pyinstaller_library_path_is_dropped_when_it_was_unset_originally() -> None:
    """Senza `LD_LIBRARY_PATH_ORIG` il valore l'ha messo il bootloader: nel figlio non c'è."""
    env = {"LD_LIBRARY_PATH": "/bundle", "PATH": "/usr/bin"}

    cleaned = clean_env(env, frozen=True, bundle_dirs=("/bundle",))

    assert "LD_LIBRARY_PATH" not in cleaned and cleaned["PATH"] == "/usr/bin"


def test_appimage_variables_are_removed() -> None:
    env = {
        "APPDIR": APPDIR,
        "APPIMAGE": "/home/u/.local/bin/Bardloop.AppImage",
        "ARGV0": "Bardloop.AppImage",
        "PYTHONHOME": f"{APPDIR}/usr",
        "PYTHONPATH": f"{APPDIR}/usr/lib/python3",
        "HOME": "/home/u",
    }

    assert clean_env(env, frozen=False) == {"HOME": "/home/u"}


def test_appimage_entries_are_taken_out_of_the_search_paths_but_the_rest_stays() -> None:
    sep = os.pathsep  # «:» su Linux e macOS, «;» su Windows
    env = {
        "APPDIR": APPDIR,
        "LD_LIBRARY_PATH": f"{APPDIR}/usr/lib{sep}/mie/lib",
        "PATH": f"{APPDIR}/usr/bin{sep}/usr/bin{sep}/bin",
        "XDG_DATA_DIRS": f"{APPDIR}/usr/share{sep}/usr/share",
    }

    cleaned = clean_env(env, frozen=False)

    assert cleaned == {
        "LD_LIBRARY_PATH": "/mie/lib",
        "PATH": f"/usr/bin{sep}/bin",
        "XDG_DATA_DIRS": "/usr/share",
    }


def test_a_path_variable_left_empty_is_removed() -> None:
    env = {"APPDIR": APPDIR, "LD_LIBRARY_PATH": f"{APPDIR}/usr/lib"}

    assert "LD_LIBRARY_PATH" not in clean_env(env, frozen=False)


# --- apertura ----------------------------------------------------------------------------


class FakeProcess:
    def __init__(self, code: int | None) -> None:
        self.code = code  # None: ancora in corso dopo l'attesa

    def wait(self, timeout: float) -> int:
        if self.code is None:
            raise subprocess.TimeoutExpired("xdg-open", timeout)
        return self.code


class Launcher:
    """Al posto di `subprocess.Popen` e di `webbrowser.open`: registrano cosa è stato lanciato."""

    def __init__(self, code: int | None = 0) -> None:
        self.code = code
        self.calls: list[tuple[list[str], dict[str, Any]]] = []
        self.fallback_urls: list[str] = []

    def popen(self, args: list[str], **kwargs: Any) -> FakeProcess:
        self.calls.append((args, kwargs))
        return FakeProcess(self.code)

    def fallback(self, url: str) -> bool:
        self.fallback_urls.append(url)
        return True


def xdg(name: str) -> str | None:
    return "/usr/bin/xdg-open" if name == "xdg-open" else None


def test_the_browser_is_opened_with_xdg_open_and_a_clean_environment() -> None:
    launcher = Launcher()
    env = {"APPDIR": APPDIR, "PYTHONHOME": f"{APPDIR}/usr", "PATH": "/usr/bin"}

    assert open_in_browser(
        URL, env=env, which=xdg, popen=launcher.popen, fallback=launcher.fallback
    )

    [(args, kwargs)] = launcher.calls
    assert args == ["/usr/bin/xdg-open", URL]
    assert kwargs["env"] == {"PATH": "/usr/bin"}
    assert kwargs["start_new_session"]  # il browser non muore con l'app
    assert launcher.fallback_urls == []


def test_xdg_open_still_running_after_the_wait_counts_as_opened() -> None:
    launcher = Launcher(code=None)

    assert open_in_browser(URL, env={}, which=xdg, popen=launcher.popen, fallback=launcher.fallback)

    assert launcher.fallback_urls == []


def test_a_failing_xdg_open_falls_back_to_the_python_browser() -> None:
    launcher = Launcher(code=3)

    assert open_in_browser(URL, env={}, which=xdg, popen=launcher.popen, fallback=launcher.fallback)

    assert launcher.fallback_urls == [URL]


def test_without_xdg_open_the_python_browser_is_used() -> None:
    launcher = Launcher()

    assert open_in_browser(
        URL, env={}, which=lambda name: None, popen=launcher.popen, fallback=launcher.fallback
    )

    assert launcher.calls == [] and launcher.fallback_urls == [URL]


def test_xdg_open_that_cannot_start_falls_back_to_the_python_browser() -> None:
    launcher = Launcher()

    def broken(args: list[str], **kwargs: Any) -> FakeProcess:
        raise OSError("non eseguibile")

    assert open_in_browser(URL, env={}, which=xdg, popen=broken, fallback=launcher.fallback)

    assert launcher.fallback_urls == [URL]


@pytest.mark.parametrize("value", ["1", "true", "yes"])
def test_no_browser_variable_opens_nothing_and_logs_the_address(
    value: str, caplog: pytest.LogCaptureFixture
) -> None:
    launcher = Launcher()

    with caplog.at_level(logging.INFO):
        opened = open_in_browser(
            URL,
            env={"BARDLOOP_NO_BROWSER": value},
            which=xdg,
            popen=launcher.popen,
            fallback=launcher.fallback,
        )

    assert opened  # non è un errore: il browser non si voleva
    assert launcher.calls == [] and launcher.fallback_urls == []
    assert URL in caplog.text


@pytest.mark.parametrize("value", ["", "0", "no"])
def test_no_browser_variable_off_means_open_as_usual(value: str) -> None:
    launcher = Launcher()

    open_in_browser(
        URL,
        env={"BARDLOOP_NO_BROWSER": value},
        which=xdg,
        popen=launcher.popen,
        fallback=launcher.fallback,
    )

    assert len(launcher.calls) == 1


# --- pagina dei problemi via HTTP ----------------------------------------------------------


def fetch(url: str) -> str:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(url, timeout=5) as response:
        return response.read().decode()


def test_the_problems_page_is_served_over_http_on_localhost() -> None:
    seen: list[str] = []

    def browser(url: str) -> bool:
        seen.append(url)
        assert url.startswith("http://127.0.0.1:")
        assert fetch(url) == "<p>Pd non trovato</p>"
        return True

    serve_page("<p>Pd non trovato</p>", browser)

    assert len(seen) == 1


def test_the_problems_server_is_gone_once_the_page_has_been_read() -> None:
    urls: list[str] = []
    serve_page("<p>x</p>", lambda url: urls.append(url) or fetch(url) and True)

    with pytest.raises(OSError):
        fetch(urls[0])


def test_the_problems_server_gives_up_when_nobody_reads_the_page() -> None:
    serve_page("<p>x</p>", lambda url: True, wait_s=0.2)  # il browser non si è mai collegato


def test_no_browser_variable_shows_no_problems_page_and_does_not_wait(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BARDLOOP_NO_BROWSER", "1")

    serve_page("<p>x</p>", lambda url: pytest.fail("nessun browser"), wait_s=30.0)


def test_the_problems_page_ignores_other_requests_such_as_the_icon() -> None:
    def browser(url: str) -> bool:
        with pytest.raises(OSError):  # 404 sulla icona
            fetch(url.split("?")[0] + "favicon.ico")
        assert fetch(url) == "<p>x</p>"
        return True

    serve_page("<p>x</p>", browser)
