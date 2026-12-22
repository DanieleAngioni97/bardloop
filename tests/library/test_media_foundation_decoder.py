"""MediaFoundationDecoder: M4A e AAC su Windows con il decoder di sistema (Media Foundation).

Il codice COM gira solo su Windows, ma quasi tutto si prova ovunque: le DLL sono sostituite da
funzioni Python (il confine) e gli oggetti COM da vere vtable ctypes con callback Python, così
anche gli indici dei metodi e i parametri di uscita lavorano come con la DLL vera. Chiamano la
convenzione `cdecl` invece di `stdcall`: su x64 sono la stessa cosa.
L'ultimo test decodifica un M4A vero e gira solo su Windows (CI).
"""

from __future__ import annotations

import ctypes
import sys
import uuid
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
import soundfile

from lettore.library import decode
from lettore.library.decode import ConversionError, MediaFoundationDecoder, RoutingDecoder
from tests.library import m4a_tone

# --- i GUID e le costanti della documentazione Microsoft (mfapi.h, mfreadwrite.h, mferror.h) ---

MAJOR_TYPE = uuid.UUID("48eba18e-f8c9-4687-bf11-0a74c9f96a8f").bytes_le
SUBTYPE = uuid.UUID("f7e34c9a-42e8-4714-b74b-cb29d72c35e5").bytes_le
AUDIO = uuid.UUID("73647561-0000-0010-8000-00aa00389b71").bytes_le
PCM = uuid.UUID("00000001-0000-0010-8000-00aa00389b71").bytes_le
CHANNELS = uuid.UUID("37e48bf5-645e-4c5b-89de-ada9e29b696a").bytes_le
SAMPLE_RATE = uuid.UUID("5faeeae7-0290-4c31-9e8a-c534f68d9dba").bytes_le
BITS = uuid.UUID("f2deb57f-40fa-4764-aa33-ed4f2d1ff669").bytes_le

FIRST_AUDIO_STREAM = 0xFFFFFFFD
ALL_STREAMS = 0xFFFFFFFE
FLAG_ERROR, FLAG_END, FLAG_TYPE_CHANGED, FLAG_TICK = 0x1, 0x2, 0x20, 0x100
MF_E_UNSUPPORTED_BYTESTREAM_TYPE = -1072875836  # 0xC00D36C4
MF_E_INVALIDSTREAMNUMBER = -1072875853  # 0xC00D36B3
E_FAIL = -2147467259  # 0x80004005
RPC_E_CHANGED_MODE = -2147417850  # 0x80010106

c_u32, c_p, c_pp = ctypes.c_uint32, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)


def guid_at(address: int | None) -> bytes:
    return ctypes.string_at(address, 16)


# --- oggetti COM finti: una vera vtable, con i metodi che il decoder usa agli indici veri -----


class ComObject:
    """Un puntatore a interfaccia COM: la memoria punta a una tabella di funzioni."""

    def __init__(self, methods: dict[int, tuple[tuple[Any, ...], Callable[..., int]]]) -> None:
        self.released = 0
        self._callbacks: list[Any] = []
        table = (ctypes.c_void_p * 64)()
        everything = {2: ((), self._release), **methods}
        for index, (argtypes, function) in everything.items():
            result = ctypes.c_ulong if index == 2 else ctypes.c_int32
            callback = ctypes.CFUNCTYPE(result, c_p, *argtypes)(function)
            self._callbacks.append(callback)
            table[index] = ctypes.cast(callback, c_p).value
        self._table = table
        self._object = (c_p * 1)(ctypes.addressof(table))
        self.address = ctypes.addressof(self._object)

    def _release(self, _this: int) -> int:
        self.released += 1
        return 0


class FakeMediaType(ComObject):
    """IMFMediaType: GetUINT32 (7), SetUINT32 (21), SetGUID (24)."""

    def __init__(self, values: dict[bytes, Any] | None = None) -> None:
        self.values: dict[bytes, Any] = dict(values or {})
        super().__init__(
            {
                7: ((c_p, ctypes.POINTER(c_u32)), self._get_uint32),
                21: ((c_p, c_u32), self._set_uint32),
                24: ((c_p, c_p), self._set_guid),
            }
        )

    def _get_uint32(self, _this: int, key: int, out: Any) -> int:
        value = self.values.get(guid_at(key))
        if value is None:
            return E_FAIL
        out[0] = value
        return 0

    def _set_uint32(self, _this: int, key: int, value: int) -> int:
        self.values[guid_at(key)] = value
        return 0

    def _set_guid(self, _this: int, key: int, value: int) -> int:
        self.values[guid_at(key)] = guid_at(value)
        return 0


