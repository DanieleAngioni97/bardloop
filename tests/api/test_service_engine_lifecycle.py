"""Avvio, riavvio e arresto del motore nel servizio: un riavvio alla volta, mai un Pd orfano."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path

import pytest

from lettore.api import service as service_module
from lettore.api.service import EngineDown, PlayerService
from lettore.config import Paths
from lettore.domain import director as d
from lettore.engine.process import AudioOutputUnavailable
from lettore.engine.protocol import Event

from . import conftest
from .conftest import FakeEngine, make_harness


async def wait_until(condition: Callable[[], bool], timeout: float = 3.0) -> None:
    async with asyncio.timeout(timeout):
        while not condition():
            await asyncio.sleep(0.005)


class SlowRestartEngine(FakeEngine):
    """Il primo avvio rifiuta l'uscita; ogni riavvio dopo dura finché il test non lo libera, e se
    lo si cancella ci mette un po' a ripulire (come un Pd che si chiude)."""

    def __init__(self, on_event: Callable[[Event], None], reject_first: bool = True) -> None:
        super().__init__(on_event)
        self.log: list[str] = []
        self.entered = 0
        self.restart_entered = asyncio.Event()
        self.release = asyncio.Event()
        self.active = 0
        self.max_active = 0
        self.first = reject_first

    async def start(self) -> None:
        if self.first:
            self.first = False
            raise AudioOutputUnavailable("Non riesco a leggere le uscite audio")
        await super().start()

    async def restart(self) -> None:
        self.active += 1
        self.entered += 1
        self.max_active = max(self.max_active, self.active)
        self.log.append("restart")
        self.restart_entered.set()
        try:
            await self.release.wait()
            self.restarts += 1
            self.started = True
        finally:
            await asyncio.sleep(0.05)  # la pulizia di un Pd che si chiude
            self.active -= 1
            self.log.append("restart-done")

    async def stop(self) -> None:
        self.log.append("stop")
        await super().stop()


def test_service_stop_waits_for_the_cancelled_engine_retry_to_clean_up(paths: Paths) -> None:
    """Un ritento cancellato a metà riavvio deve finire di ripulire prima che si fermi Pd."""
    engines: list[SlowRestartEngine] = []

    def factory(on_event: Callable[[Event], None]) -> SlowRestartEngine:
        engines.append(SlowRestartEngine(on_event))
        return engines[-1]

    async def scenario() -> list[str]:
        service = PlayerService(paths, factory, engine_retry_s=0.01)
        await service.start()
        await asyncio.wait_for(engines[0].restart_entered.wait(), 3.0)
        await service.stop()
        return engines[0].log

    log = asyncio.run(scenario())

    assert log.index("restart-done") < log.index("stop", log.index("restart"))


def make_service(
    paths: Paths, reject_first: bool, retry_s: float = 0.01
) -> tuple[PlayerService, list[SlowRestartEngine]]:
    engines: list[SlowRestartEngine] = []

    def factory(on_event: Callable[[Event], None]) -> SlowRestartEngine:
        engines.append(SlowRestartEngine(on_event, reject_first))
        return engines[-1]

    return PlayerService(paths, factory, engine_retry_s=retry_s), engines


def test_two_overlapping_restarts_never_run_the_engine_restart_together(paths: Paths) -> None:
    """Due `Engine.restart()` insieme lasciano un Pd orfano col DSP acceso e un client aperto."""

    async def scenario() -> int:
        service, engines = make_service(paths, reject_first=False)
        await service.start()
        engine = engines[0]
        first = asyncio.create_task(service.restart_engine())
        second = asyncio.create_task(service.restart_engine())
        await wait_until(lambda: engine.entered >= 1)
        await asyncio.sleep(0.05)  # il secondo ha avuto il tempo di partire, se potesse
        engine.release.set()
        await asyncio.gather(first, second)
        await service.stop()
        return engine.max_active

    assert asyncio.run(scenario()) == 1


def test_the_automatic_retry_waits_out_a_restart_already_running(paths: Paths) -> None:
    """Il ritento ogni N secondi non riavvia un motore che qualcuno sta già riavviando."""

    async def scenario() -> tuple[int, str]:
        service, engines = make_service(paths, reject_first=True, retry_s=0.03)
        await service.start()  # l'uscita non c'è: parte il ritento
        engine = engines[0]
        manual = asyncio.create_task(service.restart_engine())
        await wait_until(lambda: engine.entered >= 1)
        await asyncio.sleep(0.15)  # il ritento scatta più volte, durante il riavvio manuale
        entered_meanwhile = engine.entered
        engine.release.set()
        await manual
        await service.stop()
        return entered_meanwhile, service.engine_status

    entered, _ = asyncio.run(scenario())

    assert entered == 1  # nessun secondo riavvio mentre il primo è in corso


