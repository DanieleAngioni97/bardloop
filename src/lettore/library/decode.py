"""Decodifica dei file audio in WAV a 16 bit, alla frequenza e con i canali richiesti.

Un decodificatore per sistema: `afconvert` su macOS, `soundfile` altrove (più PyAV per M4A e
AAC, quando c'è). Il resto dell'app vede solo `Decoder`; i formati che si possono leggere sono
quelli dei decodificatori disponibili (`supported_extensions`), così un file che qui non si sa
leggere non compare in libreria invece di fallire alla riproduzione.

Per aggiungere un decodificatore: una classe con `extensions`, `to_wav` e `create()` (None se non
è utilizzabile), poi una riga in `_factories`.
"""

from __future__ import annotations

import math
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Protocol

import numpy as np


class ConversionError(RuntimeError):
    """Il file non si converte in WAV."""


class Decoder(Protocol):
    def to_wav(self, source: Path, target: Path, rate: int, channels: int) -> None:
        """Scrive `target`; solleva ConversionError se il file non si decodifica."""


class FormatDecoder(Decoder, Protocol):
    """Un decodificatore che dichiara quali estensioni legge (minuscole, col punto)."""

    extensions: frozenset[str]


class AfconvertDecoder:
    """`afconvert` di macOS: legge MP3, M4A/AAC, FLAC, WAV e AIFF senza dipendenze."""

    extensions = frozenset({".mp3", ".m4a", ".aac", ".flac", ".wav", ".aif", ".aiff", ".caf"})

    def __init__(self, executable: str = "afconvert") -> None:
        self.executable = executable

    @classmethod
    def create(cls) -> AfconvertDecoder | None:
        executable = shutil.which("afconvert")
        return cls(executable) if executable is not None else None

    def to_wav(self, source: Path, target: Path, rate: int, channels: int) -> None:
        line = [self.executable, "-f", "WAVE", "-d", f"LEI16@{rate}", "-c", str(channels)]
        result = subprocess.run(
            [*line, str(source), str(target)], capture_output=True, text=True, check=False
        )
        if result.returncode != 0:
            raise ConversionError(
                f"{source.name}: {result.stderr.strip() or 'conversione fallita'}"
            )


# Ricampionatore: sinc finestrata (Kaiser) a fasi, in numpy. `soundfile` legge e basta.
ZERO_CROSSINGS = 24  # lobi del filtro per lato, alla frequenza più bassa tra le due
KAISER_BETA = 9.0  # circa 90 dB di attenuazione fuori banda
PASSBAND = 0.98  # il taglio sta appena sotto Nyquist, per non lasciar passare l'immagine
BLOCK_FRAMES = 65536  # frame letti, ricampionati e scritti alla volta: la memoria non cresce


_MINUS_3_DB = math.sqrt(0.5)
# ITU-R BS.775, 5.1 → stereo, ordine WAV (FL FR FC LFE BL BR): il centro e i surround entrano
# a -3 dB nel proprio lato, l'LFE resta fuori. Non si normalizza: i picchi si limitano in scrittura.
_DOWNMIX_5_1 = np.array(
    [
        [1, 0],
        [0, 1],
        [_MINUS_3_DB, _MINUS_3_DB],
        [0, 0],
        [_MINUS_3_DB, 0],
        [0, _MINUS_3_DB],
    ],
    dtype=np.float32,
)


def _remix(data: np.ndarray, channels: int) -> np.ndarray:
    """`data` (frame, canali) col numero di canali richiesto.

    Verso il mono da più canali: media dei canali dopo il downmix a stereo. Verso lo stereo da
    5.1: matrice ITU-R BS.775. Da altri conteggi sopra due (3, 4, 5, 7.1...) non c'è un ordine
    certo dei canali: i pari (0, 2, 4...) vanno a sinistra e i dispari a destra, ognuno come
    media del proprio gruppo; così nessun canale va perso e il livello resta quello di un canale.
    """
    have = data.shape[1]
    if have == channels:
        return data
    if have == 1:
        return np.repeat(data, channels, axis=1)
    if channels == 1:
        return _remix(data, 2).mean(axis=1, keepdims=True)
    if channels == 2:
        if have == 6:
            return data @ _DOWNMIX_5_1
        return np.stack([data[:, 0::2].mean(axis=1), data[:, 1::2].mean(axis=1)], axis=1)
    if have > channels:
        return data[:, :channels]
    raise ValueError(f"da {have} a {channels} canali")


def _phase_weights(up: int, down: int, half: int, cutoff: float) -> np.ndarray:
    """Pesi (up, 2*half): riga j = filtro per l'uscita che cade j*down/up campioni dopo un
    campione d'ingresso. Ogni riga somma a 1, così il livello continuo resta intatto."""
    frac = (np.arange(up) * down % up) / up  # parte frazionaria di j*down/up
    taps = np.arange(-half + 1, half + 1)  # campioni d'ingresso vicini
    t = frac[:, None] - taps[None, :]
    window = np.i0(KAISER_BETA * np.sqrt(np.clip(1 - (t / half) ** 2, 0, None))) / np.i0(
        KAISER_BETA
    )
    weights = cutoff * np.sinc(cutoff * t) * window
    return (weights / weights.sum(axis=1, keepdims=True)).astype(np.float32)