class FakeBuffer(ComObject):
    """IMFMediaBuffer: Lock (3), Unlock (4)."""

    def __init__(self, data: bytes) -> None:
        self.raw = ctypes.create_string_buffer(data, max(len(data), 1))
        self.length = len(data)
        self.locks = 0
        self.unlocks = 0
        super().__init__(
            {
                3: ((c_pp, ctypes.POINTER(c_u32), ctypes.POINTER(c_u32)), self._lock),
                4: ((), self._unlock),
            }
        )

    def _lock(self, _this: int, data: Any, maximum: Any, current: Any) -> int:
        self.locks += 1
        data[0] = ctypes.addressof(self.raw)
        maximum[0] = current[0] = self.length
        return 0

    def _unlock(self, _this: int) -> int:
        self.unlocks += 1
        return 0


class FakeSample(ComObject):
    """IMFSample: ConvertToContiguousBuffer (41)."""

    def __init__(self, data: bytes) -> None:
        self.buffer = FakeBuffer(data)
        super().__init__({41: ((c_pp,), self._contiguous)})

    def _contiguous(self, _this: int, out: Any) -> int:
        out[0] = self.buffer.address
        return 0


class FakeReader(ComObject):
    """IMFSourceReader: SetStreamSelection (4), GetCurrentMediaType (6),
    SetCurrentMediaType (7), ReadSample (9). `script` è ciò che ReadSample restituisce."""

    def __init__(
        self,
        script: list[tuple[Any, ...]],
        rate: int = 48000,
        channels: int = 2,
        no_audio_stream: bool = False,
    ) -> None:
        self.script = list(script)
        self.rate, self.channels = rate, channels
        self.no_audio_stream = no_audio_stream
        self.selections: list[tuple[int, bool]] = []
        self.requested: FakeMediaType | None = None
        self.samples: list[FakeSample] = []
        self.types: list[FakeMediaType] = []
        self.reads = 0
        super().__init__(
            {
                4: ((c_u32, ctypes.c_int), self._select),
                6: ((c_u32, c_pp), self._current_type),
                7: ((c_u32, c_p, c_p), self._set_type),
                9: ((c_u32, c_u32, c_p, ctypes.POINTER(c_u32), c_p, c_pp), self._read),
            }
        )

    def _select(self, _this: int, index: int, selected: int) -> int:
        self.selections.append((index, bool(selected)))
        if index == FIRST_AUDIO_STREAM and selected and self.no_audio_stream:
            return MF_E_INVALIDSTREAMNUMBER
        return 0

    def _set_type(self, _this: int, index: int, _reserved: int, media_type: int) -> int:
        assert index == FIRST_AUDIO_STREAM
        self.requested = next(t for t in self.types if t.address == media_type)
        return 0

    def _current_type(self, _this: int, index: int, out: Any) -> int:
        assert index == FIRST_AUDIO_STREAM
        current = FakeMediaType(
            {CHANNELS: self.channels, SAMPLE_RATE: self.rate, BITS: 16, SUBTYPE: PCM}
        )
        self.types.append(current)
        out[0] = current.address
        return 0

    def _read(
        self,
        _this: int,
        index: int,
        control: int,
        actual: int | None,
        flags: Any,
        timestamp: int | None,
        sample: Any,
    ) -> int:
        assert index == FIRST_AUDIO_STREAM and control == 0
        self.reads += 1
        event = self.script.pop(0) if self.script else ("end",)
        kind = event[0]
        sample[0] = None
        if kind == "data":
            flags[0] = 0
            made = FakeSample(event[1])
            self.samples.append(made)
            sample[0] = made.address
        elif kind == "gap":
            flags[0] = FLAG_TICK
        elif kind == "end":
            flags[0] = FLAG_END
        elif kind == "error":
            flags[0] = FLAG_ERROR
        elif kind == "type-changed":
            self.rate, self.channels = event[1], event[2]
            flags[0] = FLAG_TYPE_CHANGED
        elif kind == "fail":
            return event[1]
        return 0


