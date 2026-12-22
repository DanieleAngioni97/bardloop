"""Decodifica dei file audio in WAV a 16 bit, alla frequenza e con i canali richiesti.

Un decodificatore per sistema: `afconvert` su macOS, `soundfile` altrove (più, per M4A e AAC,
Media Foundation su Windows e PyAV su Linux, quando ci sono). Il resto dell'app vede solo
`Decoder`; i formati che si possono leggere sono quelli dei decodificatori disponibili
(`supported_extensions`), così un file che qui non si sa leggere non compare in libreria invece
di fallire alla riproduzione.

Per aggiungere un decodificatore: una classe con `extensions`, `to_wav` e `create()` (None se non
è utilizzabile), poi una riga in `_factories`.
"""

from __future__ import annotations

import ctypes
import math
import shutil
import subprocess
import sys
import uuid
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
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


class BlockDecoder(Protocol):
    """Un decodificatore che sa dare l'audio direttamente in memoria, senza passare dal WAV."""

    def blocks(self, source: Path, rate: int, channels: int) -> Iterator[np.ndarray]:
        """Blocchi float32 (frame, canali) alla frequenza `rate`, in ordine; ConversionError se
        il file non si decodifica o è vuoto."""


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
        if len(out):
            # una sola vista per chiamata: ogni fase ne affetta le finestre che le servono
            windows = np.lib.stride_tricks.sliding_window_view(self.buffer, 2 * half, axis=0)
        for offset in range(min(up, len(out))):  # le prime `up` uscite aprono ognuna una fase
            k = first_out + offset
            count = len(range(k, end, up))
            start = k * down // up + 1 - half - self.base  # inizio finestra nel buffer
            picked = windows[start : start + (count - 1) * down + 1 : down]
            out[k - first_out :: up] = picked @ self.weights[k % up]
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

    def blocks(self, source: Path, rate: int, channels: int) -> Iterator[np.ndarray]:
        for (out,) in self.multi_blocks(source, (rate,), channels):
            yield out

    def multi_blocks(
        self, source: Path, rates: Sequence[int], channels: int
    ) -> Iterator[tuple[np.ndarray, ...]]:
        """Una sola lettura del file, ricampionata a ogni frequenza di `rates`: per ogni blocco
        letto una tupla con le uscite, nello stesso ordine. Ogni ricampionatore riceve gli stessi
        blocchi che riceverebbe da una lettura sua, quindi il risultato è identico."""
        import soundfile

        empty = [True] * len(rates)
        try:
            with soundfile.SoundFile(source) as reader:
                resamplers = [_StreamResampler(reader.samplerate, rate, channels) for rate in rates]
                for block in reader.blocks(blocksize=BLOCK_FRAMES, dtype="float32", always_2d=True):
                    mixed = _remix(block, channels)
                    outs = tuple(resampler.push(mixed) for resampler in resamplers)
                    empty = [e and len(out) == 0 for e, out in zip(empty, outs, strict=True)]
                    yield outs
                outs = tuple(resampler.finish() for resampler in resamplers)
                empty = [e and len(out) == 0 for e, out in zip(empty, outs, strict=True)]
                yield outs
        except (ValueError, soundfile.SoundFileError, OSError) as exc:
            raise ConversionError(f"{source.name}: {exc}") from exc
        if any(empty):
            raise ConversionError(f"{source.name}: file vuoto")

    def to_wav(self, source: Path, target: Path, rate: int, channels: int) -> None:
        import soundfile

        stream = self.blocks(source, rate, channels)
        try:
            first = next(stream)  # apre l'origine prima di creare il WAV: un errore non lo lascia
            with soundfile.SoundFile(
                target, "w", samplerate=rate, channels=channels, subtype="PCM_16", format="WAV"
            ) as writer:
                _write_float(writer, first)
                for block in stream:
                    _write_float(writer, block)
        except (ValueError, soundfile.SoundFileError, OSError) as exc:
            raise ConversionError(f"{source.name}: {exc}") from exc


