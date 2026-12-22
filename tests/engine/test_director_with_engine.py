"""Regista e motore insieme, in tempo reale e senza audio: le sezioni funzionano davvero."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest

from lettore.domain.director import (
    NextSection,
    PlayerState,
    PlayTrack,
    PlayTrackAt,
    PlayTrackSection,
    Seek,
    SelectSection,
    Settings,
    TrackRef,
    Transport,
    decide,
)
from lettore.domain.grid import bar_index_at, bar_start_s
from lettore.domain.sheet import Sheet
from lettore.engine.engine import Engine
from lettore.engine.protocol import Ended, Event, Position
from tests.engine.conftest import RATE
from tests.engine.test_client import config

# 240 BPM in 4/4: una battuta al secondo. INTRO 0-1 s, A 1-3 s (loop), B 3-5 s (loop)
SHEET = Sheet.model_validate(
    {
        "file": "corto.wav",
        "titolo": "Corto",
        "durata_s": 20.0,
        "fine_s": 20.0,
        "griglia": {"bpm": 240.0, "prima_battuta_s": 0.0, "battiti_per_battuta": 4},
        "dissolvenze_ms": {"salto": 100, "loop": 30},
        "sezioni": [
            {"nome": "INTRO", "inizio_s": 0.0, "a_fine": "prosegui"},
            {"nome": "A", "inizio_s": 1.0, "a_fine": "loop"},
            {"nome": "B", "inizio_s": 3.0, "a_fine": "loop"},
        ],
    }
)


def test_adaptive_track_loops_section_and_jumps_on_click(short_wav: Path) -> None:
    async def scenario() -> None:
        state = PlayerState(rate=RATE, mode="adaptive")
        queue: asyncio.Queue[Event] = asyncio.Queue()
        engine = Engine(config(), on_event=queue.put_nowait)
        positions: list[tuple[int | None, int]] = []

        async def act(action: object) -> None:
            nonlocal state
            state, commands = decide(state, action)  # type: ignore[arg-type]
            if commands:
                await engine.send(*commands)

        async def follow(seconds: float) -> None:
            loop = asyncio.get_running_loop()
            deadline = loop.time() + seconds
            while (left := deadline - loop.time()) > 0:
                try:
                    event = await asyncio.wait_for(queue.get(), left)
                except TimeoutError:
                    break
                await act(event)
                if isinstance(event, Position):
                    positions.append((state.section, event.sample))

        await engine.start()
        try:
            await act(PlayTrack(TrackRef("corto", short_wav, SHEET, 20.0)))
            await follow(3.6)
            assert state.transport is Transport.PLAYING and state.section == 1
            late = [s for sec, s in positions[-20:]]
            assert all(RATE <= s < 3 * RATE + 2400 for s in late), late  # A in loop

            await act(SelectSection(2))
            assert state.pending == 2
            await follow(1.6)
            assert state.section == 2 and state.pending is None
            assert 3 * RATE <= positions[-1][1] < 5 * RATE + 2400
        finally:
            await engine.stop()

    asyncio.run(asyncio.wait_for(scenario(), timeout=30))


# brano C: confini non tondi, nessuna griglia, CODA che inizia dove finisce il loop di Buildup
TRACK_C = Sheet.model_validate(
    {
        "file": "lungo.wav",
        "titolo": "Lungo",
        "durata_s": 242.96489795918367,
        "fine_s": 236.1564895629883,
        "griglia": None,
        "sezioni": [
            {"nome": "INTRO", "inizio_s": 0.0, "a_fine": "prosegui"},
            {"nome": "Buildup", "inizio_s": 124.97264450567766, "a_fine": "loop"},
            {"nome": "CODA", "inizio_s": 215.65335693359376, "a_fine": "prosegui"},
        ],
    }
)


def test_real_sheet_reaches_every_section_and_back(long_wav: Path) -> None:
    async def scenario() -> None:
        state = PlayerState(rate=RATE, mode="adaptive")
        queue: asyncio.Queue[Event] = asyncio.Queue()
        engine = Engine(config(), on_event=queue.put_nowait)
        seen: list[Event] = []

        async def act(action: object) -> None:
            nonlocal state
            state, commands = decide(state, action)  # type: ignore[arg-type]
            if commands:
                await engine.send(*commands)

        async def follow(seconds: float) -> None:
            loop = asyncio.get_running_loop()
            deadline = loop.time() + seconds
            while (left := deadline - loop.time()) > 0:
                try:
                    event = await asyncio.wait_for(queue.get(), left)
                except TimeoutError:
                    break
                if not isinstance(event, Position):
                    seen.append(event)
                await act(event)

        await engine.start()
        try:
            await act(PlayTrack(TrackRef("lungo", long_wav, TRACK_C, 242.96)))
            await follow(1.0)
            for index in (1, 2, 0):
                await act(SelectSection(index))
                await follow(1.5)
                assert (state.section, state.pending) == (index, None), seen[-4:]
        finally:
            await engine.stop()

    asyncio.run(scenario())


# B del passaggio: sezioni oltre 2^23 campioni a 48 kHz, con confini non tondi
LATE = Sheet.model_validate(
    {
        "file": "lungo.wav",
        "titolo": "Lungo",
        "durata_s": 300.0,
        "fine_s": 300.0,
        "griglia": None,
        "sezioni": [
            {"nome": "INTRO", "inizio_s": 0.0, "a_fine": "loop"},
            {"nome": "TARDA", "inizio_s": 190.5504166, "pre_s": 189.1234567, "a_fine": "loop"},
            {"nome": "CODA", "inizio_s": 192.3333333, "a_fine": "prosegui"},
        ],
    }
)


def test_play_from_a_point_beyond_2_pow_23_starts_there_in_the_section_loop(long_wav: Path) -> None:
    async def scenario() -> None:
        state = PlayerState(rate=RATE)
        queue: asyncio.Queue[Event] = asyncio.Queue()
        engine = Engine(config(), on_event=queue.put_nowait)
        positions: list[int] = []

        async def act(action: object) -> None:
            nonlocal state
            state, commands = decide(state, action)  # type: ignore[arg-type]
            if commands:
                await engine.send(*commands)

        async def follow(seconds: float) -> None:
            loop = asyncio.get_running_loop()
            deadline = loop.time() + seconds
            while (left := deadline - loop.time()) > 0:
                try:
                    event = await asyncio.wait_for(queue.get(), left)
                except TimeoutError:
                    break
                await act(event)
                if isinstance(event, Position):
                    positions.append(event.sample)

        await engine.start()
        try:
            # nella pre-sezione di TARDA, non su un numero tondo, oltre 2^23 campioni
            await act(PlayTrackAt(TrackRef("lungo", long_wav, LATE, 300.0), 189.5000123))
            await follow(3.0)

            start = round(189.5000123 * RATE)
            assert start > 2**23 and state.mode == "adaptive" and state.section == 1
            assert positions and start - 1 <= positions[0] < start + 2400 * 2, positions[:3]
            # parte da P, arriva alla fine del loop e torna a I, mai a P
            end = round(192.3333333 * RATE)
            assert all(start - 1 <= s < end + 2400 for s in positions), positions[-3:]
        finally:
            await engine.stop()

    asyncio.run(asyncio.wait_for(scenario(), timeout=30))


def test_section_of_another_track_takes_over_on_the_bar(short_wav: Path, long_wav: Path) -> None:
    async def scenario() -> None:
        settings = Settings(crossfade_ms=200)
        state = PlayerState(rate=RATE, mode="adaptive", settings=settings)
        queue: asyncio.Queue[Event] = asyncio.Queue()
        engine = Engine(config(), on_event=queue.put_nowait)
        positions: list[tuple[int, int]] = []

        async def act(action: object) -> None:
            nonlocal state
            state, commands = decide(state, action)  # type: ignore[arg-type]
            if commands:
                await engine.send(*commands)

        async def follow(seconds: float) -> None:
            loop = asyncio.get_running_loop()
            deadline = loop.time() + seconds
            while (left := deadline - loop.time()) > 0:
                try:
                    event = await asyncio.wait_for(queue.get(), left)
                except TimeoutError:
                    break
                await act(event)
                if isinstance(event, Position):
                    positions.append((event.deck, event.sample))

        await engine.start()
        try:
            await act(PlayTrack(TrackRef("corto", short_wav, SHEET, 20.0)))
            await follow(1.5)
            assert state.section == 1

            await act(PlayTrackSection(TrackRef("lungo", long_wav, LATE, 300.0), 1))
            assert state.active == 0 and state.transition is not None
            await follow(4.0)

            assert state.active == 1 and state.current_track is not None
            assert (state.current_track.id, state.section, state.transition) == ("lungo", 1, None)
            entry, start, end = (round(s * RATE) for s in (189.1234567, 190.5504166, 192.3333333))
            assert entry > 2**23
            on_b = [s for deck, s in positions if deck == 1]
            assert on_b and entry - 1 <= on_b[0] < entry + 2400 * 2, on_b[:3]
            # entra da P, arriva alla fine del loop e torna a I, mai a P (R4.3)
            assert all(entry - 1 <= s < end + 2400 for s in on_b), on_b[-3:]
            back = [b for a, b in zip(on_b, on_b[1:], strict=False) if b < a]
            assert back and all(start - 1 <= b < start + 2400 for b in back), back
            assert all(deck == 1 for deck, _ in positions[-10:]), "A deve essersi fermato"
        finally:
            await engine.stop()

    asyncio.run(asyncio.wait_for(scenario(), timeout=30))


# END a 18 s su 20 s: la coda è una sezione che si suona e chiude il brano
TAIL = Sheet.model_validate({**SHEET.to_json_dict(), "griglia": None, "fine_s": 18.0})


def test_end_section_plays_the_tail_then_stops(short_wav: Path) -> None:
    async def scenario() -> None:
        state = PlayerState(rate=RATE, mode="adaptive")
        queue: asyncio.Queue[Event] = asyncio.Queue()
        engine = Engine(config(), on_event=queue.put_nowait)
        positions: list[int] = []

        async def act(action: object) -> None:
            nonlocal state
            state, commands = decide(state, action)  # type: ignore[arg-type]
            if commands:
                await engine.send(*commands)

        async def follow(seconds: float) -> None:
            loop = asyncio.get_running_loop()
            deadline = loop.time() + seconds
            while (left := deadline - loop.time()) > 0:
                try:
                    event = await asyncio.wait_for(queue.get(), left)
                except TimeoutError:
                    break
                await act(event)
                if isinstance(event, Position):
                    positions.append(event.sample)

        await engine.start()
        try:
            await act(PlayTrack(TrackRef("corto", short_wav, TAIL, 20.0)))
            await follow(0.5)
            await act(SelectSection(3))
            await follow(0.6)
            assert (state.section, state.pending) == (3, None)
            assert 18 * RATE <= positions[-1] < 20 * RATE
            await follow(2.5)
            assert state.transport is Transport.STOPPED
        finally:
            await engine.stop()

    asyncio.run(asyncio.wait_for(scenario(), timeout=30))


def test_repeat_track_plays_the_same_track_again_when_it_ends(short_wav: Path) -> None:
    async def scenario() -> None:
        state = PlayerState(rate=RATE, repeat="track")
        queue: asyncio.Queue[Event] = asyncio.Queue()
        engine = Engine(config(), on_event=queue.put_nowait)
        seen: list[Event] = []

        async def act(action: object) -> None:
            nonlocal state
            state, commands = decide(state, action)  # type: ignore[arg-type]
            if commands:
                await engine.send(*commands)

        async def follow(seconds: float) -> None:
            loop = asyncio.get_running_loop()
            deadline = loop.time() + seconds
            while (left := deadline - loop.time()) > 0:
                try:
                    event = await asyncio.wait_for(queue.get(), left)
                except TimeoutError:
                    break
                seen.append(event)
                await act(event)

        await engine.start()
        try:
            await act(PlayTrack(TrackRef("corto", short_wav, None, 20.0)))
            await follow(0.5)
            await act(Seek(19.0))
            await follow(2.5)
            assert any(isinstance(event, Ended) for event in seen)
            assert state.transport is Transport.PLAYING
            assert state.current_track is not None and state.current_track.id == "corto"
            assert state.position < 3 * RATE  # ripartito dall'inizio, non fermo a 20 s
        finally:
            await engine.stop()

    asyncio.run(asyncio.wait_for(scenario(), timeout=30))


# Griglia con ancore oltre 2^23 campioni: battute di 1,0029 s fino alla 190, due da 1,2248 s
# fino alla 192, poi di 1 s. TARDA (190-192) va in loop su due battute lunghe.
ANCHORED = Sheet.model_validate(
    {
        "file": "lungo.wav",
        "titolo": "Lungo",
        "durata_s": 300.0,
        "fine_s": 300.0,
        "griglia": {
            "bpm": 240.0,
            "prima_battuta_s": 0.0,
            "battiti_per_battuta": 4,
            "ancore": [{"battuta": 190, "s": 190.5504166}, {"battuta": 192, "s": 193.0}],
        },
        "dissolvenze_ms": {"salto": 100, "loop": 30},
        "sezioni": [
            {"nome": "INTRO", "inizio_s": 0.0, "a_fine": "prosegui"},
            {"nome": "TARDA", "inizio_s": 190.5504166, "a_fine": "loop"},
            {"nome": "CODA", "inizio_s": 193.0, "a_fine": "prosegui"},
        ],
    }
)


def test_anchored_grid_jumps_on_the_bar_of_its_own_piece(long_wav: Path) -> None:
    async def steps(act, until, state) -> None:  # type: ignore[no-untyped-def]
        await until(lambda s: s.section == 1 and s.position > 2**23)
        await act(SelectSection(2))
        await until(lambda s: s.pending_boundary is not None)
        # la battuta dopo 190,55 s nel tratto delle battute lunghe: 190,5504166 + 1,2247917
        long_bar = (193.0 - 190.5504166) / 2
        expected = round((190.5504166 + long_bar) * RATE)
        boundary = state().pending_boundary
        assert abs(boundary - expected) <= 1, (boundary, expected)
        await until(lambda s: (s.section, s.pending) == (2, None))

    _run(long_wav, ANCHORED, steps)


def _markers_sheet(markers: list[dict[str, object]], sections: list[dict[str, object]]) -> Sheet:
    return Sheet.model_validate(
        {
            "file": "lungo.wav",
            "titolo": "Lungo",
            "durata_s": 300.0,
            "fine_s": 300.0,
            "griglia": {"prima_battuta_s": 0.0, "marcatori": markers},
            "dissolvenze_ms": {"salto": 100, "loop": 30},
            "sezioni": sections,
        }
    )


def _run(long_wav: Path, sheet: Sheet, steps: Callable[..., Awaitable[None]]) -> None:
    async def scenario() -> None:
        state = PlayerState(rate=RATE, mode="adaptive")
        queue: asyncio.Queue[Event] = asyncio.Queue()
        engine = Engine(config(), on_event=queue.put_nowait)

        async def act(action: object) -> None:
            nonlocal state
            state, commands = decide(state, action)  # type: ignore[arg-type]
            if commands:
                await engine.send(*commands)

        async def until(done: Callable[[PlayerState], bool], seconds: float = 5.0) -> None:
            """Segue gli eventi del motore finché `done` è vero: Pd non parte sempre subito."""
            loop = asyncio.get_running_loop()
            deadline = loop.time() + seconds
            while not done(state):
                left = deadline - loop.time()
                assert left > 0, state
                try:
                    event = await asyncio.wait_for(queue.get(), left)
                except TimeoutError:
                    continue
                await act(event)

        await engine.start()
        try:
            await act(PlayTrackSection(TrackRef("lungo", long_wav, sheet, 300.0), 1))
            await steps(act, until, lambda: state)
        finally:
            await engine.stop()

    asyncio.run(asyncio.wait_for(scenario(), timeout=30))


# 240 BPM in 4/4 (battute di 1 s) fino alla 190, poi 3/4 a 160 BPM: battute di 1,125 s
SHARP = _markers_sheet(
    [
        {"battuta": 0, "bpm": 240.0, "battiti": 4},
        {"battuta": 190, "bpm": 160.0, "battiti": 3},
    ],
    [
        {"nome": "INTRO", "inizio_s": 0.0, "a_fine": "prosegui"},
        {"nome": "TARDA", "inizio_s": 189.0, "a_fine": "loop"},
        {"nome": "CODA", "inizio_s": 191.125, "a_fine": "prosegui"},
    ],
)


def test_sharp_tempo_and_meter_change_moves_jumps_and_clicks(long_wav: Path) -> None:
    async def steps(act, until, state) -> None:  # type: ignore[no-untyped-def]
        # da 189 s si entra nella battuta 190, in 3/4, oltre 2^23 campioni
        await until(lambda s: s.position > 190.1 * RATE)
        sent = state().grid_sent[state().active]
        assert sent is not None and sent.beats_per_bar == 3
        assert abs(sent.bar_length - 1.125 * RATE) < 1e-6
        await act(SelectSection(2))
        await until(lambda s: s.pending_boundary is not None)
        assert state().pending_boundary == round(191.125 * RATE)
        await until(lambda s: (s.section, s.pending) == (2, None))

    _run(long_wav, SHARP, steps)


# rampa da 240 a 160 BPM in 4 battute di 4/4 (dalla 180 alla 184): 16 battiti in 4,8 s
RAMP = _markers_sheet(
    [
        {"battuta": 0, "bpm": 240.0, "battiti": 4},
        {"battuta": 180, "bpm": 240.0, "battiti": 4, "graduale": True},
        {"battuta": 184, "bpm": 160.0, "battiti": 4},
    ],
    [
        {"nome": "INTRO", "inizio_s": 0.0, "a_fine": "prosegui"},
        {"nome": "RAMPA", "inizio_s": 181.0374, "a_fine": "loop"},
        {"nome": "CODA", "inizio_s": 184.8, "a_fine": "prosegui"},
    ],
)


def test_ramp_jumps_on_the_bar_the_ramp_formula_gives(long_wav: Path) -> None:
    grid = RAMP.grid
    assert grid is not None
    # l'inizio di RAMPA è la battuta 181: 4 battiti da 240 verso 160, la formula di Reaper
    assert bar_start_s(grid, 181) == pytest.approx(RAMP.sections[1].start_s, abs=1e-3)

    async def steps(act, until, state) -> None:  # type: ignore[no-untyped-def]
        await until(lambda s: s.position > 181.2 * RATE)
        assert bar_index_at(grid, state().position / RATE) == 181
        await act(SelectSection(2))
        await until(lambda s: s.pending_boundary is not None)
        expected = round(bar_start_s(grid, 182) * RATE)
        assert state().pending_boundary is not None
        assert abs(state().pending_boundary - expected) <= 1, (state().pending_boundary, expected)
        # a tempo fisso sarebbe caduta a 182 s: la rampa la sposta di decine di millisecondi
        assert abs(expected - 182.0 * RATE) > 0.02 * RATE
        await until(lambda s: (s.section, s.pending) == (2, None))

    _run(long_wav, RAMP, steps)


# m8.4: 240 BPM, battute di 1 s; TARDA da 189 s (battuta 189, oltre 2^23) a 193 s, giro di 2
TURN = _markers_sheet(
    [{"battuta": 0, "bpm": 240.0, "battiti": 4}],
    [
        {"nome": "INTRO", "inizio_s": 0.0, "a_fine": "prosegui"},
        {"nome": "TARDA", "inizio_s": 189.0, "a_fine": "loop", "giro_battute": 2},
        {"nome": "CODA", "inizio_s": 193.0, "a_fine": "prosegui", "dissolvenza_ms": 0},
    ],
)


def test_turn_of_two_bars_jumps_on_the_turn_not_the_next_bar(long_wav: Path) -> None:
    async def steps(act, until, state) -> None:  # type: ignore[no-untyped-def]
        await until(lambda s: s.position > 189.2 * RATE)
        await act(SelectSection(2))
        await until(lambda s: s.pending_boundary is not None)
        # giri di TARDA alle battute 189, 191…: non la 190
        assert abs(state().pending_boundary - 191 * RATE) <= 1
        await until(lambda s: (s.section, s.pending) == (2, None))
        assert state().position >= 193 * RATE - 1

    _run(long_wav, TURN, steps)


def test_next_section_at_end_waits_for_the_end_of_the_loop(long_wav: Path) -> None:
    async def steps(act, until, state) -> None:  # type: ignore[no-untyped-def]
        await until(lambda s: s.position > 189.2 * RATE)
        await act(NextSection(at_end=True))
        await until(lambda s: s.pending_boundary is not None)
        assert abs(state().pending_boundary - 193 * RATE) <= 1
        await until(lambda s: (s.section, s.pending) == (2, None), seconds=6.0)

    _run(long_wav, TURN, steps)