class FakeSystem:
    """Le tre DLL (mfplat, mfreadwrite, ole32) come funzioni Python che annotano le chiamate."""

    def __init__(
        self,
        reader: FakeReader,
        startup: int = 0,
        open_result: int = 0,
        com_init: int = 0,
    ) -> None:
        self.reader = reader
        self.startup_result = startup
        self.open_result = open_result
        self.com_init_result = com_init
        self.events: list[Any] = []
        self.created_types: list[FakeMediaType] = []
        self.opened: list[str] = []

        def mf_startup(version: int, flags: int) -> int:
            self.events.append(("MFStartup", version, flags))
            return self.startup_result

        def mf_shutdown() -> int:
            self.events.append("MFShutdown")
            return 0

        def mf_create_media_type(out: Any) -> int:
            made = FakeMediaType()
            self.created_types.append(made)
            reader.types.append(made)
            out[0] = made.address
            return 0

        def mf_create_reader(url: str, attributes: Any, out: Any) -> int:
            self.events.append("MFCreateSourceReaderFromURL")
            self.opened.append(url)
            if self.open_result < 0:
                return self.open_result
            out[0] = reader.address
            return 0

        def co_initialize(reserved: Any, mode: int) -> int:
            self.events.append(("CoInitializeEx", mode))
            return self.com_init_result

        def co_uninitialize() -> None:
            self.events.append("CoUninitialize")

        self.libraries = SimpleNamespace(
            mfplat=SimpleNamespace(
                MFStartup=mf_startup,
                MFShutdown=mf_shutdown,
                MFCreateMediaType=mf_create_media_type,
            ),
            mfreadwrite=SimpleNamespace(MFCreateSourceReaderFromURL=mf_create_reader),
            ole32=SimpleNamespace(CoInitializeEx=co_initialize, CoUninitialize=co_uninitialize),
        )

    def names(self) -> list[str]:
        return [e if isinstance(e, str) else e[0] for e in self.events]


def pcm16(frames: np.ndarray) -> bytes:
    """Frame (n, canali) int16 come i byte che Media Foundation restituisce."""
    return np.ascontiguousarray(frames, dtype="<i2").tobytes()


@pytest.fixture
def install(monkeypatch: pytest.MonkeyPatch) -> Callable[[FakeSystem], None]:
    def put(system: FakeSystem) -> None:
        monkeypatch.setattr(decode, "_load_libraries", lambda: system.libraries)

    return put


def run(system: FakeSystem, tmp_path: Path, rate: int = 48000, channels: int = 2) -> Path:
    decoder = MediaFoundationDecoder.create()
    assert decoder is not None
    target = tmp_path / "out.wav"
    decoder.to_wav(tmp_path / "brano.m4a", target, rate, channels)
    return target


def stereo_ramp(frames: int, start: int = 0) -> np.ndarray:
    left = np.arange(start, start + frames, dtype=np.int16)
    return np.stack([left, -left], axis=1)


# --- create(): quando il decoder non c'è -----------------------------------------------------


def test_create_without_media_foundation_dlls_returns_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def missing() -> Any:
        raise OSError("mfplat.dll non trovata")

    monkeypatch.setattr(decode, "_load_libraries", missing)

    assert MediaFoundationDecoder.create() is None


def test_create_when_mfstartup_fails_returns_none_without_shutdown(
    install: Callable[[FakeSystem], None],
) -> None:
    system = FakeSystem(FakeReader([]), startup=E_FAIL)
    install(system)

    assert MediaFoundationDecoder.create() is None
    assert "MFShutdown" not in system.names()


def test_create_probes_media_foundation_and_closes_it_again(
    install: Callable[[FakeSystem], None],
) -> None:
    system = FakeSystem(FakeReader([]))
    install(system)

    decoder = MediaFoundationDecoder.create()

    assert isinstance(decoder, MediaFoundationDecoder)
    names = system.names()
    assert names.count("MFStartup") == names.count("MFShutdown") == 1
    assert names.index("MFStartup") < names.index("MFShutdown")


def test_create_on_a_system_without_the_windows_apis_returns_none() -> None:
    if sys.platform == "win32":
        pytest.skip("qui le DLL ci sono")
    assert MediaFoundationDecoder.create() is None


# --- to_wav ------------------------------------------------------------------------------------


