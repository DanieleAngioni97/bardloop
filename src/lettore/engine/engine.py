"""Il motore visto dal backend: processo Pd + client, con avvio, riavvio e arresto."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from lettore.engine.audio_problems import find_audio_problems
from lettore.engine.client import EngineClient
from lettore.engine.device_rate import output_rate
from lettore.engine.process import (
    EngineConfig,
    EngineDiagnostics,
    EngineNotFound,
    EngineProcess,
    last_known_devices,
    list_devices,
    pd_version_from,
)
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

    def set_audio(
        self, api: str, rate: int, buffer_ms: int | None, window_pieces: int | None = None
    ) -> None:
        """Come Pd parla con la scheda audio al prossimo avvio: API, frequenza e buffer
        (`None`: quello del sistema), e la finestra dei deck in pezzi (`None`: quella di Pd).
        Il processo già acceso non cambia."""
        self.config = replace(
            self.config, api=api, rate=rate, audiobuf_ms=buffer_ms, window_pieces=window_pieces
        )
        self._process.config = self.config

    async def start(self) -> None:
        await self._process.start()
        self._client = EngineClient(self._on_event)
        try:
            await self._client.connect(self._process.port, alive=self._process.alive)
        except BaseException:
            await self._process.stop()
            raise

    async def diagnostics(self) -> EngineDiagnostics:
        """Cosa sta facendo Pd. L'elenco dei dispositivi si chiede a Pd ogni volta (`-listdev`,
        senza aprire l'audio) e può durare qualche secondo: sta in un thread, con un solo
        tentativo; se fallisce vale l'ultimo elenco buono."""
        config = self.config
        try:
            pd: Path | None = config.resolve_pd()
        except EngineNotFound:
            pd = None
        devices = ""
        if pd:
            devices = await asyncio.to_thread(list_devices, pd, api=config.api, attempts=1)
            devices = devices or last_known_devices(pd, config.api)
        # la lettura di CoreAudio è bloccante, come `list_devices`
        device_rate = await asyncio.to_thread(output_rate, self._process.output_name)
        stderr = self._process.stderr_tail()
        return EngineDiagnostics(
            pd_path=pd,
            pd_version=pd_version_from(pd) if pd else None,
            command_line=self._process.command_line,
            rate=config.rate,
            audiobuf_ms=config.effective_audiobuf_ms(),
            devices=devices,
            stderr=stderr,
            device_rate=device_rate,
            audio_problems=find_audio_problems(stderr),
        )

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
