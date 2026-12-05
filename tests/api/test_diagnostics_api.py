"""GET /api/diagnostica: cosa sta facendo Pd, per chi aiuta a capire un audio che non va."""

from __future__ import annotations

import platform
from pathlib import Path

from lettore.engine import protocol as p
from lettore.engine.audio_problems import AudioProblem
from lettore.engine.device_rate import DeviceRate
from lettore.engine.process import EngineDiagnostics
from lettore.version import VERSION
from tests.api.conftest import Harness


def test_diagnostics_report_what_pd_is_doing(api: Harness) -> None:
    api.engine.diagnostics_result = EngineDiagnostics(
        pd_path=Path("pd-finto") / "pd",
        pd_version="0.56-5",
        command_line=["pd-finto", "-nogui", "-r", "48000"],
        rate=48000,
        audiobuf_ms=25,
        devices="audio output devices:\n0. Scheda finta\n",
        stderr=["prima riga", "audio device not responding - closing audio"],
        device_rate=DeviceRate(44100, "Scheda finta", None),
        audio_problems=[AudioProblem("blocco", "audio device not responding - closing audio")],
    )
    api.emit(p.ActualRate(48000))
    api.wait(lambda s: s["motore"]["frequenza_vera"] is not None)

    response = api.client.get("/api/diagnostica")

    assert response.status_code == 200
    assert response.json() == {
        "app": VERSION,
        "sistema": platform.platform(),
        "stato_motore": "attivo",
        "messaggio_motore": None,
        "percorso_pd": str(api.engine.diagnostics_result.pd_path),
        "versione_pd": "0.56-5",
        "riga_di_comando": "pd-finto -nogui -r 48000",
        "frequenza_hz": 48000,
        "buffer_ms": 25,
        "dispositivi": "audio output devices:\n0. Scheda finta\n",
        "stderr": ["prima riga", "audio device not responding - closing audio"],
        "dispositivo_uscita": "Scheda finta",
        "frequenza_dispositivo_hz": 44100,
        "frequenza_dispositivo_nota": None,
        "frequenza_vera_hz": 48000,
        "problemi_audio": [
            {
                "tipo": "blocco",
                "riga": "audio device not responding - closing audio",
                "frequenza_chiesta_hz": None,
                "frequenza_usata_hz": None,
            }
        ],
    }


def test_diagnostics_when_pd_never_started_leave_the_unknowns_empty(api: Harness) -> None:
    api.engine.diagnostics_result = EngineDiagnostics(
        pd_path=None,
        pd_version=None,
        command_line=None,
        rate=48000,
        audiobuf_ms=80,
        devices="",
        stderr=[],
    )

    body = api.client.get("/api/diagnostica").json()

    assert body["percorso_pd"] is None
    assert body["versione_pd"] is None
    assert body["riga_di_comando"] is None
    assert body["buffer_ms"] == 80
    assert body["stderr"] == []


def test_diagnostics_say_why_the_device_rate_is_unknown_and_that_pd_has_not_reported_yet(
    api: Harness,
) -> None:
    api.engine.diagnostics_result = EngineDiagnostics(
        pd_path=None,
        pd_version=None,
        command_line=None,
        rate=48000,
        audiobuf_ms=80,
        devices="",
        stderr=[],
        device_rate=DeviceRate(None, None, "Windows non permette di leggerla"),
    )

    body = api.client.get("/api/diagnostica").json()

    assert body["frequenza_dispositivo_hz"] is None
    assert body["frequenza_dispositivo_nota"] == "Windows non permette di leggerla"
    assert body["dispositivo_uscita"] is None
    assert body["frequenza_vera_hz"] is None
    assert body["problemi_audio"] == []


def test_diagnostics_expose_the_rates_of_a_sample_rate_fallback(api: Harness) -> None:
    line = "warning: requested samplerate 48000 not supported, using 44100."
    api.engine.diagnostics_result = EngineDiagnostics(
        pd_path=None,
        pd_version=None,
        command_line=None,
        rate=48000,
        audiobuf_ms=80,
        devices="",
        stderr=[line],
        audio_problems=[AudioProblem("frequenza", line, requested_hz=48000, used_hz=44100)],
    )

    body = api.client.get("/api/diagnostica").json()

    assert body["problemi_audio"] == [
        {
            "tipo": "frequenza",
            "riga": line,
            "frequenza_chiesta_hz": 48000,
            "frequenza_usata_hz": 44100,
        }
    ]
