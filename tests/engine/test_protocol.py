from __future__ import annotations

from pathlib import Path, PurePath, PurePosixPath, PureWindowsPath

import pytest

from lettore.engine.protocol import (
    ActualRate,
    Bar,
    CancelJump,
    ClickOn,
    ClickSound,
    ClickVolume,
    DeckVolume,
    Ended,
    EngineNotice,
    Jumped,
    JumpOnBar,
    Load,
    Loaded,
    LoadFailed,
    LoopFade,
    MasterVolume,
    Mute,
    Pause,
    Pending,
    Ping,
    Play,
    Pong,
    Position,
    Prepare,
    Resume,
    SbDucking,
    SbFade,
    SbFadeAll,
    SbLoad,
    SbLoaded,
    SbLoadFailed,
    SbLoopFade,
    SbPlay,
    SbVoiceEnded,
    SbVoiceVolume,
    SbVolume,
    SetGrid,
    SetLoop,
    Stop,
    WindowSize,
    parse_event,
)


@pytest.mark.parametrize(
    ("command", "fudi"),
    [
        (Load(0, PurePosixPath("/cache/brano-a.wav")), "carica 0 /cache/brano-a.wav;"),
        (SetGrid(1, 100560.0, 106666.66666666667, 4), "griglia 1 100560 106666.666667 4;"),
        (SetGrid(0, 0, 0), "griglia 0 0 0 0;"),
        (Play(0, 48000, 1000), "suona 0 48000 1000;"),
        (Prepare(1, 5760000), "prepara 1 5760000;"),
        (Prepare(0, 1234.5), "prepara 0 1234.5;"),
        (SetLoop(0, 96000, 144000), "loop 0 96000 144000;"),
        (
            JumpOnBar(1, 480000, 1000, 480000, 528000),
            "alla-battuta 1 480000 1000 480000 528000 0;",
        ),
        (
            JumpOnBar(0, 480000, 10, 0, 0, 9048001),
            "alla-battuta 0 480000 10 0 0 9048001;",
        ),
        (CancelJump(0), "annulla 0;"),
        (Pause(0), "pausa 0;"),
        (Resume(1), "riprendi 1;"),
        (Stop(0, 300), "ferma 0 300;"),
        (DeckVolume(1, 0.5, 3000), "volume-deck 1 0.5 3000;"),
        (LoopFade(0, 30), "dissolvenza-loop 0 30;"),
        (MasterVolume(0.8), "volume 0.8;"),
        (Mute(True), "muto 1;"),
        (Mute(False), "muto 0;"),
        (Ping(7), "ping 7;"),
        (ClickOn(True), "clic acceso 1;"),
        (ClickOn(False), "clic acceso 0;"),
        (ClickVolume(0.25), "clic volume 0.25;"),
        (ClickSound("hihat"), "clic suono hihat;"),
    ],
)
def test_command_to_fudi_formats_numbers_without_exponent(command: object, fudi: str) -> None:
    assert command.to_fudi() == fudi  # type: ignore[attr-defined]


def test_click_sound_rejects_unknown_sound() -> None:
    with pytest.raises(ValueError, match="campanaccio"):
        ClickSound("campanaccio").to_fudi()


def test_play_large_position_keeps_every_digit() -> None:
    assert Play(0, 14_400_000, 0).to_fudi() == "suona 0 14400000 0;"


@pytest.mark.parametrize(
    ("path", "atom"),
    [
        (PurePosixPath("/Lettore Adattivo/a.wav"), r"/Lettore\ Adattivo/a.wav"),
        (PurePosixPath("/a;b,c.wav"), r"/a\;b\,c.wav"),
        (PurePosixPath("/a$1.wav"), r"/a\$1.wav"),
        (PurePosixPath("/a\\b.wav"), r"/a\\b.wav"),
        (PurePosixPath("/Musica/è.wav"), "/Musica/è.wav"),
        (PureWindowsPath("C:/Users/Mario Rossi/a.wav"), r"C:/Users/Mario\ Rossi/a.wav"),
    ],
)
def test_load_path_with_fudi_specials_is_escaped(path: PurePath, atom: str) -> None:
    assert Load(0, path).to_fudi() == f"carica 0 {atom};"


