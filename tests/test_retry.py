import pytest

from fake_processor import FIXTURES, FakeProcessor, FakeSink, TransientError
from graph import RetryExhausted, RetryLab

TEXT = FIXTURES["memo-01"]
EXPECTED = "synthetic document. retry safely!"


def assert_single_logical_output(lab, invocation_id="op-1"):
    entries = [row for row in lab.sink.entries if row.invocation_id == invocation_id]
    assert len(entries) == 1, "duplicate logical sink output"
    assert entries[0].summary == EXPECTED


def test_transient_after_write_then_success():
    lab = RetryLab()
    result = lab.run("op-1", "memo-01", TEXT)
    assert result["summary"] == EXPECTED
    assert lab.processor.attempts == {"op-1": 2}
    assert result["trace"] == [
        {"invocation_id": "op-1", "attempt": 1, "outcome": "after_write", "sink_inserted": True},
        {"invocation_id": "op-1", "attempt": 2, "outcome": "success", "sink_inserted": False},
    ]
    assert_single_logical_output(lab)


def test_no_duplicate_successful_graph_update():
    lab = RetryLab()
    updates = list(lab.graph.stream(
        {"invocation_id": "stream-1", "fixture_id": "memo-01", "text": TEXT},
        lab.config("stream-1"), stream_mode="updates",
    ))
    assert len(updates) == 1
    assert updates[0]["process"]["summary"] == EXPECTED


@pytest.mark.parametrize("limit", [1, 2, 3])
def test_always_fail_stops_at_limit(limit):
    lab = RetryLab(FakeProcessor(("transient",)), max_attempts=limit)
    with pytest.raises(RetryExhausted) as caught:
        lab.run("fail-1", "memo-01", TEXT)
    assert caught.value.attempts == limit
    assert caught.value.invocation_id == "fail-1"
    assert isinstance(caught.value.__cause__, TransientError)
    assert len(caught.value.trace) == limit
    assert lab.processor.attempts["fail-1"] == limit
    assert lab.sink.entries == []
    assert lab.graph.get_state(lab.config("fail-1")).next == ("process",)


@pytest.mark.parametrize("text", ["", " \n ", None, 42])
def test_validation_is_not_retried(text, monkeypatch):
    lab = RetryLab()
    calls = []
    original = lab.processor.process

    def observe(*args):
        calls.append(1)
        return original(*args)

    monkeypatch.setattr(lab.processor, "process", observe)
    with pytest.raises(ValueError, match="text"):
        lab.run("invalid-1", "memo-01", text)
    assert calls == [1]
    assert lab.processor.attempts == {}
    assert lab.sink.entries == []


def test_ids_are_isolated_and_replay_is_idempotent():
    lab = RetryLab()
    first = lab.run("op-1", "memo-01", TEXT)
    second = lab.run("op-2", "memo-01", " OTHER   synthetic TEXT ")
    replay = lab.run("op-1", "memo-01", TEXT)
    assert second["summary"] == "other synthetic text"
    assert replay["summary"] == first["summary"] == EXPECTED
    assert lab.processor.attempts == {"op-1": 3, "op-2": 2}
    assert len(lab.sink.entries) == 2
    assert_single_logical_output(lab)
    assert first["trace"][-1]["attempt"] == 2  # copied result stays unchanged
    for invocation_id, summary in (("op-1", EXPECTED), ("op-2", "other synthetic text")):
        snapshot = lab.graph.get_state(lab.config(invocation_id))
        assert snapshot.values["summary"] == summary
        assert snapshot.values["invocation_id"] == invocation_id
        assert snapshot.next == ()


def test_id_reuse_with_changed_input_is_rejected():
    lab = RetryLab()
    lab.run("op-1", "memo-01", TEXT)
    with pytest.raises(ValueError, match="another input"):
        lab.run("op-1", "memo-01", "different")
    assert lab.processor.attempts["op-1"] == 2
    assert_single_logical_output(lab)


def test_checkpoint_resume_after_exhaustion():
    lab = RetryLab(FakeProcessor(("after_write", "transient", "success")))
    with pytest.raises(RetryExhausted) as caught:
        lab.run("op-1", "memo-01", TEXT)
    assert caught.value.attempts == 2
    assert_single_logical_output(lab)
    result = lab.resume("op-1")
    assert result["summary"] == EXPECTED
    assert lab.processor.attempts["op-1"] == 3
    assert result["trace"][-1]["sink_inserted"] is False
    assert_single_logical_output(lab)
    assert len(list(lab.graph.get_state_history(lab.config("op-1")))) >= 3
    with pytest.raises(ValueError, match="no pending"):
        RetryLab().resume("op-1")  # new lab loses all in-memory checkpoints


def test_disabling_deduplication_breaks_the_acceptance_assertion():
    lab = RetryLab(sink=FakeSink(deduplicate=False))
    lab.run("op-1", "memo-01", TEXT)
    with pytest.raises(AssertionError, match="duplicate logical sink output"):
        assert_single_logical_output(lab)
    assert len(lab.sink.entries) == 2


def test_retry_delay_is_zero_and_jitter_unused(monkeypatch):
    import langgraph.pregel._retry as retry

    delays = []
    monkeypatch.setattr(retry.time, "sleep", delays.append)

    def unexpected_jitter(*args):
        pytest.fail("jitter must be disabled")

    monkeypatch.setattr(retry.random, "uniform", unexpected_jitter)
    RetryLab().run("op-1", "memo-01", TEXT)
    assert delays == [0.0]


@pytest.mark.parametrize("limit", [0, -1, True, 1.5])
def test_invalid_limits(limit):
    with pytest.raises(ValueError, match="positive integer"):
        RetryLab(max_attempts=limit)