class _StreamResampler:
    """Il ricampionatore a blocchi: `push` dà le uscite che i blocchi finora ricevuti bastano a
    calcolare, `finish` le ultime. Tiene solo la coda d'ingresso che la finestra del filtro ancora
    usa, quindi la memoria non dipende dalla durata. Con gli stessi pesi dà lo stesso risultato
    di un'unica passata sul file intero."""

    def __init__(self, src_rate: int, rate: int, channels: int) -> None:
        self.channels = channels
        self.passthrough = src_rate == rate
        gcd = math.gcd(src_rate, rate)
        self.up, self.down = rate // gcd, src_rate // gcd
        cutoff = min(1.0, self.up / self.down) * PASSBAND
        self.half = math.ceil(ZERO_CROSSINGS / cutoff)
        self.weights = _phase_weights(self.up, self.down, self.half, cutoff)
        # mezza finestra di silenzio prima del primo campione, com'era con np.pad
        self.buffer = np.zeros((self.half, channels), dtype=np.float32)
        self.base = -self.half  # indice d'ingresso del primo campione del buffer
        self.next_out = 0  # prossimo campione d'uscita da calcolare
        self.frames_in = 0

    def push(self, block: np.ndarray) -> np.ndarray:
        if self.passthrough:
            return block
        self.frames_in += len(block)
        self.buffer = np.concatenate([self.buffer, block.astype(np.float32, copy=False)])
        return self._emit(None)

    def finish(self) -> np.ndarray:
        if self.passthrough:
            return np.empty((0, self.channels), dtype=np.float32)
        out_frames = (self.frames_in * self.up + self.down // 2) // self.down
        tail = np.zeros((self.half + self.down + 2, self.channels), dtype=np.float32)
        self.buffer = np.concatenate([self.buffer, tail])
        return self._emit(out_frames)

    def _emit(self, limit: int | None) -> np.ndarray:
        up, down, half = self.up, self.down, self.half
        last = self.base + len(self.buffer) - 1 - half  # ultimo campione d'ingresso al centro
        end = max(((last + 1) * up - 1) // down + 1, self.next_out)  # uscite calcolabili
        if limit is not None:
            end = min(end, limit)
        first_out = self.next_out
        out = np.empty((max(end - first_out, 0), self.channels), dtype=np.float32)
        for offset in range(min(up, len(out))):  # le prime `up` uscite aprono ognuna una fase
            k = first_out + offset
            count = len(range(k, end, up))
            start = k * down // up + 1 - half - self.base  # inizio finestra nel buffer
            span = self.buffer[start : start + (count - 1) * down + 2 * half]
            windows = np.lib.stride_tricks.sliding_window_view(span, 2 * half, axis=0)
            out[k - first_out :: up] = windows[::down] @ self.weights[k % up]
        if len(out):
            self.next_out = end
            drop = end * down // up + 1 - half - self.base
            if drop > 0:  # copia: una vista terrebbe vivo l'intero buffer
                self.buffer = self.buffer[drop:].copy()
                self.base += drop
        return out


_SOUNDFILE_EXTENSIONS = {  # nome del formato in libsndfile → estensioni
    "WAV": (".wav",),
    "AIFF": (".aif", ".aiff"),
    "FLAC": (".flac",),
    "CAF": (".caf",),
    "OGG": (".ogg", ".oga"),
    "MP3": (".mp3",),
}


class SoundfileDecoder:
    """`soundfile` (libsndfile): MP3, FLAC, WAV, AIFF, CAF, OGG, su ogni sistema."""

    def __init__(self) -> None:
        import soundfile

        # solo ciò che questa libsndfile sa leggere davvero (l'MP3 c'è dalla 1.1)
        formats = soundfile.available_formats()
        self.extensions = frozenset(
            ext for name, exts in _SOUNDFILE_EXTENSIONS.items() if name in formats for ext in exts
        )

    @classmethod
    def create(cls) -> SoundfileDecoder | None:
        try:
            import soundfile  # noqa: F401  (si importa qui: senza libsndfile solleva OSError)
        except (ImportError, OSError):
            return None
        return cls()

    def to_wav(self, source: Path, target: Path, rate: int, channels: int) -> None:
        import soundfile

        try:
            with soundfile.SoundFile(source) as reader:
                resampler = _StreamResampler(reader.samplerate, rate, channels)
                with soundfile.SoundFile(
                    target, "w", samplerate=rate, channels=channels, subtype="PCM_16", format="WAV"
                ) as writer:
                    written = 0
                    for block in reader.blocks(
                        blocksize=BLOCK_FRAMES, dtype="float32", always_2d=True
                    ):
                        written += _write_float(writer, resampler.push(_remix(block, channels)))
                    written += _write_float(writer, resampler.finish())
        except ValueError as exc:
            raise ConversionError(f"{source.name}: {exc}") from exc
        except (soundfile.SoundFileError, OSError) as exc:
            raise ConversionError(f"{source.name}: {exc}") from exc
        if written == 0:
            raise ConversionError(f"{source.name}: file vuoto")


def _write_float(writer: Any, data: np.ndarray) -> int:
    """Scrive `data` (float32, -1..1) come PCM a 16 bit, con arrotondamento e senza wrap."""
    if len(data):
        writer.write(np.clip(np.rint(data * 32768), -32768, 32767).astype("<i2"))
    return len(data)


class PyAVDecoder:
    """PyAV (FFmpeg) per M4A e AAC, che libsndfile non legge; solo su Windows e Linux."""

    extensions = frozenset({".m4a", ".aac"})

    @classmethod
    def create(cls) -> PyAVDecoder | None:
        try:
            import av  # noqa: F401
        except ImportError:
            return None
        return cls()

    def to_wav(self, source: Path, target: Path, rate: int, channels: int) -> None:
        import av
        import soundfile

        try:
            with av.open(str(source)) as container:
                if not container.streams.audio:
                    raise ConversionError(f"{source.name}: nessuna traccia audio")
                stream = container.streams.audio[0]
                # un'origine mono resta mono (FFmpeg lo porterebbe a stereo a -3 dB): il canale
                # si duplica poi con `_remix`, come per ogni altro formato
                decoded = 1 if channels == 1 or stream.layout.nb_channels == 1 else 2
                resampler = av.AudioResampler(
                    format="s16", layout="mono" if decoded == 1 else "stereo", rate=rate
                )
                with soundfile.SoundFile(
                    target, "w", samplerate=rate, channels=channels, subtype="PCM_16", format="WAV"
                ) as writer:
                    written = 0
                    for frame in container.decode(stream):
                        for out in resampler.resample(frame):
                            written += _write_pcm(writer, out.to_ndarray(), decoded, channels)
                    for out in resampler.resample(None):  # svuota il ricampionatore
                        written += _write_pcm(writer, out.to_ndarray(), decoded, channels)
        except (
            av.error.FFmpegError,
            soundfile.SoundFileError,
            OSError,
            ValueError,
            IndexError,
        ) as exc:
            # ValueError: formato o layout cambiati a metà flusso; IndexError: stream mancante
            raise ConversionError(f"{source.name}: {exc}") from exc
        if written == 0:
            raise ConversionError(f"{source.name}: file vuoto")


def _write_pcm(writer: Any, samples: np.ndarray, decoded: int, channels: int) -> int:
    """Scrive un frame `s16` di PyAV, portato ai `channels` richiesti."""
    pcm = _remix(samples.reshape(-1, decoded), channels)
    writer.write(pcm)
    return len(pcm)


class RoutingDecoder:
    """Più decodificatori in ordine di preferenza: ogni file va al primo che ne legge il tipo."""

    def __init__(self, decoders: Sequence[FormatDecoder]) -> None:
        self.decoders = list(decoders)
        self.extensions = frozenset().union(*(d.extensions for d in self.decoders))

    def pick(self, source: Path) -> FormatDecoder | None:
        """Il decodificatore che leggerebbe `source`, o None se nessuno ne legge il tipo."""
        suffix = source.suffix.lower()
        return next((d for d in self.decoders if suffix in d.extensions), None)

    def to_wav(self, source: Path, target: Path, rate: int, channels: int) -> None:
        decoder = self.pick(source)
        if decoder is None:
            raise ConversionError(f"{source.name}: formato non supportato su questo sistema")
        return decoder.to_wav(source, target, rate, channels)


def _factories(platform: str) -> list[Callable[[], FormatDecoder | None]]:
    """L'UNICO punto dove si registrano i decodificatori, per sistema e in ordine di preferenza.

    Ognuno è una funzione che restituisce il decodificatore, o None se qui non è utilizzabile.
    """
    if platform == "darwin":
        return [AfconvertDecoder.create]
    return [SoundfileDecoder.create, PyAVDecoder.create]


def available_decoders() -> list[FormatDecoder]:
    return [d for make in _factories(sys.platform) if (d := make()) is not None]


def supported_extensions() -> frozenset[str]:
    """Le estensioni che i decodificatori disponibili sanno leggere."""
    return frozenset().union(*(d.extensions for d in available_decoders()))


def default_decoder() -> Decoder:
    decoders = available_decoders()
    if not decoders:
        raise ConversionError("nessun decodificatore audio disponibile su questo sistema")
    return decoders[0] if len(decoders) == 1 else RoutingDecoder(decoders)
