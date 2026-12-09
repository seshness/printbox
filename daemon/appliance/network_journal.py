"""Durable, credential-free metadata for a single NetworkManager transaction."""

import json
import os
import re
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from uuid import UUID


@dataclass(frozen=True)
class Transaction:
    candidate: str
    previous: str | None
    phase: str = "pending"
    checkpoint: str | None = None
    bus_id: str | None = None
    owner: str | None = None


class Journal:
    def __init__(self, path: Path):
        self.path = path

    def read(self) -> Transaction | None:
        try:
            with self.path.open("rb") as stream:
                data = stream.read(2049)
        except FileNotFoundError:
            return None
        try:
            if len(data) > 2048:
                raise ValueError
            tx = Transaction(**json.loads(data))
            if str(UUID(tx.candidate)) != tx.candidate:
                raise ValueError
            if tx.previous is not None and (
                str(UUID(tx.previous)) != tx.previous or tx.previous == tx.candidate
            ):
                raise ValueError
            if tx.phase not in ("pending", "committed"):
                raise ValueError
            if tx.checkpoint is None:
                if tx.owner is not None or tx.bus_id is not None or tx.phase == "committed":
                    raise ValueError
            elif not (
                re.fullmatch(r"/org/freedesktop/NetworkManager/Checkpoint/[0-9]+", tx.checkpoint)
                and re.fullmatch(r"[0-9a-f]{32}", tx.bus_id)
                and re.fullmatch(r":[0-9]+\.[0-9]+", tx.owner)
            ):
                raise ValueError
            return tx
        except (ValueError, TypeError, AttributeError, RecursionError):
            raise OSError("invalid Wi-Fi transaction journal") from None

    def write(self, tx: Transaction) -> None:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="ascii", dir=self.path.parent,
            prefix=f".{self.path.name}.", delete=False,
        ) as stream:
            temp = Path(stream.name)
            try:
                json.dump(asdict(tx), stream, separators=(",", ":"))
                stream.flush()
                os.fsync(stream.fileno())
                os.replace(temp, self.path)
                self._sync_directory()
            finally:
                temp.unlink(missing_ok=True)

    def clear(self) -> None:
        self.path.unlink(missing_ok=True)
        self._sync_directory()

    def _sync_directory(self) -> None:
        directory = os.open(self.path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