@pytest.mark.parametrize("path", ["relativo.wav", "/a\nb.wav", "/a\tb.wav"])
def test_load_unsafe_path_raises(path: str) -> None:
    with pytest.raises(ValueError):
        Load(0, PurePosixPath(path)).to_fudi()


def test_deck_out_of_range_raises() -> None:
    with pytest.raises(ValueError):
        Play(2, 0, 0).to_fudi()
    with pytest.raises(ValueError):
        Prepare(2, 0).to_fudi()


@pytest.mark.parametrize(
    ("line", "event"),
    [
        ("caricato 0 960000 48000", Loaded(0, 960000, 48000)),
        ("errore 1 carica", LoadFailed(1)),
        ("pos 0 14000000", Position(0, 14000000)),
        ("battuta 1 -1", Bar(1, -1)),
        ("attesa 0 52800", Pending(0, 52800)),
        ("salto 0 52800 480000", Jumped(0, 52800, 480000)),
        ("fine 1", Ended(1)),
        ("pong 7", Pong(7)),
        ("frequenza 44100", ActualRate(44100)),
        ("finestra 0 1440000", WindowSize(0, 1440000)),
        ("avviso 1 carica-sincrona", EngineNotice(1, "carica-sincrona")),
    ],
)
def test_parse_event_known_lines(line: str, event: object) -> None:
    assert parse_event(line) == event


@pytest.mark.parametrize(
    "line",
    [
        "",
        "boh 1 2",
        "pos 0",
        "pos x 3",
        "frequenza",
        "frequenza x",
        "finestra 0",
        "avviso x boh",
        "avviso 0",
    ],
)
def test_parse_event_unknown_or_malformed_returns_none(line: str) -> None:
    assert parse_event(line) is None


@pytest.mark.parametrize(
    ("command", "fudi"),
    [
        (SbLoad(3, PurePosixPath("/cache/sb/a b.wav")), r"sb carica 3 /cache/sb/a\ b.wav;"),
        (SbPlay(7, 3, 0.8, 1500, loop=True, gen=12), "sb suona 7 3 0.8 1500 1 12;"),
        (SbPlay(0, 63, 1, 0, loop=False), "sb suona 0 63 1 0 0 0;"),
        (SbVoiceVolume(2, 0.5, 300), "sb volume-voce 2 0.5 300;"),
        (SbFade(15, 2000), "sb sfuma 15 2000;"),
        (SbFadeAll(20), "sb sfuma-tutto 20;"),
        (SbVolume(0.7, 50), "sb volume 0.7 50;"),
        (SbDucking(0.5, 150), "sb ducking 0.5 150;"),
        (SbLoopFade(30), "sb dissolvenza-loop 30;"),
    ],
)
def test_soundboard_command_to_fudi(command: object, fudi: str) -> None:
    assert command.to_fudi() == fudi  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    "command",
    [
        SbLoad(64, PurePosixPath("/a.wav")),
        SbLoad(0, Path("relativo.wav")),
        SbPlay(16, 0, 1, 0, loop=False),
        SbPlay(0, -1, 1, 0, loop=False),
        SbFade(-1, 10),
    ],
)
def test_soundboard_command_out_of_range_raises(command: object) -> None:
    with pytest.raises(ValueError):
        command.to_fudi()  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    ("line", "event"),
    [
        ("sb-caricato 3 5925600", SbLoaded(3, 5925600)),
        ("sb-errore 5 carica", SbLoadFailed(5)),
        ("sb-fine 7 12", SbVoiceEnded(7, 12)),
    ],
)
def test_parse_soundboard_events(line: str, event: object) -> None:
    assert parse_event(line) == event
