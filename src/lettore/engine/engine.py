"""Il motore visto dal backend: processo Pd + client, con avvio, riavvio e arresto."""

from __future__ import annotations

from collections.abc import Callable

from lettore.engine.client import EngineClient
from lettore.engine.process import EngineConfig, EngineProcess
from lettore.engine.protocol import Command, Event


class Engine:
    def __init__(self, config: EngineConfig, on_event: Callable[[Event], None]) -> None:
        self.config = config
        self._on_event = on_event
        self._process = EngineProcess(config, on_event)
        self._client = EngineClient(on_event)

    @property
    def pid(self) -> int | None:
        return self._process.pid

    async def start(self) -> None:
        await self._process.start()
        self._client = EngineClient(self._on_event)
        try:
            await self._client.connect(self._process.port, alive=self._process.alive)
        except BaseException:
            await self._process.stop()
            raise

    async def send(self, *commands: Command) -> None:
        await self._client.send(*commands)

    async def ping(self, timeout: float = 1.0) -> float:
        return await self._client.ping(timeout)

    async def restart(self) -> None:
        """Per esempio dopo un cambio di casse: Pd usa l'uscita scelta all'avvio."""
        await self.stop()
        await self.start()

    async def stop(self) -> None:
        await self._client.close()
        await self._process.stop()

    def kill_for_test(self) -> None:
        self._process.kill()
