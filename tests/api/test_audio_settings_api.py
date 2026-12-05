"""Impostazioni audio avanzate: API, frequenza e buffer di Pd, salvate come i predefiniti.

Cambiarle riavvia il motore; la frequenza fa ricontare i campioni al regista e converte i brani
in una cartella della cache a parte.
"""

from __future__ import annotations

import json
import sys
import wave
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from lettore.config import Paths
from lettore.domain.defaults import Defaults
from lettore.engine import protocol as p
from tests.api.conftest import WITHOUT_SHEET, Harness, make_harness


def _put(api: Harness, **changes: object) -> Any:
    body = {**Defaults().model_dump(), **changes}
    return api.client.put("/api/predefiniti", json=body)


def test_audio_defaults_are_the_behaviour_of_today(api: Harness) -> None:
    body = api.client.get("/api/predefiniti").json()

    assert (body["api_audio"], body["frequenza_hz"], body["buffer_ms"]) == (
        "predefinita",
        48000,
        None,
    )
    assert api.engine.audio == ("predefinita", 48000, None)


@pytest.mark.parametrize(
    ("platform", "expected_apis", "buffer"),
    [
        ("win32", ["predefinita", "portaudio"], 80),
        ("linux", ["predefinita", "portaudio"], 25),
        ("darwin", ["predefinita"], 25),
    ],
)
def test_options_list_only_what_this_system_has(
    api: Harness,
    monkeypatch: pytest.MonkeyPatch,
    platform: str,
    expected_apis: list[str],
    buffer: int,
) -> None:
    monkeypatch.setattr(sys, "platform", platform)

    body = api.client.get("/api/audio/opzioni").json()

    assert [a["id"] for a in body["api"]] == expected_apis
    assert all(a["nome"] for a in body["api"])
    assert body["frequenze_hz"] == [44100, 48000, 88200, 96000]
    assert body["predefiniti"] == {
        "api_audio": "predefinita",
        "frequenza_hz": 48000,
        "buffer_ms": buffer,
    }


def test_options_on_windows_name_the_default_after_mmio_the_api_it_really_is(
    api: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "platform", "win32")

    names = {a["id"]: a["nome"] for a in api.client.get("/api/audio/opzioni").json()["api"]}

    assert "MMIO" in names["predefinita"]
    assert "PortAudio" in names["portaudio"]
    # il Pd ufficiale per Windows ha WASAPI e ASIO, non MME: nessuna voce lo promette
    assert set(names) == {"predefinita", "portaudio"}
    assert not any("MME" in name for name in names.values())


@pytest.mark.parametrize(
    "change",
    [{"frequenza_hz": 22050}, {"api_audio": "asio"}, {"buffer_ms": 5}, {"buffer_ms": 5000}],
)
def test_audio_values_out_of_range_are_refused(api: Harness, change: dict[str, object]) -> None:
    assert _put(api, **change).status_code == 422
    assert api.engine.restarts == 0


def test_changing_the_audio_settings_restarts_the_engine_with_them(api: Harness) -> None:
    response = _put(api, api_audio="portaudio", frequenza_hz=44100, buffer_ms=120)

    assert response.status_code == 200
    assert api.engine.restarts == 1
    assert api.engine.audio == ("portaudio", 44100, 120)
    assert api.state()["motore"]["frequenza_chiesta"] == 44100


def test_other_settings_leave_the_engine_alone(api: Harness) -> None:
    assert _put(api, tema="neon").status_code == 200
    assert _put(api, tema="neon").status_code == 200

    assert api.engine.restarts == 0


def test_restoring_the_defaults_restarts_the_engine_on_the_old_values(api: Harness) -> None:
    _put(api, frequenza_hz=96000, buffer_ms=200)

    _put(api)

    assert api.engine.restarts == 2
    assert api.engine.audio == ("predefinita", 48000, None)
    assert api.state()["motore"]["frequenza_chiesta"] == 48000


@pytest.fixture
def saved_44100(paths: Paths, tmp_path: Path) -> Iterator[Harness]:
    paths.defaults.parent.mkdir(parents=True, exist_ok=True)
    paths.defaults.write_text(json.dumps({"frequenza_hz": 44100, "buffer_ms": 60}))
    yield from make_harness(paths, tmp_path)


def test_saved_audio_settings_are_used_at_startup(saved_44100: Harness) -> None:
    assert saved_44100.engine.audio == ("predefinita", 44100, 60)
    assert saved_44100.state()["motore"]["frequenza_chiesta"] == 44100


def _cached_rates(paths: Paths) -> dict[str, int]:
    found = {}
    for wav in paths.cache.glob("*/*.wav"):
        with wave.open(str(wav)) as w:
            found[wav.parent.name] = w.getframerate()
    return found


def test_tracks_are_converted_to_the_rate_of_the_engine_in_a_cache_folder_of_its_own(
    saved_44100: Harness, paths: Paths
) -> None:
    saved_44100.act("suona-brano", {"id": WITHOUT_SHEET})
    saved_44100.wait(lambda s: s["trasporto"] == "caricamento")

    assert _cached_rates(paths) == {"44100": 44100}

    _put(saved_44100, frequenza_hz=48000)
    saved_44100.act("suona-brano", {"id": WITHOUT_SHEET})
    saved_44100.wait(lambda s: s["trasporto"] == "caricamento")

    assert _cached_rates(paths) == {"44100": 44100, "48000": 48000}


def test_a_playing_track_resumes_on_the_same_second_at_the_new_rate(api: Harness) -> None:
    api.act("suona-brano", {"id": WITHOUT_SHEET})
    api.emit(p.Loaded(0, 144_000, 48_000))
    api.wait(lambda s: s["trasporto"] == "suona")
    api.emit(p.Position(0, 96_000))  # 2,0 s a 48 kHz
    api.wait(lambda s: s["posizione_s"] == 2.0)
    api.engine.sent.clear()

    _put(api, frequenza_hz=44100)

    api.wait(lambda s: any(isinstance(c, p.Load) for c in api.engine.sent))
    [load] = [c for c in api.engine.sent if isinstance(c, p.Load)]
    assert Path(load.path).parent.name == "44100"
    api.emit(p.Loaded(0, 132_300, 44_100))
    api.wait(lambda s: s["trasporto"] == "suona")
    plays = [c for c in api.engine.sent if isinstance(c, p.Play)]
    assert plays[-1].position == 88_200  # 2,0 s a 44,1 kHz