def to_pcm16(data: np.ndarray) -> np.ndarray:
    """`data` (float32, -1..1) come PCM a 16 bit, con arrotondamento e senza wrap."""
    return np.clip(np.rint(data * 32768), -32768, 32767).astype("<i2")


def _write_float(writer: Any, data: np.ndarray) -> None:
    if len(data):
        writer.write(to_pcm16(data))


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


# --- Media Foundation (Windows) ---------------------------------------------------------------
# Il flusso è quello del tutorial Microsoft «Decoding Audio»:
#   https://learn.microsoft.com/en-us/windows/win32/medfound/tutorial--decoding-audio
# MFStartup, MFCreateSourceReaderFromURL, si deseleziona ogni stream e si seleziona il primo audio,
# SetCurrentMediaType con PCM, ReadSample in ciclo fino a MF_SOURCE_READERF_ENDOFSTREAM, MFShutdown.
# Firme e ordine dei metodi (la vtable di COM è l'ordine di dichiarazione, IUnknown per primo):
#   le pagine «nn-mfreadwrite-imfsourcereader», «nn-mfobjects-imfsample», «...-imfmediabuffer»,
#   «...-imfmediatype» sotto learn.microsoft.com/en-us/windows/win32/api/ (confrontate con
#   mfreadwrite.h e mfobjects.h del Windows SDK).
#   IMFSample e IMFMediaType ereditano i 30 metodi di IMFAttributes (indici 3-32): i metodi propri
#   di IMFSample partono dal 33 (ConvertToContiguousBuffer è il 41); di IMFMediaType si usano solo
#   quelli di IMFAttributes (GetUINT32 7, SetUINT32 21, SetGUID 24).
# GUID: learn.microsoft.com/en-us/windows/win32/medfound/media-type-attributes e
# audio-subtype-guids; codici d'errore: media-foundation-error-codes (mferror.h).
#
# PCM a 16 bit, non float: è il tipo del tutorial, quello che il decoder AAC di Windows produce di
# suo, e l'uscita è comunque a 16 bit. Il Source Reader lascia frequenza e canali del file (si
# leggono con GetCurrentMediaType); li portano ai valori chiesti `_remix` e `_StreamResampler`, gli
# stessi degli altri decodificatori.

_MF_VERSION = 0x00020070  # (MF_SDK_VERSION 0x2 << 16) | MF_API_VERSION 0x0070, mfapi.h
_MFSTARTUP_FULL = 0
_COINIT_MULTITHREADED = 0
_S_OK, _S_FALSE = 0, 1
_RPC_E_CHANGED_MODE = -2147417850  # 0x80010106: COM è già avviato nel thread, in un altro modo
_FIRST_AUDIO_STREAM = 0xFFFFFFFD  # MF_SOURCE_READER_FIRST_AUDIO_STREAM
_ALL_STREAMS = 0xFFFFFFFE  # MF_SOURCE_READER_ALL_STREAMS
_READERF_ERROR = 0x1
_READERF_ENDOFSTREAM = 0x2
_READERF_CURRENTMEDIATYPECHANGED = 0x20
_PCM_BITS = 16
_MF_E_INVALIDSTREAMNUMBER = 0xC00D36B3
# i codici con cui Windows dice che non sa leggere il tipo di file o che manca il codec: sulle
# edizioni N di Windows è l'assenza del Media Feature Pack
_MISSING_CODEC_HRESULTS = frozenset(
    {
        0xC00D36C4,  # MF_E_UNSUPPORTED_BYTESTREAM_TYPE
        0xC00D5212,  # MF_E_TOPO_CODEC_NOT_FOUND
        0xC00D36B4,  # MF_E_INVALIDMEDIATYPE
    }
)
MEDIA_FEATURE_PACK_HINT = (
    "installa il Media Feature Pack di Windows (Impostazioni > App > Funzionalità facoltative)"
)