def test_an_output_change_restarts_after_the_restart_in_progress(paths: Paths) -> None:
    """Un cambio di uscita durante un riavvio non lo scavalca: ne segue un altro, uno alla volta."""

    async def scenario() -> tuple[int, int]:
        outputs = iter(["Casse", "Casse", "AirPods"])
        last = ["AirPods"]

        def probe() -> str | None:
            last[0] = next(outputs, last[0])
            return last[0]

        engines: list[SlowRestartEngine] = []

        def factory(on_event: Callable[[Event], None]) -> SlowRestartEngine:
            engines.append(SlowRestartEngine(on_event, reject_first=False))
            return engines[-1]

        service = PlayerService(paths, factory, output_probe=probe, output_poll_s=0.01)
        await service.start()
        engine = engines[0]
        manual = asyncio.create_task(service.restart_engine())
        await wait_until(lambda: engine.entered >= 1)
        await asyncio.sleep(0.1)  # la sonda ha visto le AirPods e vuole riavviare
        engine.release.set()
        await manual
        await wait_until(lambda: engine.entered >= 2)
        await service.stop()
        return engine.entered, engine.max_active

    entered, max_active = asyncio.run(scenario())

    assert entered == 2 and max_active == 1


class SlowStartEngine(FakeEngine):
    """Il primo avvio dura finché il test non lo libera: `pd -listdev` lento al primo avvio."""

    def __init__(self, on_event: Callable[[Event], None], fail_start: bool = False) -> None:
        super().__init__(on_event, fail_start)
        self.release = asyncio.Event()
        self.start_entered = asyncio.Event()
        self.log: list[str] = []

    async def start(self) -> None:
        self.start_entered.set()
        self.log.append("start")
        await self.release.wait()
        await super().start()

    async def stop(self) -> None:
        self.log.append("stop")
        await super().stop()


def slow_start_service(
    paths: Paths, grace_s: float = 0.02
) -> tuple[PlayerService, list[SlowStartEngine]]:
    engines: list[SlowStartEngine] = []

    def factory(on_event: Callable[[Event], None]) -> SlowStartEngine:
        engines.append(SlowStartEngine(on_event))
        return engines[-1]

    return PlayerService(paths, factory, engine_start_grace_s=grace_s), engines


async def start_within(service: PlayerService, seconds: float) -> bool:
    """`service.start()` torna entro `seconds`? Il test non resta appeso se non torna."""
    try:
        await asyncio.wait_for(service.start(), seconds)
    except TimeoutError:
        return False
    return True


def test_service_start_returns_while_the_engine_is_still_starting(paths: Paths) -> None:
    """Con `-listdev` lento l'avvio del motore dura decine di secondi: il server deve aprirsi."""
    service, engines = slow_start_service(paths)

    async def scenario() -> tuple[bool, str, str]:
        returned = await start_within(service, 1.0)
        status_while_starting = service.engine_status
        engines[0].release.set()
        await wait_until(lambda: service.engine_status != "avvio")
        final = service.engine_status
        await service.stop()
        return returned, status_while_starting, final

    returned, during, final = asyncio.run(scenario())

    assert returned
    assert (during, final) == ("avvio", "attivo")


def test_service_start_waits_a_little_so_a_quick_engine_is_active_at_the_first_request(
    paths: Paths,
) -> None:
    service, engines = slow_start_service(paths, grace_s=3.0)

    async def scenario() -> str:
        release = asyncio.get_running_loop().call_later(0.05, engines[0].release.set)
        await service.start()
        release.cancel()
        status = service.engine_status
        await service.stop()
        return status

    assert asyncio.run(scenario()) == "attivo"


def test_service_commands_during_the_start_say_the_engine_is_starting(paths: Paths) -> None:
    service, engines = slow_start_service(paths)

    async def scenario() -> str:
        assert await start_within(service, 1.0)
        try:
            await service.act(d.Pause())
        except EngineDown as error:
            message = str(error)
        else:
            message = ""
        engines[0].release.set()
        await service.stop()
        return message

    assert "avvia" in asyncio.run(scenario())


def test_service_stop_during_the_start_cancels_it_and_stops_pd(paths: Paths) -> None:
    service, engines = slow_start_service(paths)

    async def scenario() -> list[str]:
        assert await start_within(service, 1.0)
        await service.stop()
        return engines[0].log

    log = asyncio.run(scenario())

    assert log == ["start", "stop"]


def test_the_api_answers_while_the_engine_is_still_starting(
    paths: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Il lifespan non aspetta il motore: l'interfaccia vede lo stato «avvio» e può aprirsi."""
    monkeypatch.setattr(conftest, "FakeEngine", SlowStartEngine)
    monkeypatch.setattr(service_module, "ENGINE_START_GRACE_S", 0.02)
    harness = make_harness(paths, tmp_path)
    api = next(harness)
    try:
        assert api.state()["motore"]["stato"] == "avvio"
        api.engine.release.set()
        api.wait(lambda s: s["motore"]["stato"] == "attivo")
    finally:
        api.engine.release.set()
        harness.close()
