"""A real LangGraph runtime with a deterministic fake document processor."""

import os

# Process-local only; set before LangChain imports. Never enable tracing here.
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"
os.environ["LANGCHAIN_TRACING"] = "false"

from typing_extensions import TypedDict
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import RetryPolicy

from fake_processor import FIXTURES, FakeProcessor, FakeSink, TransientError


class DocumentState(TypedDict):
    invocation_id: str
    fixture_id: str
    text: str
    summary: str
    trace: list[dict]


class RetryExhausted(Exception):
    def __init__(self, invocation_id: str, attempts: int, trace: list[dict]):
        self.invocation_id = invocation_id
        self.attempts = attempts
        self.trace = trace
        super().__init__(f"{invocation_id}: transient retry limit reached after {attempts} attempts")


class RetryLab:
    """Own the checkpointer, processor and sink for one sequential lab session."""

    def __init__(self, processor: FakeProcessor | None = None,
                 sink: FakeSink | None = None, *, max_attempts: int = 2):
        if type(max_attempts) is not int or max_attempts < 1:
            raise ValueError("max_attempts must be a positive integer")
        self.processor = processor if processor is not None else FakeProcessor()
        self.sink = sink if sink is not None else FakeSink()
        self.checkpointer = InMemorySaver()
        builder = StateGraph(DocumentState)
        builder.add_node("process", self._process, retry_policy=RetryPolicy(
            max_attempts=max_attempts, initial_interval=0.0, max_interval=0.0,
            backoff_factor=1.0, jitter=False, retry_on=TransientError,
        ))
        builder.add_edge(START, "process")
        builder.add_edge("process", END)
        self.graph = builder.compile(checkpointer=self.checkpointer)

    def _process(self, state: DocumentState) -> dict:
        invocation_id = state["invocation_id"]
        summary = self.processor.process(
            invocation_id, state["fixture_id"], state["text"], self.sink,
        )
        return {"summary": summary, "trace": self._trace(invocation_id)}

    def _trace(self, invocation_id: str) -> list[dict]:
        return [dict(event) for event in self.processor.trace.get(invocation_id, [])]

    @staticmethod
    def config(invocation_id: str) -> dict:
        if not isinstance(invocation_id, str) or not invocation_id.strip():
            raise ValueError("invocation_id must be a nonempty string")
        return {"configurable": {"thread_id": invocation_id}, "callbacks": []}

    def _invoke(self, invocation_id: str, state: dict | None) -> dict:
        config = self.config(invocation_id)
        before = self.processor.attempts.get(invocation_id, 0)
        try:
            return self.graph.invoke(state, config)
        except TransientError as error:
            attempts = self.processor.attempts[invocation_id] - before
            raise RetryExhausted(invocation_id, attempts, self._trace(invocation_id)) from error

    def run(self, invocation_id: str, fixture_id: str, text: str) -> dict:
        return self._invoke(invocation_id, {
            "invocation_id": invocation_id, "fixture_id": fixture_id, "text": text,
        })

    def resume(self, invocation_id: str) -> dict:
        config = self.config(invocation_id)
        if not self.graph.get_state(config).next:
            raise ValueError("no pending checkpoint for this invocation")
        return self._invoke(invocation_id, None)


if __name__ == "__main__":
    import json

    print(json.dumps(RetryLab().run("demo-01", "memo-01", FIXTURES["memo-01"]), indent=2))