# indici nella vtable (IUnknown: QueryInterface 0, AddRef 1, Release 2)
_RELEASE = 2
_ATTR_GET_UINT32, _ATTR_SET_UINT32, _ATTR_SET_GUID = 7, 21, 24  # IMFAttributes, via IMFMediaType
_BUFFER_LOCK, _BUFFER_UNLOCK = 3, 4  # IMFMediaBuffer
_SAMPLE_CONVERT_TO_CONTIGUOUS_BUFFER = 41  # IMFSample
_READER_SET_STREAM_SELECTION = 4  # IMFSourceReader
_READER_GET_CURRENT_MEDIA_TYPE = 6
_READER_SET_CURRENT_MEDIA_TYPE = 7
_READER_READ_SAMPLE = 9

_HRESULT = ctypes.c_int32
_U32 = ctypes.c_uint32
_VOID_P = ctypes.c_void_p
_OUT_P = ctypes.POINTER(ctypes.c_void_p)


def _guid(text: str) -> Any:
    """Un GUID come lo vuole Windows (16 byte, i primi tre campi little-endian)."""
    return (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


_MF_MT_MAJOR_TYPE = _guid("48eba18e-f8c9-4687-bf11-0a74c9f96a8f")
_MF_MT_SUBTYPE = _guid("f7e34c9a-42e8-4714-b74b-cb29d72c35e5")
_MF_MT_AUDIO_NUM_CHANNELS = _guid("37e48bf5-645e-4c5b-89de-ada9e29b696a")
_MF_MT_AUDIO_SAMPLES_PER_SECOND = _guid("5faeeae7-0290-4c31-9e8a-c534f68d9dba")
_MF_MT_AUDIO_BITS_PER_SAMPLE = _guid("f2deb57f-40fa-4764-aa33-ed4f2d1ff669")
_MFMEDIATYPE_AUDIO = _guid("73647561-0000-0010-8000-00aa00389b71")
_MFAUDIOFORMAT_PCM = _guid("00000001-0000-0010-8000-00aa00389b71")


class _MediaFoundationError(RuntimeError):
    """Una chiamata a Media Foundation è fallita (`hresult` negativo) o il flusso non va bene."""

    def __init__(self, what: str, hresult: int | None = None) -> None:
        self.hresult = None if hresult is None else hresult & 0xFFFFFFFF
        super().__init__(what if hresult is None else f"{what}: errore 0x{self.hresult:08X}")


def _check(hresult: int, what: str) -> None:
    if hresult < 0:
        raise _MediaFoundationError(what, hresult)


def _method(pointer: int, index: int, restype: Any, *argtypes: Any) -> Callable[..., int]:
    """Il metodo `index` dell'oggetto COM `pointer`: il suo primo campo punta alla vtable."""
    vtable = _VOID_P.from_address(pointer).value or 0
    function = _VOID_P.from_address(vtable + index * ctypes.sizeof(_VOID_P)).value
    prototype = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)  # stdcall su Windows
    return prototype(restype, _VOID_P, *argtypes)(function)


class _ComObject:
    """Un'interfaccia COM che si possiede: `release` la rilascia."""

    def __init__(self, pointer: int | None, what: str) -> None:
        if not pointer:
            raise _MediaFoundationError(f"{what}: nessun oggetto restituito")
        self.pointer = pointer

    def call(self, index: int, what: str, argtypes: tuple[Any, ...], *args: Any) -> None:
        _check(_method(self.pointer, index, _HRESULT, *argtypes)(self.pointer, *args), what)

    def uint32(self, key: Any, what: str) -> int:
        value = _U32()
        pointer = ctypes.pointer(value)
        self.call(_ATTR_GET_UINT32, what, (_VOID_P, ctypes.POINTER(_U32)), key, pointer)
        return value.value

    def release(self) -> None:
        _method(self.pointer, _RELEASE, ctypes.c_ulong)(self.pointer)


