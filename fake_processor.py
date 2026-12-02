"""Synthetic fixtures and process-local side effects; no external services."""

from collections import defaultdict
from dataclasses import dataclass
from typing import Literal

Outcome = Literal["transient", "success", "after_write"]
FIXTURES = {"memo-01": "  SYNTHETIC   document.\n Retry   safely! "}


class TransientError(Exception):
    """Only this error qualifies for the graph's finite retry policy."""


@dataclass(frozen=True)
class SinkEntry:
    invocation_id: str
    fixture_id: str
    summary: str


class FakeSink:
    """Single-process, sequential idempotence, keyed by stable invocation ID."""

    def __init__(self, *, deduplicate: bool = True):
        self.deduplicate = deduplicate
        self.entries: list[SinkEntry] = []

    def write(self, entry: SinkEntry) -> bool:
        previous = next(
            (row for row in self.entries if row.invocation_id == entry.invocation_id),
            None,
        )
        if previous is not None:
            if previous != entry:
                raise ValueError("invocation ID already belongs to another operation")
            if self.deduplicate:
                return False
        self.entries.append(entry)
        return True


class FakeProcessor:
    """Repeat the last scripted outcome once the finite script is consumed."""

    def __init__(self, script: tuple[Outcome, ...] = ("after_write", "success")):
        if not script or any(x not in {"transient", "success", "after_write"} for x in script):
            raise ValueError("script must contain supported outcomes")
        self.script = script
        self.attempts: dict[str, int] = defaultdict(int)
        self.trace: dict[str, list[dict]] = defaultdict(list)
        self.inputs: dict[str, tuple[str, str]] = {}

    def process(self, invocation_id: str, fixture_id: str, text: str, sink: FakeSink) -> str:
        for name, value in (("invocation_id", invocation_id), ("fixture_id", fixture_id), ("text", text)):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a nonempty string")
        operation = (fixture_id, text)
        if invocation_id in self.inputs and self.inputs[invocation_id] != operation:
            raise ValueError("invocation ID already belongs to another input")
        self.inputs[invocation_id] = operation
        self.attempts[invocation_id] += 1
        attempt = self.attempts[invocation_id]
        outcome = self.script[min(attempt - 1, len(self.script) - 1)]
        event = {"invocation_id": invocation_id, "attempt": attempt, "outcome": outcome}
        self.trace[invocation_id].append(event)
        if outcome == "transient":
            raise TransientError("scripted failure before sink write")
        summary = " ".join(text.split()).lower()
        inserted = sink.write(SinkEntry(invocation_id, fixture_id, summary))
        event["sink_inserted"] = inserted
        if outcome == "after_write":
            raise TransientError("scripted failure after sink write")
        return summary
