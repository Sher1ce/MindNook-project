import json
from threading import Barrier, Event, Lock, get_ident
from time import perf_counter, sleep

import pytest

from app.config import Settings, get_settings
from app.llm import FakeLLM, LLMNotConfigured, get_fast_llm, get_llm
from app.services.materials import archive, classify
from app.services.platform import prompts
from app.services.agent import research
from test_archive import material as material
from test_archive import source_chunks
from test_archive import subject as subject


@pytest.mark.parametrize("fast_model,expected", [("  fast-model  ", "fast-model"), ("", "main"), ("  ", "main")])
def test_fast_model_selection(monkeypatch, fast_model, expected):
    monkeypatch.delenv("TESTING")
    monkeypatch.setenv("DEEPSEEK_FAST_MODEL", fast_model)
    settings = get_settings()
    monkeypatch.setattr(settings, "deepseek_fast_model", Settings(_env_file=None).deepseek_fast_model)
    monkeypatch.setattr(settings, "deepseek_model", "main")
    monkeypatch.setattr(settings, "deepseek_api_key", "offline-key")
    assert get_fast_llm().model == expected
    assert get_llm().model == "main"


def test_fast_model_testing_and_missing_key(monkeypatch):
    assert isinstance(get_fast_llm(), FakeLLM)
    monkeypatch.delenv("TESTING")
    with pytest.raises(LLMNotConfigured):
        get_fast_llm()


@pytest.mark.parametrize("override", [False, True])
def test_classify_model_route(client, subject, monkeypatch, override):
    class Classifier:
        def chat(self, messages, **kwargs):
            assert messages[0]["content"] == prompts.CLASSIFY
            return json.dumps({"subject_id": subject["id"], "confidence": 0.81})

    def forbidden():
        pytest.fail("fast model called despite get_llm override")

    monkeypatch.setattr(classify, "get_fast_llm", forbidden if override else Classifier)
    if override:
        monkeypatch.setattr(classify, "get_llm", Classifier)
    response = client.post("/api/classify", json={"text": "求极限"})
    assert response.status_code == 200, response.text
    assert response.json()["subject_id"] == subject["id"]
    assert response.json()["confidence"] == 0.81


@pytest.mark.parametrize("override", [False, True])
def test_rewrite_model_route(db_session, monkeypatch, override):
    class Rewriter:
        def chat(self, messages, **kwargs):
            assert messages[0]["content"] == prompts.RESEARCH_QUERY
            return json.dumps({"queries": ["Taylor series remainder"]})

    def forbidden():
        pytest.fail("fast model called despite get_llm override")

    monkeypatch.setattr(get_settings(), "tavily_api_key", "offline-key")
    monkeypatch.setattr(research, "get_fast_llm", forbidden if override else Rewriter)
    monkeypatch.setattr(research, "search_and_fetch", lambda *_: iter(()))
    if override:
        monkeypatch.setattr(research, "get_llm", Rewriter)
    plan = research.Plan(None, "如何估计泰勒级数的余项？", web_search="force")
    assert research.rewrite_queries(plan.question) == ["Taylor series remainder"]
    assert list(research.run(db_session, plan))[-1]["stage"] == "generate"
    assert plan.search_query == "Taylor series remainder"
    assert isinstance(plan.llm, Rewriter if override else FakeLLM)


def test_archive_parallel_batches_checkpoint_in_source_order(subject, material, db_session, monkeypatch):
    source_chunks(db_session, material, [archive.BATCH_CHARS] * 4)
    job = archive.create_job(db_session, "local", subject["id"])
    owner_thread = get_ident()
    runner_threads = set()
    checkpoints, started, finished = [], {}, []
    first_wave = Barrier(3)
    second_finished = Event()
    lock = Lock()
    delay = 0.20
    active = peak = 0
    save = archive._checkpoint
    call = archive._call

    def checkpoint(db, job_id, progress, stage, result):
        assert get_ident() == owner_thread
        if stage == "② 分段摘要":
            checkpoints.append([batch["points"][0] for batch in result["batches"]])
        return save(db, job_id, progress, stage, result)

    def check_model(llm, prompt, payload, schema, **kwargs):
        if prompt == prompts.ARCHIVE_BATCH:
            assert isinstance(llm, BatchModel)
            with lock:
                runner_threads.add(get_ident())
        else:
            assert type(llm) is FakeLLM
            assert get_ident() == owner_thread
            if prompt == prompts.ARCHIVE_DOC:
                assert payload["batches"] == [["1"], ["2"], ["3"], ["4"]]
        return call(llm, prompt, payload, schema, **kwargs)

    class BatchModel:
        def chat(self, messages, **kwargs):
            nonlocal active, peak
            assert messages[0]["content"] == prompts.ARCHIVE_BATCH
            ordinal = json.loads(messages[1]["content"])["chunks"][0]["ordinal"]
            with lock:
                started[ordinal] = perf_counter()
                active += 1
                peak = max(peak, active)
            if ordinal <= 3:
                first_wave.wait(timeout=3)
            sleep(delay)
            if ordinal == 1:
                assert second_finished.wait(timeout=3)
            with lock:
                finished.append((ordinal, perf_counter()))
                active -= 1
            if ordinal == 2:
                second_finished.set()
            return json.dumps({"points": [str(ordinal)]})

    monkeypatch.setattr(archive, "get_fast_llm", BatchModel)
    monkeypatch.setattr(archive, "_checkpoint", checkpoint)
    monkeypatch.setattr(archive, "_call", check_model)
    archive.run_job(job.id)
    db_session.refresh(job)
    assert job.status == "ready", job.error
    assert peak == 3 and len(runner_threads) == 3 and owner_thread not in runner_threads
    assert [ordinal for ordinal, _ in finished].index(2) < [ordinal for ordinal, _ in finished].index(1)
    parallel_elapsed = finished[-1][1] - min(started.values())
    assert parallel_elapsed < 0.85 * 4 * delay
    expected = ["1", "2", "3", "4"]
    assert checkpoints == [expected[:size] for size in range(5)]
    assert [batch["points"][0] for batch in job.result["batches"]] == expected
