"""Uscita audio non scelta con certezza: il servizio ritenta il motore dopo qualche secondo."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable

from lettore.api.service import PlayerService
from lettore.config import Paths
from lettore.engine.process import AudioOutputUnavailable, EngineNotFound
from lettore.engine.protocol import Event

from .conftest import FakeEngine


class FlakyOutputEngine(FakeEngine):
    """Rifiuta l'avvio `failures` volte con `AudioOutputUnavailable`, poi parte."""

    def __init__(self, on_event: Callable[[Event], None], failures: int) -> None:
        super().__init__(on_event)
        self.failures = failures
        self.attempts = 0

    async def start(self) -> None:
        self.attempts += 1
        if self.failures > 0:
            self.failures -= 1
            raise AudioOutputUnavailable("Non riesco a leggere le uscite audio")
        await super().start()

    async def restart(self) -> None:
        await self.start()


async def wait_until(condition: Callable[[], bool], timeout: float = 3.0) -> None:
    async with asyncio.timeout(timeout):
        while not condition():
            await asyncio.sleep(0.01)


def test_service_retries_the_engine_after_an_unavailable_output(paths: Paths) -> None:
    engines: list[FlakyOutputEngine] = []

    def factory(on_event: Callable[[Event], None]) -> FlakyOutputEngine:
        engines.append(FlakyOutputEngine(on_event, failures=2))
        return engines[-1]

    async def scenario() -> tuple[str, str, int]:
        service = PlayerService(paths, factory, engine_retry_s=0.02)
        await service.start()
        first = service.engine_status
        await wait_until(lambda: service.engine_status == "attivo")
        await service.stop()
        return first, service.engine_status, engines[0].attempts

    first, _, attempts = asyncio.run(scenario())

    assert first == "errore"  # l'interfaccia vede subito il motivo
    assert attempts == 3  # due rifiuti, poi parte


def test_service_does_not_retry_when_pd_is_missing(paths: Paths) -> None:
    class NoPd(FakeEngine):
        async def start(self) -> None:
            raise EngineNotFound("Pd vanilla non trovato")

    engines: list[NoPd] = []

    def factory(on_event: Callable[[Event], None]) -> NoPd:
        engines.append(NoPd(on_event))
        return engines[-1]

    async def scenario() -> None:
        service = PlayerService(paths, factory, engine_retry_s=0.02)
        await service.start()
        await asyncio.sleep(0.15)
        await service.stop()

    asyncio.run(scenario())

    assert engines[0].restarts == 0


def test_service_stop_cancels_a_pending_engine_retry(paths: Paths) -> None:
    engines: list[FlakyOutputEngine] = []

    def factory(on_event: Callable[[Event], None]) -> FlakyOutputEngine:
        engines.append(FlakyOutputEngine(on_event, failures=99))
        return engines[-1]

    async def scenario() -> int:
        service = PlayerService(paths, factory, engine_retry_s=0.02)
        await service.start()
        await service.stop()
        seen = engines[0].attempts
        await asyncio.sleep(0.1)
        return engines[0].attempts - seen

    assert asyncio.run(scenario()) == 0


def retrying_service(
    paths: Paths, failures: int, **options: float
) -> tuple[PlayerService, list[FlakyOutputEngine], list[float]]:
    engines: list[FlakyOutputEngine] = []
    attempts_at: list[float] = []

    class Timed(FlakyOutputEngine):
        async def start(self) -> None:
            attempts_at.append(time.monotonic())
            await super().start()

    def factory(on_event: Callable[[Event], None]) -> FlakyOutputEngine:
        engines.append(Timed(on_event, failures=failures))
        return engines[-1]

    return PlayerService(paths, factory, **options), engines, attempts_at  # type: ignore[arg-type]


def test_service_gives_up_after_the_retry_limit_with_a_message_for_the_user(paths: Paths) -> None:
    service, engines, _ = retrying_service(paths, 99, engine_retry_s=0.01, engine_retry_max=3)

    async def scenario() -> tuple[int, int, str, str | None]:
        await service.start()
        assert service._engine_retry is not None
        await asyncio.wait_for(service._engine_retry, 3.0)
        seen = engines[0].attempts
        status, message = service.engine_status, service.engine_message
        await asyncio.sleep(0.1)
        after = engines[0].attempts
        await service.stop()
        return seen, after, status, message

    seen, after, status, message = asyncio.run(scenario())

    assert seen == after == 4  # il primo avvio e tre ritenti, poi basta
    assert status == "errore"
    assert message is not None
    assert "smesso di riprovare" in message and "Riavvia motore" in message


def test_service_after_giving_up_a_manual_restart_still_works(paths: Paths) -> None:
    service, engines, _ = retrying_service(paths, 99, engine_retry_s=0.01, engine_retry_max=2)

    async def scenario() -> tuple[str, str]:
        await service.start()
        assert service._engine_retry is not None
        await asyncio.wait_for(service._engine_retry, 3.0)
        engines[0].failures = 0
        await service.restart_engine()
        status, message = service.engine_status, service.engine_message
        await service.stop()
        return status, message or ""

    status, message = asyncio.run(scenario())

    assert (status, message) == ("attivo", "")


def test_service_waits_longer_between_each_retry(paths: Paths) -> None:
    service, _, attempts_at = retrying_service(
        paths, 99, engine_retry_s=0.03, engine_retry_max=3, engine_retry_cap_s=10.0
    )

    async def scenario() -> None:
        await service.start()
        assert service._engine_retry is not None
        await asyncio.wait_for(service._engine_retry, 3.0)
        await service.stop()

    asyncio.run(scenario())

    gaps = [b - a for a, b in zip(attempts_at, attempts_at[1:], strict=False)]
    assert len(gaps) == 3
    # asyncio sveglia un timer fino a una risoluzione d'orologio prima (su Windows 15,6 ms), e
    # time.monotonic ha la stessa granularità: la tolleranza è quella, non una percentuale
    tick = time.get_clock_info("monotonic").resolution
    assert [gap >= 0.03 * 2**i - 2 * tick - 0.003 for i, gap in enumerate(gaps)] == [True] * 3
    # anche dove la tolleranza copre il primo intervallo, le attese crescono
    assert gaps[0] < gaps[2]


def test_the_retry_wait_never_exceeds_the_cap(paths: Paths) -> None:
    service, _, _ = retrying_service(
        paths, 0, engine_retry_s=5.0, engine_retry_max=10, engine_retry_cap_s=60.0
    )

    assert [service._retry_delay(n) for n in range(6)] == [5.0, 10.0, 20.0, 40.0, 60.0, 60.0]


def test_service_queue_survives_a_flush_whose_waiter_was_cancelled(paths: Paths) -> None:
    """`stop()` annulla il ritentativo mentre aspetta la coda: il worker non deve morire quando
    raggiunge quell'attesa già annullata (CI Windows della 0.3.0, InvalidStateError)."""
    from lettore.api.service import _FLUSH

    async def scenario() -> None:
        service = PlayerService(paths, lambda on_event: FlakyOutputEngine(on_event, failures=0))
        await service.start()
        try:
            cancelled: asyncio.Future[None] = asyncio.get_running_loop().create_future()
            cancelled.cancel()
            assert service._queue is not None
            service._queue.put_nowait((_FLUSH, cancelled))
            await asyncio.wait_for(service._flush_events(), timeout=2)
        finally:
            await service.stop()

    asyncio.run(scenario())