def test_to_wav_reads_until_end_of_stream_and_writes_every_frame(
    install: Callable[[FakeSystem], None], tmp_path: Path
) -> None:
    first, second = stereo_ramp(1000), stereo_ramp(500, start=1000)
    reader = FakeReader([("data", pcm16(first)), ("data", pcm16(second)), ("end",)])
    system = FakeSystem(reader)
    install(system)

    target = run(system, tmp_path)

    data, rate = soundfile.read(target, dtype="int16", always_2d=True)
    assert rate == 48000
    assert data.shape == (1500, 2)
    assert np.array_equal(data, np.concatenate([first, second]))
    assert reader.reads == 3  # due campioni e la fine: non si legge oltre
    assert system.opened == [str(tmp_path / "brano.m4a")]


def test_to_wav_keeps_only_the_first_audio_stream_as_16_bit_pcm(
    install: Callable[[FakeSystem], None], tmp_path: Path
) -> None:
    reader = FakeReader([("data", pcm16(stereo_ramp(10))), ("end",)])
    system = FakeSystem(reader)
    install(system)

    run(system, tmp_path)

    assert reader.selections == [(ALL_STREAMS, False), (FIRST_AUDIO_STREAM, True)]
    assert reader.requested is not None
    assert reader.requested.values == {MAJOR_TYPE: AUDIO, SUBTYPE: PCM, BITS: 16}


@pytest.mark.parametrize(
    ("native_rate", "native_channels", "rate", "channels"),
    [(44100, 2, 48000, 2), (48000, 2, 48000, 1), (48000, 1, 48000, 2), (22050, 1, 44100, 2)],
)
def test_to_wav_gives_the_requested_rate_and_channels(
    install: Callable[[FakeSystem], None],
    tmp_path: Path,
    native_rate: int,
    native_channels: int,
    rate: int,
    channels: int,
) -> None:
    seconds = 0.5
    t = np.arange(int(native_rate * seconds)) / native_rate
    tone = (0.5 * 32767 * np.sin(2 * np.pi * 440 * t)).astype(np.int16)
    frames = np.tile(tone[:, None], (1, native_channels))
    chunks = [("data", pcm16(frames[i : i + 4096])) for i in range(0, len(frames), 4096)]
    reader = FakeReader([*chunks, ("end",)], rate=native_rate, channels=native_channels)
    system = FakeSystem(reader)
    install(system)

    target = run(system, tmp_path, rate, channels)

    info = soundfile.info(target)
    assert (info.samplerate, info.channels, info.subtype) == (rate, channels, "PCM_16")
    assert info.duration == pytest.approx(seconds, abs=0.01)
    data, _ = soundfile.read(target, always_2d=True)
    peak_hz = np.argmax(np.abs(np.fft.rfft(data[:, 0]))) * rate / len(data)
    assert peak_hz == pytest.approx(440, abs=5)


def test_to_wav_skips_reads_that_return_no_sample(
    install: Callable[[FakeSystem], None], tmp_path: Path
) -> None:
    block = stereo_ramp(100)
    reader = FakeReader([("gap",), ("data", pcm16(block)), ("gap",), ("end",)])
    system = FakeSystem(reader)
    install(system)

    target = run(system, tmp_path)

    data, _ = soundfile.read(target, dtype="int16", always_2d=True)
    assert np.array_equal(data, block)


def test_to_wav_releases_every_com_object_and_unlocks_every_buffer(
    install: Callable[[FakeSystem], None], tmp_path: Path
) -> None:
    reader = FakeReader(
        [("data", pcm16(stereo_ramp(50))), ("data", pcm16(stereo_ramp(50))), ("end",)]
    )
    system = FakeSystem(reader)
    install(system)

    run(system, tmp_path)

    assert reader.released == 1
    assert len(reader.samples) == 2
    for sample in reader.samples:
        assert sample.released == 1
        assert sample.buffer.released == 1
        assert sample.buffer.locks == sample.buffer.unlocks == 1
    assert len(system.created_types) == 1
    # sia il tipo chiesto (MFCreateMediaType) sia quello letto (GetCurrentMediaType)
    assert len(reader.types) == 2 and all(t.released == 1 for t in reader.types)


