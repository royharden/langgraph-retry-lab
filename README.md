# LangGraph deterministic retry and checkpoint lab

A standalone synthetic document workflow using real LangGraph node retries and
`InMemorySaver`. No LLM, credentials, API client, listener, database or scheduler.

## Pinned source and setup

The October reference is LangGraph commit [ffc3336367e8139668d11e5f0b0e6def57e7c762](https://github.com/langchain-ai/langgraph/commit/ffc3336367e8139668d11e5f0b0e6def57e7c762).
At that commit the source versions are LangGraph 1.2.18, checkpoint 4.3.1,
prebuilt 1.1.1 and SDK 0.4.10. Their upstream [MIT license](https://github.com/langchain-ai/langgraph/blob/ffc3336367e8139668d11e5f0b0e6def57e7c762/LICENSE)
and component licenses apply to those dependencies. This repository contains
original lab code. The release version alone does not identify the exact source commit.

From this repository root, with Git, Python 3.12 and uv installed:

```powershell
$pin = 'ffc3336367e8139668d11e5f0b0e6def57e7c762'
git clone https://github.com/langchain-ai/langgraph.git ../langgraph-october-reference
git -C ../langgraph-october-reference checkout --detach $pin
if ($LASTEXITCODE -ne 0 -or (git -C ../langgraph-october-reference rev-parse HEAD) -ne $pin) {
    throw 'Could not verify the October reference'
}
uv venv --python 3.12 .venv
uv pip install --python .venv/Scripts/python.exe -r requirements-test.txt ../langgraph-october-reference/libs/checkpoint ../langgraph-october-reference/libs/sdk-py ../langgraph-october-reference/libs/prebuilt ../langgraph-october-reference/libs/langgraph
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
$env:LANGSMITH_TRACING = 'false'
$env:LANGCHAIN_TRACING_V2 = 'false'
$env:LANGCHAIN_TRACING = 'false'
.venv/Scripts/python.exe -m pytest -q
.venv/Scripts/python.exe graph.py
```

On macOS or Linux, use `.venv/bin/python` and shell `export` for the same
environment variables.

Provisioning may use public package indexes; tests require no network and deny
socket connect, DNS and bind before test modules import the runtime. Trace flags
are set to false in the application before LangChain imports and in tests.
Use a fresh process as above; passing custom tracing callbacks is outside this lab.
All environment changes are process-local. `requirements-test.txt` pins the
observed third-party environment; install the four local components together to
exercise the pinned source rather than a moving package-index release.

## Behavior and evidence

`memo-01` is invented text: `SYNTHETIC document. Retry safely!`, with irregular
whitespace. The fake normalization collapses whitespace and lowercases it to
`synthetic document. retry safely!`. Inputs accept any nonempty synthetic fixture
ID and text; the fixture dictionary provides one repeatable demo.

The graph is `START -> process -> END`. Its retry policy retries only the custom
`TransientError`, with two total attempts by default, zero initial/max interval,
backoff 1 and jitter false. The pinned runtime calls `time.sleep(0)` between
attempts; tests assert exactly that delay and reject jitter calls. There are no
positive timing waits or elapsed-time assertions.

The default script writes to the fake sink, then raises a transient error; the
second call succeeds. This simulates an ambiguous acknowledgment after a side
effect. A stable invocation ID is both the checkpoint thread ID and the sink's
deduplication key. The graph produces one successful state update; the sink has
one entry even though two calls reached it. Reusing the same ID with changed
input raises `ValueError`. Different IDs have independent scripts, attempt
counters, traces, checkpoints and sink entries.

`transient` fails before a write; `after_write` fails after it; `success` returns
normally. A script repeats its last outcome when consumed. The always-fail test
asserts the exact configured limit (including the initial attempt), then receives
`RetryExhausted` with invocation ID, attempts for that invocation call, a trace
snapshot and the original exception as its cause. Validation is observed once
at the node boundary and is never retried. Trace attempts are cumulative per ID,
including replay/resume, and successful results contain copied structured events.

Tests cover a checkpoint with pending work after exhaustion, `resume(id)` using
`graph.invoke(None, config)`, and completion without another logical sink entry.
They also check state isolation and result-update cardinality. The negative
control disables sink deduplication and verifies that the **same acceptance
assertion fails** with duplicate entries; pytest catches this expected assertion
so the normal suite stays green.

## Limits and upstream policy

The checkpointer, processor trace and fake sink all live in memory and **do not
survive process restart**. Creating a new lab loses them. Graph checkpointing
does not atomically commit the sink. This is application-level idempotence in a
single sequential process, not a durable recovery or exactly-once guarantee.
Concurrent calls on the same lab are outside scope. There is no production
side-effect integration or upstream runtime feature change.

API provenance: pinned `libs/langgraph/langgraph/types.py` (`RetryPolicy`),
`pregel/_retry.py` (matching, limits, zero-delay sleep), and
`libs/checkpoint/langgraph/checkpoint/memory/__init__.py` (`InMemorySaver`).
See official [fault tolerance](https://docs.langchain.com/oss/python/langgraph/fault-tolerance)
and [persistence](https://docs.langchain.com/oss/python/langgraph/persistence).
The [code contribution guide](https://docs.langchain.com/oss/python/contributing/code)
requires verified contributions; the [overview](https://docs.langchain.com/oss/python/contributing/overview)
describes issue triage. No CLA status is asserted. This independent local lab is
not an assigned upstream issue and creates no upstream issue, PR or contact.
