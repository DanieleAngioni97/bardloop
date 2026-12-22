"""Impostazioni audio avanzate: API, frequenza e buffer di Pd, salvate come i predefiniti.

Cambiarle riavvia il motore; la frequenza fa ricontare i campioni al regista e converte i brani
in una cartella della cache a parte. Il livello di Qualità decide frequenza e buffer; i campi
avanzati li scavalcano. La fixture `paths` dei test sceglie Alta (48 kHz, come i motori finti):
i test dei valori di fabbrica usano `built_in` (conftest).
"""

from __future__ import annotations

import json
import sys
import wave
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from lettore.api.service import _audio_settings
from lettore.config import Paths
from lettore.domain.defaults import Defaults
from lettore.engine import protocol as p
from tests.api.conftest import WITHOUT_SHEET, Harness, make_harness


def _put(api: Harness, **changes: object) -> Any:
    body = {**api.client.get("/api/predefiniti").json(), **changes}
    return api.client.put("/api/predefiniti", json=body)


def test_audio_defaults_are_the_lowest_quality_with_no_override(built_in: Harness) -> None:
    body = built_in.client.get("/api/predefiniti").json()

    assert (body["api_audio"], body["qualita"]) == ("predefinita", "bassa")
    assert (body["frequenza_hz"], body["buffer_ms"]) == (None, None)
    assert built_in.engine.audio == ("predefinita", 22050, 80)
    assert built_in.state()["motore"]["frequenza_chiesta"] == 22050


@pytest.mark.parametrize(
    ("platform", "expected_apis", "buffers"),
    [
        ("win32", ["predefinita", "portaudio"], {"alta": 80, "normale": 80, "bassa": 80}),
        ("linux", ["predefinita", "portaudio"], {"alta": 25, "normale": 50, "bassa": 80}),
        ("darwin", ["predefinita"], {"alta": 25, "normale": 50, "bassa": 80}),
    ],
)
def test_options_list_only_what_this_system_has(
    api: Harness,
    monkeypatch: pytest.MonkeyPatch,
    platform: str,
    expected_apis: list[str],
    buffers: dict[str, int],
) -> None:
    monkeypatch.setattr(sys, "platform", platform)

    body = api.client.get("/api/audio/opzioni").json()

    assert [a["id"] for a in body["api"]] == expected_apis
    assert all(a["nome"] for a in body["api"])
    assert body["frequenze_hz"] == [22050, 32000, 44100, 48000, 88200, 96000]
    assert body["predefiniti"] == {
        "api_audio": "predefinita",
        "qualita": "bassa",
        "frequenza_hz": 22050,
        "buffer_ms": 80,
    }
    # per ogni livello ciò che Pd riceverà su questo sistema, buffer minimo di Windows compreso
    assert body["qualita"] == [
        {"id": "alta", "nome": "Alta", "frequenza_hz": 48000, "buffer_ms": buffers["alta"]},
        {
            "id": "normale",
            "nome": "Normale",
            "frequenza_hz": 32000,
            "buffer_ms": buffers["normale"],
        },
        {"id": "bassa", "nome": "Bassa", "frequenza_hz": 22050, "buffer_ms": buffers["bassa"]},
    ]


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
    [
        {"frequenza_hz": 12345},
        {"api_audio": "asio"},
        {"buffer_ms": 5},
        {"buffer_ms": 5000},
        {"qualita": "ultra"},
    ],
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

    _put(api, qualita="alta", frequenza_hz=None, buffer_ms=None)

    assert api.engine.restarts == 2
    assert api.engine.audio == ("predefinita", 48000, None)
    assert api.state()["motore"]["frequenza_chiesta"] == 48000


@pytest.mark.parametrize(
    ("level", "expected"),
    [("alta", (48000, None)), ("normale", (32000, 50)), ("bassa", (22050, 80))],
)
def test_changing_the_quality_restarts_the_engine_with_the_level_values(
    api: Harness, level: str, expected: tuple[int, int | None], monkeypatch: pytest.MonkeyPatch
) -> None:
    # i valori dei livelli; il minimo di 80 ms su Windows ha i suoi test
    monkeypatch.setattr("lettore.api.service.system_audiobuf_floor_ms", lambda: 0)
    api.client.put("/api/predefiniti", json={**Defaults().model_dump(), "qualita": "normale"})
    api.engine.restarts = 0

    _put(api, qualita=level, frequenza_hz=None, buffer_ms=None)

    assert api.engine.audio == ("predefinita", *expected)
    assert api.engine.restarts == (0 if level == "normale" else 1)
    assert api.state()["motore"]["frequenza_chiesta"] == expected[0]


def test_an_explicit_rate_overrides_the_quality_level(api: Harness) -> None:
    _put(api, qualita="bassa", frequenza_hz=44100, buffer_ms=None)

    assert api.engine.audio == ("predefinita", 44100, 80)


def test_the_quality_is_saved_with_the_other_defaults(api: Harness, paths: Paths) -> None:
    _put(api, qualita="normale")

    saved = json.loads(paths.defaults.read_text())
    assert (saved["qualita"], saved["frequenza_hz"], saved["buffer_ms"]) == ("normale", None, None)


@pytest.mark.parametrize(
    ("level", "expected_buffer"), [("alta", None), ("normale", 80), ("bassa", 80)]
)
def test_on_windows_the_buffer_of_a_level_is_never_below_80_ms(
    monkeypatch: pytest.MonkeyPatch, level: str, expected_buffer: int | None
) -> None:
    monkeypatch.setattr(sys, "platform", "win32")

    _, _, buffer = _audio_settings(Defaults(qualita=level))  # type: ignore[arg-type]

    assert buffer == expected_buffer


def test_off_windows_the_buffer_of_the_normal_level_is_50_ms(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "linux")

    assert _audio_settings(Defaults(qualita="normale")) == ("predefinita", 32000, 50)


def test_on_windows_an_explicit_buffer_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "win32")

    assert _audio_settings(Defaults(buffer_ms=40))[2] == 40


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


def test_the_window_of_the_decks_follows_the_quality_level_at_startup(api: Harness) -> None:
    # il file dei predefiniti dell'harness sceglie Alta: 30 s a 48000 Hz
    assert api.engine.window_pieces == 15


@pytest.mark.parametrize(("level", "pieces"), [("alta", 15), ("normale", 10), ("bassa", 5)])
def test_changing_the_quality_restarts_the_engine_with_the_window_of_the_level(
    api: Harness, level: str, pieces: int
) -> None:
    api.client.put("/api/predefiniti", json={**Defaults().model_dump(), "qualita": "normale"})
    api.engine.restarts = 0

    _put(api, qualita=level, frequenza_hz=None, buffer_ms=None)

    assert api.engine.window_pieces == pieces


def test_a_new_window_alone_restarts_the_engine(api: Harness) -> None:
    # stessa frequenza e stesso buffer scelti a mano: cambia solo la finestra (20 s contro 30 s)
    _put(api, qualita="normale", frequenza_hz=48000, buffer_ms=80)
    api.engine.restarts = 0

    _put(api, qualita="bassa", frequenza_hz=48000, buffer_ms=80)

    assert api.engine.restarts == 1
    assert api.engine.window_pieces == 10