def test_to_wav_pairs_startup_and_shutdown_in_order(
    install: Callable[[FakeSystem], None], tmp_path: Path
) -> None:
    system = FakeSystem(FakeReader([("data", pcm16(stereo_ramp(10))), ("end",)]))
    install(system)

    run(system, tmp_path)

    names = system.names()
    assert names[-2:] == ["MFShutdown", "CoUninitialize"]
    assert names.index("MFStartup") < names.index("MFCreateSourceReaderFromURL")
    assert system.events[names.index("MFStartup")] == ("MFStartup", 0x00020070, 0)


def test_to_wav_is_fine_when_com_was_already_started_in_another_mode(
    install: Callable[[FakeSystem], None], tmp_path: Path
) -> None:
    """Se il thread ha già COM in un altro modo, non è un errore e non lo si chiude."""
    system = FakeSystem(
        FakeReader([("data", pcm16(stereo_ramp(10))), ("end",)]), com_init=RPC_E_CHANGED_MODE
    )
    install(system)

    run(system, tmp_path)

    assert "CoUninitialize" not in system.names()
    assert system.names()[-1] == "MFShutdown"


# --- errori: Media Foundation si chiude sempre -----------------------------------------------


def test_a_failing_read_raises_conversion_error_and_still_shuts_down(
    install: Callable[[FakeSystem], None], tmp_path: Path
) -> None:
    reader = FakeReader([("data", pcm16(stereo_ramp(50))), ("fail", E_FAIL)])
    system = FakeSystem(reader)
    install(system)

    with pytest.raises(ConversionError, match=r"brano\.m4a"):
        run(system, tmp_path)

    assert system.names()[-2:] == ["MFShutdown", "CoUninitialize"]
    assert reader.released == 1
    assert all(s.released == 1 and s.buffer.unlocks == 1 for s in reader.samples)


def test_the_error_flag_of_a_read_raises_conversion_error(
    install: Callable[[FakeSystem], None], tmp_path: Path
) -> None:
    system = FakeSystem(FakeReader([("error",)]))
    install(system)

    with pytest.raises(ConversionError, match=r"brano\.m4a"):
        run(system, tmp_path)

    assert system.names().count("MFShutdown") == 2  # la sonda di create() e questa chiamata


def test_a_file_media_foundation_cannot_open_points_to_the_media_feature_pack(
    install: Callable[[FakeSystem], None], tmp_path: Path
) -> None:
    system = FakeSystem(FakeReader([]), open_result=MF_E_UNSUPPORTED_BYTESTREAM_TYPE)
    install(system)

    with pytest.raises(ConversionError, match="Media Feature Pack") as error:
        run(system, tmp_path)

    assert "brano.m4a" in str(error.value)
    assert system.names().count("MFShutdown") == 2


def test_any_other_failure_reports_the_error_code_not_the_pack(
    install: Callable[[FakeSystem], None], tmp_path: Path
) -> None:
    system = FakeSystem(FakeReader([]), open_result=E_FAIL)
    install(system)

    with pytest.raises(ConversionError, match="0x80004005") as error:
        run(system, tmp_path)

    assert "Media Feature Pack" not in str(error.value)


def test_a_file_without_an_audio_track_raises_conversion_error(
    install: Callable[[FakeSystem], None], tmp_path: Path
) -> None:
    reader = FakeReader([], no_audio_stream=True)
    system = FakeSystem(reader)
    install(system)

    with pytest.raises(ConversionError, match=r"brano\.m4a.*traccia audio"):
        run(system, tmp_path)

    assert reader.released == 1


def test_an_empty_stream_raises_conversion_error(
    install: Callable[[FakeSystem], None], tmp_path: Path
) -> None:
    system = FakeSystem(FakeReader([("end",)]))
    install(system)

    with pytest.raises(ConversionError, match=r"brano\.m4a.*vuoto"):
        run(system, tmp_path)


def test_a_format_change_in_the_middle_of_the_stream_raises_conversion_error(
    install: Callable[[FakeSystem], None], tmp_path: Path
) -> None:
    reader = FakeReader([("data", pcm16(stereo_ramp(50))), ("type-changed", 44100, 2)])
    system = FakeSystem(reader)
    install(system)

    with pytest.raises(ConversionError, match=r"brano\.m4a.*formato"):
        run(system, tmp_path)


def test_a_type_change_to_the_same_format_is_ignored(
    install: Callable[[FakeSystem], None], tmp_path: Path
) -> None:
    reader = FakeReader([("data", pcm16(stereo_ramp(50))), ("type-changed", 48000, 2), ("end",)])
    system = FakeSystem(reader)
    install(system)

    target = run(system, tmp_path)

    assert soundfile.info(target).frames == 50


