"""Cambio di frequenza con eventi del Pd vecchio ancora in volo.

La posizione del regista è in campioni. Se un evento `Position` del Pd fermato arriva dopo la
riscalatura, scrive campioni alla frequenza vecchia nello stato che ormai è alla nuova: il brano
riprende al 46 % (48000 → 22050 Hz) o al 218 % (44100 → 96000) del punto giusto.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from lettore.config import Paths
from lettore.domain.defaults import Defaults
from lettore.engine import protocol as p
from tests.api import conftest
from tests.api.conftest import WITHOUT_SHEET, FakeEngine, Harness, make_harness

OLD_RATE = 48_000
NEW_RATE = 44_100


class ChattyEngine(FakeEngine):
    """Il Pd che si ferma scrive ancora qualche `Position`, a volte dopo che `stop` è tornato."""

    def __init__(self, on_event: Callable[[p.Event], None], fail_start: bool = False) -> None:
        super().__init__(on_event, fail_start)
        self.during_stop = 0
        self.during_restart = 0
        self.at_the_end_of_restart = 0

    async def stop(self) -> None:
        if self.during_stop:
            self.on_event(p.Position(0, self.during_stop))
            await asyncio.sleep(0.02)
        await super().stop()

    async def restart(self) -> None:
        if self.during_restart:
            self.on_event(p.Position(0, self.during_restart))
            await asyncio.sleep(0.02)
        await super().restart()
        if self.at_the_end_of_restart:
            self.on_event(p.Position(0, self.at_the_end_of_restart))  # niente await dopo


@pytest.fixture
def api(paths: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Harness]:
    monkeypatch.setattr(conftest, "FakeEngine", ChattyEngine)
    yield from make_harness(paths, tmp_path)


def _play_at_two_seconds(api: Harness) -> None:
    api.act("suona-brano", {"id": WITHOUT_SHEET})
    api.emit(p.Loaded(0, 144_000, OLD_RATE))
    api.wait(lambda s: s["trasporto"] == "suona")
    api.emit(p.Position(0, 96_000))  # 2,0 s a 48 kHz
    api.wait(lambda s: s["posizione_s"] == 2.0)
    api.engine.sent.clear()


def _resume_position(api: Harness) -> int:
    api.wait(lambda s: any(isinstance(c, p.Load) for c in api.engine.sent))
    api.emit(p.Loaded(0, 132_300, NEW_RATE))
    api.wait(lambda s: s["trasporto"] == "suona")
    return [c for c in api.engine.sent if isinstance(c, p.Play)][-1].position


def _change_rate(api: Harness) -> None:
    body = {**Defaults().model_dump(), "frequenza_hz": NEW_RATE}
    assert api.client.put("/api/predefiniti", json=body).status_code == 200


def test_a_position_from_the_old_pd_after_the_stop_does_not_corrupt_the_resume(
    api: Harness,
) -> None:
    _play_at_two_seconds(api)
    api.engine.during_restart = 100_500  # campioni a 48 kHz, arrivato a motore già riavviato

    _change_rate(api)

    assert _resume_position(api) == 88_200  # 2,0 s a 44,1 kHz, non 100 500 campioni


def test_a_position_in_flight_before_the_stop_still_counts_at_the_old_rate(
    api: Harness,
) -> None:
    _play_at_two_seconds(api)
    api.engine.during_stop = 100_000  # 2,0833 s a 48 kHz, ultimo evento prima della chiusura

    _change_rate(api)

    assert _resume_position(api) == round(100_000 * NEW_RATE / OLD_RATE)


def test_a_position_arriving_as_the_restart_ends_does_not_show_on_the_fresh_state(
    api: Harness,
) -> None:
    _play_at_two_seconds(api)
    api.engine.at_the_end_of_restart = 100_500

    api.client.post("/api/motore/riavvia")

    assert api.state()["posizione_s"] == 0.0
