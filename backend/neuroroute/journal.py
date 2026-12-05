"""Persist each event before fan-out. Terminal event and outcome commit together."""

import asyncio
import logging
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from neuroroute.db import Event, Run, StoredPlan
from neuroroute.execution import Emit

TERMINAL = frozenset({"run_completed", "run_failed"})


class RunJournal:
    def __init__(self, sessions: sessionmaker[Session], run_id: str, sink: Emit | None) -> None:
        self.sessions = sessions
        self.run_id = run_id
        self.sink = sink
        self.lock = asyncio.Lock()
        self.seq = 0
        self.terminal = False
        self.traces: list[dict[str, Any]] = []

    async def emit(self, kind: str, data: dict[str, Any], *, deliver: bool = True) -> None:
        async with self.lock:
            if self.terminal:
                raise RuntimeError("Run is already terminal")
            seq = self.seq + 1
            envelope = {"run_id": self.run_id, "seq": seq, "type": kind, "data": data}
            with self.sessions.begin() as session:
                if kind in TERMINAL:
                    run = session.get_one(Run, self.run_id)
                    run.status, run.result = data["status"], data
                elif kind == "plan_generated":
                    session.add(StoredPlan(run_id=self.run_id, payload=data))
                session.add(Event(run_id=self.run_id, seq=seq, payload=envelope))
            self.seq = seq
            self.terminal = kind in TERMINAL
            if kind == "node_completed":
                self.traces.append(data)
            logging.getLogger(__name__).info(
                "run_event", extra={"run_id": self.run_id, "seq": seq, "kind": kind}
            )
            if deliver and self.sink:
                await self.sink(kind, envelope)