# --- scelta del decoder per sistema ------------------------------------------------------------


def test_windows_uses_media_foundation_for_m4a_and_not_pyav() -> None:
    assert decode._factories("win32") == [
        decode.SoundfileDecoder.create,
        MediaFoundationDecoder.create,
    ]
    assert decode.PyAVDecoder.create not in decode._factories("win32")


def test_linux_keeps_pyav_and_mac_keeps_afconvert() -> None:
    assert decode._factories("linux") == [decode.SoundfileDecoder.create, decode.PyAVDecoder.create]
    assert decode._factories("darwin") == [decode.AfconvertDecoder.create]


def test_windows_with_media_foundation_routes_m4a_to_it(
    monkeypatch: pytest.MonkeyPatch,
    install: Callable[[FakeSystem], None],
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(decode.sys, "platform", "win32")
    reader = FakeReader([("data", pcm16(stereo_ramp(20))), ("end",)])
    install(FakeSystem(reader))

    chosen = decode.default_decoder()

    assert isinstance(chosen, RoutingDecoder)
    assert isinstance(chosen.pick(tmp_path / "a.m4a"), MediaFoundationDecoder)
    assert isinstance(chosen.pick(tmp_path / "a.AAC"), MediaFoundationDecoder)
    assert isinstance(chosen.pick(tmp_path / "a.wav"), decode.SoundfileDecoder)
    assert {".m4a", ".aac"} <= decode.supported_extensions()


def test_windows_without_media_foundation_hides_m4a_and_explains_the_media_feature_pack(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Edizioni N di Windows: senza il Media Feature Pack mancano le DLL."""
    monkeypatch.setattr(decode.sys, "platform", "win32")
    monkeypatch.setattr(MediaFoundationDecoder, "create", classmethod(lambda cls: None))

    assert not decode.supported_extensions() & {".m4a", ".aac"}
    with pytest.raises(ConversionError, match="Media Feature Pack") as error:
        decode.default_decoder().to_wav(tmp_path / "x.m4a", tmp_path / "x.wav", 48000, 2)
    assert "x.m4a" in str(error.value)


def test_the_media_feature_pack_hint_is_only_for_m4a_and_aac_on_windows(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(decode.sys, "platform", "win32")
    monkeypatch.setattr(MediaFoundationDecoder, "create", classmethod(lambda cls: None))

    with pytest.raises(ConversionError, match="non supportato") as wma:
        decode.default_decoder().to_wav(tmp_path / "x.wma", tmp_path / "x.wav", 48000, 2)

    assert "Media Feature Pack" not in str(wma.value)


# --- il file vero, solo su Windows -------------------------------------------------------------


@pytest.mark.skipif(sys.platform != "win32", reason="Media Foundation esiste solo su Windows")
@pytest.mark.parametrize(("rate", "channels"), [(48000, 2), (44100, 1)])
def test_media_foundation_decodes_a_real_m4a(tmp_path: Path, rate: int, channels: int) -> None:
    source = m4a_tone.write_tone_m4a(tmp_path / "tono.m4a")
    decoder = MediaFoundationDecoder.create()
    assert decoder is not None
    target = tmp_path / "out.wav"

    decoder.to_wav(source, target, rate, channels)

    info = soundfile.info(target)
    assert (info.samplerate, info.channels, info.subtype) == (rate, channels, "PCM_16")
    assert info.duration == pytest.approx(m4a_tone.SECONDS, abs=0.06)
    data, _ = soundfile.read(target, always_2d=True)
    peak_hz = np.argmax(np.abs(np.fft.rfft(data[:, 0]))) * rate / len(data)
    assert peak_hz == pytest.approx(m4a_tone.FREQUENCY_HZ, abs=5)


@pytest.mark.skipif(sys.platform != "win32", reason="Media Foundation esiste solo su Windows")
def test_media_foundation_refuses_a_broken_file_with_conversion_error(tmp_path: Path) -> None:
    decoder = MediaFoundationDecoder.create()
    assert decoder is not None
    broken = tmp_path / "rotto.m4a"
    broken.write_bytes(b"non sono audio")

    with pytest.raises(ConversionError, match="rotto.m4a"):
        decoder.to_wav(broken, tmp_path / "out.wav", 48000, 2)
