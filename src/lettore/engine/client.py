"""Client TCP del motore: spedisce comandi FUDI e riceve gli eventi."""

from __future__ import annotations

import asyncio
import itertools
import logging
import time
from collections.abc import Callable

from lettore.engine.process import EngineUnavailable
from lettore.engine.protocol import (
    Command,
    EngineNotice,
    Event,
    Ping,
    Pong,
    WindowSize,
    parse_event,
)

logger = logging.getLogger(__name__)

# Pd scrive i numeri con 6 cifre significative: i ping restano sotto il milione.
_PING_WRAP = 100_000


class EngineClient:
    def __init__(self, on_event: Callable[[Event], None]) -> None:
        self._on_event = on_event
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._read_task: asyncio.Task[None] | None = None
        self._pings: dict[int, asyncio.Future[None]] = {}
        self._counter = itertools.count()
        self._closing = False

    @property
    def connected(self) -> bool:
        return self._writer is not None and not self._writer.is_closing()

    async def connect(
        self, port: int, timeout: float = 20.0, alive: Callable[[], bool] = lambda: True
    ) -> None:
        """Si collega a Pd, riprovando finché la porta si apre o finisce il tempo (largo: su un
        computer lento Pd ha impiegato più di 5 s; se Pd muore, `alive` interrompe subito)."""
        deadline = time.monotonic() + timeout
        while True:
            try:
                self._reader, self._writer = await asyncio.open_connection("127.0.0.1", port)
                break
            except OSError as exc:
                if not alive():
                    raise EngineUnavailable("Pd si è chiuso durante l'avvio") from exc
                if time.monotonic() > deadline:
                    raise EngineUnavailable(f"Pd non risponde sulla porta {port}") from exc
                await asyncio.sleep(0.05)
        self._read_task = asyncio.create_task(self._read(self._reader))

    async def send(self, *commands: Command) -> None:
        if not self.connected:
            raise EngineUnavailable("motore non collegato")
        assert self._writer is not None
        text = "".join(f"{c.to_fudi()}\n" for c in commands)
        try:
            self._writer.write(text.encode())
            await self._writer.drain()
        except ConnectionError as exc:
            raise EngineUnavailable("collegamento con Pd interrotto") from exc

    async def ping(self, timeout: float = 1.0) -> float:
        """Andata e ritorno di un comando, in millisecondi."""
        n = next(self._counter) % _PING_WRAP
        future: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._pings[n] = future
        start = time.perf_counter()
        try:
            await self.send(Ping(n))
            await asyncio.wait_for(future, timeout)
        except TimeoutError as exc:
            raise EngineUnavailable(f"nessuna risposta al ping entro {timeout} s") from exc
        finally:
            self._pings.pop(n, None)
        return (time.perf_counter() - start) * 1000

    async def _read(self, reader: asyncio.StreamReader) -> None:
        buffer = b""
        try:
            while chunk := await reader.read(65536):
                buffer += chunk
                *messages, buffer = buffer.split(b";")
                for raw in messages:
                    self._dispatch(raw.decode(errors="replace").strip())
        except ConnectionError as exc:
            logger.warning("collegamento con Pd interrotto: %s", exc)
        else:
            if not self._closing:
                logger.warning("Pd ha chiuso il collegamento")
        if self._writer is not None:
            self._writer.close()
        for future in self._pings.values():
            if not future.done():
                future.set_exception(EngineUnavailable("collegamento con Pd interrotto"))

    def _dispatch(self, line: str) -> None:
        if not line:
            return
        event = parse_event(line)
        if event is None:
            logger.warning("evento sconosciuto dal motore: %r", line)
            return
        if isinstance(event, WindowSize):
            logger.debug("deck %s: finestra di %s campioni per voce", event.deck, event.samples)
            return
        if isinstance(event, EngineNotice):
            logger.info("deck %s: avviso del motore: %s", event.deck, event.kind)
            return
        if isinstance(event, Pong) and event.n in self._pings:
            future = self._pings[event.n]
            if not future.done():
                future.set_result(None)
            return
        self._on_event(event)

    async def close(self) -> None:
        self._closing = True
        if self._writer is not None:
            self._writer.close()
            try:
                await self._writer.wait_closed()
            except ConnectionError:
                logger.debug("collegamento già chiuso")
            self._writer = None
        if self._read_task is not None:
            await self._read_task
            self._read_task = None