def _load_libraries() -> Any:
    """Le DLL di Windows che servono: un oggetto con `mfplat`, `mfreadwrite` e `ole32`."""
    loader = getattr(ctypes, "WinDLL", None)
    if loader is None:
        raise OSError("Media Foundation esiste solo su Windows")
    return SimpleNamespace(
        mfplat=loader("mfplat.dll"),
        mfreadwrite=loader("mfreadwrite.dll"),
        ole32=loader("ole32.dll"),
    )


def _bind(function: Any, *argtypes: Any, restype: Any = _HRESULT) -> Any:
    function.restype = restype
    function.argtypes = argtypes
    return function


@contextmanager
def _media_foundation(libraries: Any) -> Iterator[None]:
    """COM e Media Foundation avviati per la durata del blocco e chiusi sempre, anche in errore."""
    ole32, mfplat = libraries.ole32, libraries.mfplat
    co_initialize = _bind(ole32.CoInitializeEx, _VOID_P, _U32)
    co_uninitialize = _bind(ole32.CoUninitialize, restype=None)
    startup = _bind(mfplat.MFStartup, _U32, _U32)
    shutdown = _bind(mfplat.MFShutdown)
    status = co_initialize(None, _COINIT_MULTITHREADED)
    if status < 0 and status != _RPC_E_CHANGED_MODE:
        raise _MediaFoundationError("CoInitializeEx", status)
    # a un thread che ha già COM in un altro modo basta così; CoUninitialize solo se l'ha avviato
    started_com = status in (_S_OK, _S_FALSE)
    try:
        _check(startup(_MF_VERSION, _MFSTARTUP_FULL), "MFStartup")
        try:
            yield
        finally:
            shutdown()
    finally:
        if started_com:
            co_uninitialize()


def _new_object(create: Callable[[Any], int], what: str) -> _ComObject:
    out = _VOID_P()
    _check(create(ctypes.pointer(out)), what)
    return _ComObject(out.value, what)


class _PcmStream:
    """Il primo audio di un file, letto da un Source Reader come PCM a 16 bit."""

    def __init__(self, reader: _ComObject) -> None:
        self.reader = reader
        self.rate, self.channels = self._format()

    def _format(self) -> tuple[int, int]:
        out = _VOID_P()
        self.reader.call(
            _READER_GET_CURRENT_MEDIA_TYPE,
            "GetCurrentMediaType",
            (_U32, _OUT_P),
            _FIRST_AUDIO_STREAM,
            ctypes.pointer(out),
        )
        current = _ComObject(out.value, "GetCurrentMediaType")
        try:
            channels = current.uint32(_MF_MT_AUDIO_NUM_CHANNELS, "numero di canali")
            rate = current.uint32(_MF_MT_AUDIO_SAMPLES_PER_SECOND, "frequenza")
            bits = current.uint32(_MF_MT_AUDIO_BITS_PER_SAMPLE, "bit per campione")
        finally:
            current.release()
        if bits != _PCM_BITS or channels < 1 or rate < 1:
            raise _MediaFoundationError(f"formato PCM inatteso ({channels} canali, {bits} bit)")
        return rate, channels

    def blocks(self) -> Iterator[np.ndarray]:
        """Blocchi float32 (frame, canali) alla frequenza e coi canali del file, fino alla fine."""
        while True:
            sample, flags = _VOID_P(), _U32()
            self.reader.call(
                _READER_READ_SAMPLE,
                "ReadSample",
                (_U32, _U32, _VOID_P, ctypes.POINTER(_U32), _VOID_P, _OUT_P),
                _FIRST_AUDIO_STREAM,
                0,
                None,
                ctypes.pointer(flags),
                None,
                ctypes.pointer(sample),
            )
            held = _ComObject(sample.value, "ReadSample") if sample.value else None
            block = None
            try:
                if flags.value & _READERF_ERROR:
                    raise _MediaFoundationError("errore di lettura del flusso")
                if flags.value & _READERF_CURRENTMEDIATYPECHANGED and self._format() != (
                    self.rate,
                    self.channels,
                ):
                    raise _MediaFoundationError("il formato audio cambia a metà file")
                if held is not None:  # senza campione (un vuoto nel flusso) si passa oltre
                    block = self._copy(held)
            finally:
                if held is not None:
                    held.release()
            if block is not None and len(block):
                yield block
            if flags.value & _READERF_ENDOFSTREAM:
                return

    def _copy(self, sample: _ComObject) -> np.ndarray:
        out = _VOID_P()
        sample.call(
            _SAMPLE_CONVERT_TO_CONTIGUOUS_BUFFER,
            "ConvertToContiguousBuffer",
            (_OUT_P,),
            ctypes.pointer(out),
        )
        buffer = _ComObject(out.value, "ConvertToContiguousBuffer")
        try:
            data, maximum, length = _VOID_P(), _U32(), _U32()
            buffer.call(
                _BUFFER_LOCK,
                "Lock",
                (_OUT_P, ctypes.POINTER(_U32), ctypes.POINTER(_U32)),
                ctypes.pointer(data),
                ctypes.pointer(maximum),
                ctypes.pointer(length),
            )
            try:
                raw = ctypes.string_at(data.value, length.value) if data.value else b""
            finally:
                buffer.call(_BUFFER_UNLOCK, "Unlock", ())
        finally:
            buffer.release()
        frames = len(raw) // (2 * self.channels)  # un frame spezzato in fondo non esiste
        pcm = np.frombuffer(raw, dtype="<i2", count=frames * self.channels)
        return pcm.reshape(frames, self.channels).astype(np.float32) * np.float32(1 / 32768)


