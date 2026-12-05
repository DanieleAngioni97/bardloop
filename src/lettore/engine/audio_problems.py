"""Le righe di stderr di Pd che raccontano un problema audio.

Solo messaggi che esistono nei sorgenti di Pd 0.56-5 (la versione del pacchetto), con il file di
origine: niente righe indovinate. Pd non scrive niente per un underrun con PortAudio (macOS,
Windows): `sys_log_error` accende solo l'indicatore della finestra grafica, che con `-nogui` non
c'è; e `nt_logerror` di MMIO è dentro un `#if 0`. L'assenza di righe quindi non prova che l'audio
vada bene. L'unico underrun che Pd scrive è quello di ALSA (Linux).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

INTERRUPTION = "interruzione"  # il buffer si è svuotato: l'audio salta o ronza
OPENING = "apertura"  # Pd non riesce ad aprire o a usare il dispositivo
STUCK = "blocco"  # il dispositivo ha smesso di rispondere
RATE = "frequenza"  # il dispositivo non regge la frequenza chiesta: Pd ne usa un'altra

ERROR_PREFIX = "error: "  # s_print.c: `pd_error` scrive «error: » davanti, `post` niente

# (tipo, espressione sulla riga in minuscolo, file di Pd 0.56-5 e punto in cui nasce)
PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    # s_audio_alsa.c, alsa_send_dacs: xrun di ALSA, ripreso con snd_pcm_start / snd_pcm_prepare
    (INTERRUPTION, re.compile(r"^restart alsa (input|output)$")),
    (INTERRUPTION, re.compile(r"^alsa xrun recovery apparently failed$")),
    (INTERRUPTION, re.compile(r"^write error: ")),
    (INTERRUPTION, re.compile(r"^read reset error ")),
    # s_audio_pa.c (pa_reopen_audio) e s_audio.c (sys_try_reopen_audio): l'uscita non risponde
    (STUCK, re.compile(r"^audio device not responding")),
    (STUCK, re.compile(r"^trying to reopen audio device")),
    (STUCK, re.compile(r"^cannot reopen audio")),  # m_sched.c
    # s_audio_pa.c: pa_open_audio, pa_open_stream
    (OPENING, re.compile(r"^error(#-?\d+)? opening audio")),
    (OPENING, re.compile(r"^could not start stream")),
    # s_audio_alsa.c, check_error: «ALSA [input |output ]error (<funzione>): <testo>»
    (OPENING, re.compile(r"^alsa (input |output )?error \(")),
    # s_audio_mmio.c, nt_waveinerror / nt_waveouterror: «<funzione WinMM>: <testo di Windows>»
    (OPENING, re.compile(r"^wave(in|out)[a-z]+( device)?: ")),
)


# s_audio_pa.c, pa_open_audio: «warning: requested samplerate %d not supported, using %d.»
RATE_FALLBACK = re.compile(r"^(?:warning: )?requested samplerate (\d+) not supported, using (\d+)")


@dataclass(frozen=True)
class AudioProblem:
    kind: str  # INTERRUPTION, OPENING, STUCK o RATE
    line: str
    requested_hz: int | None = None  # solo per RATE: la frequenza chiesta a Pd
    used_hz: int | None = None  # solo per RATE: quella che Pd ha usato davvero


def find_audio_problems(lines: list[str]) -> list[AudioProblem]:
    """Le righe di Pd che indicano un problema audio, nell'ordine in cui sono arrivate."""
    found: list[AudioProblem] = []
    for line in lines:
        lowered = line.strip().lower().removeprefix(ERROR_PREFIX)
        fallback = RATE_FALLBACK.search(lowered)
        if fallback:
            requested, used = (int(hz) for hz in fallback.groups())
            found.append(AudioProblem(RATE, line, requested_hz=requested, used_hz=used))
            continue
        for kind, pattern in PATTERNS:
            if pattern.search(lowered):
                found.append(AudioProblem(kind, line))
                break
    return found
