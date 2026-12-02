from threading import Barrier, Event
from time import monotonic, sleep
from types import SimpleNamespace

import pytest

from app.llm import LLMClient
from app.services.agent import research_web
from app.services.teaching import teaching


@pytest.fixture
def web_batch(monkeypatch):
    urls = [f"https://example.com/{index}" for index in range(5)]
    monkeypatch.setattr(research_web.websearch, "search_for_chat", lambda *args: [{"url": url} for url in urls])
    plan = SimpleNamespace(question="应力集中", web_searches=0, pages_read=0, skip_reason=None)
    return urls, plan


@pytest.mark.parametrize("fail_middle", [False, True])
def test_fetch_runs_concurrently_and_merges_by_search_rank(monkeypatch, web_batch, fail_middle):
    urls, plan = web_batch
    delays = dict(zip(urls[:3], (0.30, 0.24, 0.20)))
    started = Barrier(3, timeout=2)

    def fetch(url, *, timeout):
        started.wait()
        sleep(delays[url])
        if fail_middle and url == urls[1]:
            raise RuntimeError("页面不可读")
        return {"text": "应力集中是局部应力增大的现象，与结构的几何条件有关。"}

    monkeypatch.setattr(research_web.websearch, "fetch_page", fetch)
    begin = monotonic()
    events = list(research_web.search_and_fetch(plan, ["应力"], lambda: True, lambda: 1))
    assert monotonic() - begin < sum(delays.values()) * 0.85
    expected = [urls[0], urls[2]] if fail_middle else urls[:3]
    assert [source["url"] for source in plan.sources] == expected
    assert plan.pages_read == len(expected) and plan.skip_reason is None
    assert [(event["page"], event["total"]) for event in events if event["stage"] == "fetch"] == [
        (1, 3), (2, 3), (3, 3),
    ]


def test_fetch_deadline_does_not_wait_for_stuck_top_result(monkeypatch, web_batch):
    urls, plan = web_batch
    release = Event()
    started = Event()
    monkeypatch.setattr(research_web, "FETCH_TIMEOUT", 0.15)

    def fetch(url, *, timeout):
        if url == urls[0]:
            started.set()
            release.wait(2)
        return {"text": "应力集中是局部应力增大的现象，与结构的几何条件有关。"}

    monkeypatch.setattr(research_web.websearch, "fetch_page", fetch)
    try:
        begin = monotonic()
        list(research_web.search_and_fetch(plan, ["应力"], lambda: True, lambda: 1))
        assert started.is_set() and monotonic() - begin < 0.75
        assert [source["url"] for source in plan.sources] == urls[1:3]
    finally:
        release.set()


@pytest.fixture
def teaching_block(monkeypatch):
    monkeypatch.setattr(teaching.analogies, "teaching_analogies", lambda db, block: [])
    return SimpleNamespace(
        id="block", title="应力集中", order_index=0, teaching_md="", questions=[],
        content_md="应力集中是局部应力增大的现象。几何形状变化会影响局部应力分布。",
    )


def _install_provider(monkeypatch, create):
    llm = LLMClient.__new__(LLMClient)
    llm.model = "test"
    llm.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(teaching, "get_llm", lambda: llm)


@pytest.mark.parametrize("bad_format_first", [False, True])
def test_teaching_repair_and_service_errors_share_three_provider_attempts(
    monkeypatch, teaching_block, bad_format_first,
):
    calls = []
    monkeypatch.setattr(teaching, "RETRY_BACKOFF_SECONDS", (0.04, 0.06))

    def create(**kwargs):
        calls.append(kwargs)
        if bad_format_first and len(calls) == 1:
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="bad JSON"))], usage=None,
            )
        raise OSError("供应商持续不可用")

    _install_provider(monkeypatch, create)
    begin = monotonic()
    result = teaching.generate_block_teaching(
        None, teaching_block, None, plan=teaching.MEDIUM_PLAN, depth="standard",
    )
    assert monotonic() - begin < 0.75
    assert len(calls) == 3
    timeouts = [call["timeout"] for call in calls]
    assert 0 < timeouts[2] <= timeouts[1] <= timeouts[0] <= teaching.TEACHING_TIMEOUT
    assert timeouts[2] < timeouts[0]
    assert result["degraded"] and result["questions"] == []
    assert teaching_block.content_md in result["lecture_md"]


def test_teaching_deadline_degrades_even_if_provider_ignores_timeout(monkeypatch, teaching_block):
    release = Event()
    calls = []
    monkeypatch.setattr(teaching, "TEACHING_TIMEOUT", 0.15)

    def create(**kwargs):
        calls.append(kwargs)
        release.wait(2)
        raise OSError("供应商阻塞")

    _install_provider(monkeypatch, create)
    try:
        begin = monotonic()
        result = teaching.generate_block_teaching(
            None, teaching_block, None, plan=teaching.MEDIUM_PLAN, depth="standard",
        )
        assert monotonic() - begin < 0.75
        assert len(calls) == 1 and 0 < calls[0]["timeout"] <= 0.150001
        assert result["degraded"] and len(result["checkpoints"]) == 2
    finally:
        release.set()


@pytest.mark.parametrize("expired", [False, True])
def test_rewrites_share_one_budget_across_questions(monkeypatch, teaching_block, expired):
    calls = []

    def create(**kwargs):
        calls.append(kwargs)
        raise OSError("改写服务不可用")

    _install_provider(monkeypatch, create)
    questions = [
        {"id": str(index), "type": "short_answer", "stem": "什么是应力集中？",
         "answer": "局部应力增大"}
        for index in range(4)
    ]
    checked = teaching.self_check_questions(
        teaching_block, teaching_block.content_md, questions,
        deadline=monotonic() - 1 if expired else None,
    )
    assert len(calls) == (0 if expired else 2)
    assert len(checked) == len(questions)
    assert all(teaching.is_open_question(question) for question in checked)
    assert all(question["meta"]["self_check"]["fallback_used"] for question in checked)