def _select_first_audio_stream(reader: _ComObject) -> None:
    """Deseleziona ogni stream e tiene solo il primo audio (come nel tutorial Microsoft)."""
    select = (_U32, ctypes.c_int)
    reader.call(_READER_SET_STREAM_SELECTION, "SetStreamSelection", select, _ALL_STREAMS, 0)
    try:
        reader.call(
            _READER_SET_STREAM_SELECTION, "SetStreamSelection", select, _FIRST_AUDIO_STREAM, 1
        )
    except _MediaFoundationError as exc:
        if exc.hresult != _MF_E_INVALIDSTREAMNUMBER:
            raise
        raise _MediaFoundationError("nessuna traccia audio") from exc


def _request_pcm(reader: _ComObject, create_type: Callable[[Any], int]) -> None:
    """Chiede al lettore audio PCM a 16 bit: Windows mette il decoder (AAC) davanti."""
    wanted = _new_object(create_type, "MFCreateMediaType")
    try:
        guid = (_VOID_P, _VOID_P)
        wanted.call(_ATTR_SET_GUID, "SetGUID", guid, _MF_MT_MAJOR_TYPE, _MFMEDIATYPE_AUDIO)
        wanted.call(_ATTR_SET_GUID, "SetGUID", guid, _MF_MT_SUBTYPE, _MFAUDIOFORMAT_PCM)
        wanted.call(
            _ATTR_SET_UINT32,
            "SetUINT32",
            (_VOID_P, _U32),
            _MF_MT_AUDIO_BITS_PER_SAMPLE,
            _PCM_BITS,
        )
        reader.call(
            _READER_SET_CURRENT_MEDIA_TYPE,
            "SetCurrentMediaType",
            (_U32, _VOID_P, _VOID_P),
            _FIRST_AUDIO_STREAM,
            None,
            wanted.pointer,
        )
    finally:
        wanted.release()


@contextmanager
def _open_pcm(libraries: Any, source: Path) -> Iterator[_PcmStream]:
    """Il primo audio di `source` come PCM a 16 bit; Media Foundation si chiude all'uscita."""
    create_reader = _bind(
        libraries.mfreadwrite.MFCreateSourceReaderFromURL, ctypes.c_wchar_p, _VOID_P, _OUT_P
    )
    create_type = _bind(libraries.mfplat.MFCreateMediaType, _OUT_P)
    with _media_foundation(libraries):
        reader = _new_object(
            lambda out: create_reader(str(source), None, out), "MFCreateSourceReaderFromURL"
        )
        try:
            _select_first_audio_stream(reader)
            _request_pcm(reader, create_type)
            yield _PcmStream(reader)
        finally:
            reader.release()


