"""Quali righe di stderr di Pd sono un problema audio. I testi sono quelli dei sorgenti di Pd
0.56-5 (file indicato accanto a ciascuno), non righe inventate."""

from __future__ import annotations

import pytest

from lettore.engine.audio_problems import AudioProblem, find_audio_problems

CASES = [
    # s_audio_alsa.c, sys_send_dacs / alsa_pollfd: underrun di ALSA
    ("restart alsa output", "interruzione"),
    ("restart alsa input", "interruzione"),
    ("alsa xrun recovery apparently failed", "interruzione"),
    ("write error: Broken pipe (-32)", "interruzione"),
    # s_audio_pa.c e s_audio.c: l'uscita smette di rispondere, Pd la richiude e riprova
    ("audio device not responding - closing audio", "blocco"),
    ("error: audio device not responding - closing audio.", "blocco"),  # pd_error: «error: »
    ("error: trying to reopen audio device", "blocco"),
    ("error: Cannot reopen audio: would deadlock", "blocco"),
    # s_audio_pa.c: apertura del dispositivo con PortAudio
    ("error#-9985 opening audio: Device unavailable", "apertura"),
    ("error: error opening audio: Invalid sample rate", "apertura"),
    ("could not start stream; closing audio: Unanticipated host error", "apertura"),
    # s_audio_alsa.c, check_error
    ("ALSA output error (snd_pcm_open): Device or resource busy", "apertura"),
    ("ALSA input error (snd_pcm_hw_params_set_rate_min): Invalid argument", "apertura"),
    # s_audio_mmio.c, nt_waveouterror / nt_waveinerror (testo di Windows dopo i due punti)
    ("waveOutOpen device: The specified device is already in use.", "apertura"),
    ("waveInOpen: Invalid device ID.", "apertura"),
]


@pytest.mark.parametrize(("line", "kind"), CASES)
def test_known_pd_audio_messages_are_recognised_with_their_kind(line: str, kind: str) -> None:
    assert find_audio_problems([line]) == [AudioProblem(kind, line)]


@pytest.mark.parametrize(
    "line",
    [
        "successfully reopened audio device",  # il problema è passato
        "audio output devices:",
        "0. Core Audio: BlackHole 2ch",
        "Pd-0.56-5 compiled 2025-12-01",
        "opening audio...",
        "error: pd could not find the patch",  # un errore, ma non dell'audio
        "",
    ],
)
def test_other_lines_are_not_audio_problems(line: str) -> None:
    assert find_audio_problems([line]) == []


def test_problems_keep_the_order_of_the_lines_and_skip_the_rest() -> None:
    lines = [
        "Pd-0.56-5",
        "restart alsa output",
        "successfully reopened audio device",
        "audio device not responding - closing audio",
        "restart alsa output",
    ]

    assert [(p.kind, p.line) for p in find_audio_problems(lines)] == [
        ("interruzione", "restart alsa output"),
        ("blocco", "audio device not responding - closing audio"),
        ("interruzione", "restart alsa output"),
    ]


def test_rate_fallback_is_recognised_with_both_rates() -> None:
    # s_audio_pa.c, pa_open_audio: Pd non apre alla frequenza chiesta e ne usa un'altra
    line = "warning: requested samplerate 48000 not supported, using 44100."

    assert find_audio_problems([line]) == [
        AudioProblem("frequenza", line, requested_hz=48000, used_hz=44100)
    ]


def test_rate_fallback_without_the_warning_prefix_is_recognised() -> None:
    line = "requested samplerate 44100 not supported, using 48000."

    assert find_audio_problems([line]) == [
        AudioProblem("frequenza", line, requested_hz=44100, used_hz=48000)
    ]


def test_other_problems_carry_no_rates() -> None:
    [problem] = find_audio_problems(["restart alsa output"])

    assert (problem.requested_hz, problem.used_hz) == (None, None)