class MediaFoundationDecoder:
    """Media Foundation, il decodificatore di Windows, per M4A e AAC; solo su Windows.

    Sostituisce PyAV (e il suo FFmpeg con componenti GPL) nell'app a codice chiuso. Sulle edizioni N
    di Windows manca finché non si installa il Media Feature Pack.
    """

    extensions = frozenset({".m4a", ".aac"})

    def __init__(self, libraries: Any) -> None:
        self.libraries = libraries

    @classmethod
    def create(cls) -> MediaFoundationDecoder | None:
        """None se le DLL mancano o MFStartup fallisce (edizioni N senza Media Feature Pack)."""
        try:
            libraries = _load_libraries()
            with _media_foundation(libraries):
                pass
        except (OSError, AttributeError, _MediaFoundationError):
            return None
        return cls(libraries)

    def to_wav(self, source: Path, target: Path, rate: int, channels: int) -> None:
        import soundfile

        written = 0
        try:
            with _open_pcm(self.libraries, source) as stream:
                resampler = _StreamResampler(stream.rate, rate, channels)
                with soundfile.SoundFile(
                    target, "w", samplerate=rate, channels=channels, subtype="PCM_16", format="WAV"
                ) as writer:
                    for block in stream.blocks():
                        out = resampler.push(_remix(block, channels))
                        _write_float(writer, out)
                        written += len(out)
                    out = resampler.finish()
                    _write_float(writer, out)
                    written += len(out)
        except _MediaFoundationError as exc:
            if exc.hresult in _MISSING_CODEC_HRESULTS:
                reason = (
                    "Windows non riesce a leggere il file; "
                    f"se è un M4A o AAC valido, {MEDIA_FEATURE_PACK_HINT}"
                )
            else:
                reason = f"Media Foundation: {exc}"
            raise ConversionError(f"{source.name}: {reason}") from exc
        except (soundfile.SoundFileError, OSError, ValueError) as exc:
            raise ConversionError(f"{source.name}: {exc}") from exc
        if written == 0:
            raise ConversionError(f"{source.name}: file vuoto")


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
            raise ConversionError(f"{source.name}: {_unsupported_reason(source)}")
        return decoder.to_wav(source, target, rate, channels)


def _unsupported_reason(source: Path) -> str:
    reason = "formato non supportato su questo sistema"
    if sys.platform == "win32" and source.suffix.lower() in MediaFoundationDecoder.extensions:
        # su Windows M4A e AAC mancano solo senza Media Foundation (edizioni N)
        reason += f"; per leggere M4A e AAC {MEDIA_FEATURE_PACK_HINT}"
    return reason


def block_decoder(decoder: Decoder, source: Path) -> BlockDecoder | None:
    """Il decodificatore che dà `source` in memoria a blocchi, o None se passa solo dal WAV."""
    chosen = decoder.pick(source) if isinstance(decoder, RoutingDecoder) else decoder
    return chosen if chosen is not None and hasattr(chosen, "blocks") else None


def _factories(platform: str) -> list[Callable[[], FormatDecoder | None]]:
    """L'UNICO punto dove si registrano i decodificatori, per sistema e in ordine di preferenza.

    Ognuno è una funzione che restituisce il decodificatore, o None se qui non è utilizzabile.
    """
    if platform == "darwin":
        return [AfconvertDecoder.create]
    if platform == "win32":
        return [SoundfileDecoder.create, MediaFoundationDecoder.create]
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
    # su Windows sempre il router, anche col solo soundfile: un M4A senza Media Foundation
    # (edizioni N) riceve l'errore che dice di installare il Media Feature Pack
    if len(decoders) == 1 and sys.platform != "win32":
        return decoders[0]
    return RoutingDecoder(decoders)
