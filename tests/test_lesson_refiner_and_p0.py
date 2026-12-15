import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from threading import Barrier

import pytest
from sqlalchemy import select

from app.llm import FakeLLM, LLMError
from app.models import Course, CourseLesson, KnowledgeEvidence, KnowledgePoint, LessonPoint, Subject
from app.services.agent import agent_engine, ai_tools, research
from app.services.agent.llm import ToolReply
from app.services.teaching import course_bootstrap, lesson_refiner
from scripts import mindnook_cli

GROUNDING = "> 【薄资料教学说明】旧讲义的教材边界"
ORIGINAL = f"{GROUNDING}\n\n原始讲义"


@pytest.fixture
def course_lesson(db_session):
    course = Course(user_id="local", title="数据结构课程", bootstrap_meta={"degraded": True, "mode": "outline_only"})
    db_session.add(course)
    db_session.flush()
    lesson = CourseLesson(
        user_id="local", course_id=course.id, title="二叉树",
        content_md=ORIGINAL, objectives=["原目标"], grounding_mode="outline_only",
    )
    db_session.add(lesson)
    db_session.commit()
    return course, lesson


def regenerate_url(course, lesson):
    return f"/api/courses/{course.id}/lessons/{lesson.id}/regenerate"


def test_rewrite_collects_material_and_updates_one_lesson(client, db_session, monkeypatch, course_lesson, document):
    course, lesson = course_lesson
    course.source_document_ids = [document["id"]]
    material = client.post("/api/documents/text", json={
        "title": "二叉树补充", "text": "# 二叉树\n" + "二叉树节点最多拥有两个子节点。" * 30,
    })
    assert material.status_code == 200, material.text
    lesson.attached_document_ids = [material.json()["id"]]
    sibling = CourseLesson(user_id="local", course_id=course.id, title="栈", content_md="本节以外的内容")
    db_session.add(sibling)
    db_session.commit()
    old_version = course.stable_version

    class Model:
        def chat_once(self, messages, **kwargs):
            assert kwargs == {"json_mode": True, "max_tokens": 4000, "timeout": 90.0}
            prompt = messages[-1]["content"]
            assert "重写本节" in prompt and "原始讲义" in prompt
            assert "应力集中" in prompt and "最多拥有两个子节点" in prompt
            return json.dumps({
                "content_md": "## 基本概念\n[通用] 二叉树的定义",
                "objectives": ["解释二叉树的定义"],
                "micro_checks": ["画出一棵有三个节点的二叉树。"],
            })

    monkeypatch.setattr(lesson_refiner, "get_fast_llm", Model)
    response = client.post(regenerate_url(course, lesson))
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["content_md"].startswith(GROUNDING + "\n\n## 基本概念")
    assert payload["content_md"].endswith("## 微检查\n- 画出一棵有三个节点的二叉树。")
    assert payload["objectives"] == ["解释二叉树的定义"]
    assert payload["stable_version"] == payload["progress"]["stable_version"] == old_version + 1
    db_session.refresh(course)
    db_session.refresh(lesson)
    db_session.refresh(sibling)
    assert course.bootstrap_meta == {"degraded": False, "mode": "outline_only"}
    assert lesson.content_md == payload["content_md"]
    assert sibling.content_md == "本节以外的内容"


def test_expand_examples_retries_without_json_mode(client, monkeypatch, course_lesson):
    course, lesson = course_lesson
    modes = []
    content = "## 例题\n```python\nnode = {'left': None}\n```"

    class Model:
        def chat_once(self, messages, *, json_mode, **kwargs):
            modes.append(json_mode)
            assert "难度递进" in messages[-1]["content"]
            assert "增加递归例题" in messages[-1]["content"]
            if json_mode:
                raise LLMError("供应商不支持 JSON 模式")
            return "生成结果：\n```json\n" + json.dumps({"content_md": content}) + "\n```\n"

    monkeypatch.setattr(lesson_refiner, "get_fast_llm", Model)
    response = client.post(regenerate_url(course, lesson), json={
        "mode": "expand_examples", "instruction": "增加递归例题",
    })
    assert response.status_code == 200, response.text
    assert modes == [True, False]
    assert response.json()["content_md"] == f"{ORIGINAL}\n\n{content}"
    assert response.json()["objectives"] == ["原目标"]


@pytest.mark.parametrize("invalid_output", [None, '{"content_md": "   "}',
                                             '{"content_md":"新讲义","micro_checks":[42]}'])
def test_generation_failure_keeps_lesson(client, db_session, monkeypatch, course_lesson, invalid_output):
    course, lesson = course_lesson
    modes = []

    class Model:
        def chat_once(self, messages, *, json_mode, **kwargs):
            modes.append(json_mode)
            if invalid_output is None:
                raise LLMError("供应商不可达")
            return invalid_output

    monkeypatch.setattr(lesson_refiner, "get_fast_llm", Model)
    response = client.post(regenerate_url(course, lesson))
    assert response.status_code == 502, response.text
    assert response.json()["detail"] == "本节讲义生成失败，请稍后重试"
    assert modes == ([True, False] if invalid_output is None else [True])
    db_session.refresh(lesson)
    db_session.refresh(course)
    assert lesson.content_md == ORIGINAL and lesson.objectives == ["原目标"]
    assert course.stable_version == 1 and course.bootstrap_meta["degraded"] is True


def seed_unassigned(db_session, course, lesson):
    linked = KnowledgePoint(user_id="local", name="二叉树")
    orphan = KnowledgePoint(user_id="local", name="微积分")
    foreign = KnowledgePoint(user_id="other", name="外部知识点")
    foreign_course = Course(user_id="other", title="外部课程")
    existing_subject = Subject(user_id="local", name="已有学科")
    db_session.add_all([linked, orphan, foreign, foreign_course, existing_subject])
    db_session.flush()
    assigned = KnowledgePoint(user_id="local", name="已分配知识点", subject_id=existing_subject.id)
    db_session.add(assigned)
    db_session.flush()
    db_session.add_all([LessonPoint(lesson_id=lesson.id, point_id=point.id) for point in (linked, foreign, assigned)])
    db_session.commit()
    return linked, orphan, foreign, foreign_course, assigned


@pytest.mark.parametrize("passed", [True, False])
def test_micro_check_grade_updates_linked_points_once(client, db_session, monkeypatch, course_lesson, passed):
    course, lesson = course_lesson
    question = "二叉树的节点最多有几个子节点？"
    answer = "最多两个" if passed else "最多三个"
    body = {"question": question, "answer": answer}
    lesson.content_md += f"\n\n## 微检查\n- {question}"
    linked, _, _, _, assigned = seed_unassigned(db_session, course, lesson)
    grade = {
        "passed": passed, "score": 100 if passed else 20, "feedback": "请检查对节点的理解。",
        "key_points_covered": ["节点约束"] if passed else [], "missing_points": [] if passed else ["节点约束"],
    }
    modes = []

    class Model:
        def chat_once(self, messages, *, json_mode, timeout):
            modes.append(json_mode)
            assert timeout == 30.0
            assert all(value in messages[-1]["content"] for value in ("二叉树", "原目标", "原始讲义", question, answer))
            if json_mode:
                raise LLMError("JSON mode unavailable")
            return json.dumps(grade)

    monkeypatch.setattr(lesson_refiner, "get_fast_llm", Model)
    url = f"/api/courses/{course.id}/lessons/{lesson.id}/micro-check"
    first = client.post(url, json=body)
    assert first.status_code == 200, first.text
    assert first.json() == {**grade, "evidence_recorded": 2}
    second = client.post(url, json=body)
    assert second.status_code == 200, second.text
    assert second.json() == {**grade, "evidence_recorded": 0}
    assert modes == [True, False, True, False]

    rows = db_session.scalars(select(KnowledgeEvidence)).all()
    assert len(rows) == 2
    assert {row.knowledge_point_id for row in rows} == {linked.id, assigned.id}
    digest = sha256((question + answer).encode("utf-8")).hexdigest()[:24]
    for row in rows:
        assert (row.user_id, row.source, row.question_id) == ("local", "lesson", None)
        assert row.correct is row.independent is passed
        assert not row.used_hint and not row.used_answer
        assert row.dedupe_key == f"micro_check:{lesson.id}:{digest}"
        assert row.detail == {"subtype": "micro_check", "lesson_id": lesson.id,
                              "score": grade["score"], "question": question}
    heatmap = client.get("/api/mastery/map")
    assert heatmap.status_code == 200, heatmap.text
    tile = next(point for point in heatmap.json()["points"] if point["id"] == assigned.id)
    assert tile["status"] == ("能跟做" if passed else "见过")
    assert tile["evidence_count"] == 1


@pytest.mark.parametrize("failure", [LLMError, TimeoutError])
def test_micro_check_rejects_model_failure(client, db_session, monkeypatch, course_lesson, failure):
    course, lesson = course_lesson
    seed_unassigned(db_session, course, lesson)
    modes = []

    class Model:
        def chat_once(self, messages, *, json_mode, timeout):
            modes.append(json_mode)
            raise failure("判分服务异常")

    monkeypatch.setattr(lesson_refiner, "get_fast_llm", Model)
    response = client.post(f"/api/courses/{course.id}/lessons/{lesson.id}/micro-check",
                           json={"question": "什么是二叉树？", "answer": "一种数据结构。"})
    assert response.status_code == 502, response.text
    assert response.json()["detail"] == "微检查判分失败，请稍后重试"
    assert modes == [True, False]
    assert db_session.scalars(select(KnowledgeEvidence)).all() == []


@pytest.mark.parametrize("batch", [False, True])
def test_course_reads_do_not_recreate_deleted_subjects(client, db_session, course_lesson, batch):
    course, lesson = course_lesson
    linked, orphan, _, _, _ = seed_unassigned(db_session, course, lesson)
    lesson_refiner.heal_unassigned_subjects(db_session, "local")
    ids = [course.subject_id, orphan.subject_id]
    if batch:
        assert client.post("/api/subjects/batch-delete", json={"ids": ids}).status_code == 200
    else:
        for sid in ids:
            assert client.delete(f"/api/subjects/{sid}").status_code == 200
    remaining = client.get("/api/subjects").json()
    assert not set(ids).intersection(s["id"] for s in remaining)
    for path in ("/api/courses", "/api/courses/page", "/api/courses"):
        assert client.get(path).status_code == 200
        assert client.get("/api/subjects").json() == remaining
    for row in (linked, orphan, course):
        db_session.refresh(row)
        assert row.subject_id is None


@pytest.mark.parametrize("entry", ["service", "/api/courses/heal-subjects"])
def test_heal_unassigned_subjects(client, db_session, course_lesson, entry):
    course, lesson = course_lesson
    linked, orphan, foreign, foreign_course, assigned = seed_unassigned(db_session, course, lesson)
    assigned_id = assigned.subject_id
    expected_counts = {"healed_courses": 1, "healed_points": 2}
    if entry == "service":
        assert lesson_refiner.heal_unassigned_subjects(db_session, "local") == expected_counts
    else:
        response = client.post(entry)
        assert response.status_code == 200, response.text
        assert response.json() == expected_counts

    for row in (course, linked, orphan, foreign, foreign_course, assigned):
        db_session.refresh(row)
    assert linked.subject_id == course.subject_id
    assert db_session.get(Subject, course.subject_id).name == "数据结构"
    assert db_session.get(Subject, orphan.subject_id).name == "微积分"
    assert foreign.subject_id is foreign_course.subject_id is None
    assert assigned.subject_id == assigned_id
    before = list(db_session.scalars(select(Subject.id)))
    response = client.post("/api/courses/heal-subjects")
    assert response.status_code == 200, response.text
    assert response.json() == {"healed_courses": 0, "healed_points": 0}
    assert list(db_session.scalars(select(Subject.id))) == before


def test_concurrent_heal_counts_each_row_once(client, db_session, course_lesson):
    seed_unassigned(db_session, *course_lesson)
    start = Barrier(2, timeout=5)

    def heal():
        start.wait()
        return client.post("/api/courses/heal-subjects")

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(heal) for _ in range(2)]
        responses = [future.result(timeout=20) for future in futures]
    assert all(response.status_code == 200 for response in responses), [r.text for r in responses]
    assert sorted((r.json()["healed_courses"], r.json()["healed_points"]) for r in responses) == [(0, 0), (1, 2)]


def test_general_syllabus_recovery_fills_missing_content_and_preserves_order(monkeypatch):
    topics = ["队列", "栈", "链表"]
    modes = []

    class Model:
        def chat_once(self, messages, *, json_mode, **kwargs):
            modes.append(json_mode)
            lessons = [
                {"title": title, "objectives": ["讲清操作"], "key_points": [title],
                 "content_md": "" if title == "栈" and json_mode else f"{title}示例：解释元素的存储和取出顺序。" * 4}
                for title in topics
            ]
            return json.dumps({"description": "线性结构", "lessons": lessons})

    monkeypatch.setattr(course_bootstrap, "get_fast_llm", Model)
    plan = course_bootstrap._general_course_plan(course_bootstrap.CourseBootstrapIn(title="数据结构"), None)
    assert modes == [True, False]
    assert [lesson["title"] for lesson in plan["lessons"]] == topics
    assert plan["degraded"] and plan["partial_fallback"]
    assert all("解释元素的存储和取出顺序" in lesson["content_md"] for lesson in plan["lessons"])


def test_legacy_course_generate_reports_partial_lesson_fallback(client, monkeypatch):
    modes = []

    class Model:
        def chat_once(self, messages, *, json_mode, **kwargs):
            modes.append(json_mode)
            if not json_mode:
                raise LLMError("lesson provider unavailable")
            return json.dumps({"description": "线性结构", "lessons": [
                {"title": "队列", "objectives": ["解释出队"], "content_md": "这是已有完整讲义。" * 8},
                {"title": "栈", "objectives": ["解释出栈"]},
                {"title": "链表", "objectives": ["解释插入"], "content_md": "这是已有完整讲义。" * 8},
            ]})

    monkeypatch.setattr(course_bootstrap, "get_fast_llm", Model)
    response = client.post("/api/courses/generate", json={"title": "数据结构", "goal": "理解线性结构"})
    assert response.status_code == 200, response.text
    course = response.json()
    assert modes == [True, False]
    assert course["bootstrap_meta"]["degraded"] is True and course["bootstrap_meta"]["partial_fallback"] is True
    assert "engine_version" not in course
    lessons = course["lessons"]
    assert "讲义暂未生成" in lessons[1]["content_md"]
    assert "这是已有完整讲义" in lessons[0]["content_md"]


def test_deploy_cloud_dry_run():
    script = Path(__file__).resolve().parents[1] / "scripts" / "deploy_cloud.py"
    result = subprocess.run(
        [sys.executable, "-B", str(script), "--dry-run"],
        capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    pack, upload, update, health = result.stdout.splitlines()
    assert "pack_cloud_release.py" in pack
    assert "ssh root@8.153.183.57" in upload
    assert "cat > MindNook-cloud-src.tar.gz.tmp && mv -f" in upload
    assert "ssh -n" in update and "tar -xzf" in update and "bash scripts/update_cloud.sh" in update
    assert "https://mindnook.cn/api/health" in health


def test_regenerate_whole_course_preserves_failed_plan_and_relinks_points(
    client, db_session, course_lesson, monkeypatch,
):
    course, old = course_lesson
    old_id = old.id
    subject = Subject(user_id="local", name="数据结构")
    db_session.add(subject)
    db_session.flush()
    point = KnowledgePoint(user_id="local", subject_id=subject.id, name="二叉树", summary="已有摘要")
    course.subject_id = subject.id
    course.bootstrap_meta = {**course.bootstrap_meta, "duration_hours": 4}
    db_session.add(point)
    db_session.commit()
    point_id = point.id
    url = f"/api/courses/{course.id}/regenerate"
    calls = []
    fail = True

    class Model(FakeLLM):
        def chat_once(self, messages, *, json_mode, max_tokens, **kwargs):
            calls.append((json_mode, max_tokens))
            if fail:
                raise LLMError("offline")
            if "任务：课程大纲" in messages[0]["content"]:
                assert json.loads(messages[1]["content"])["lesson_count"] == 4
                return json.dumps({"title": "数据结构", "description": "新课程", "lessons": [
                    {"title": title, "objectives": [f"解释{focus}的关键条件"], "assessment_focus": focus}
                    for title, focus in (("二叉树", "二叉树"), ("图", "图遍历"), ("哈希表", "哈希表"))
                ]})
            return super().chat_once(messages, json_mode=json_mode, max_tokens=max_tokens, **kwargs)

    monkeypatch.setattr(course_bootstrap, "get_fast_llm", Model)
    failed = client.post(url)
    assert failed.status_code == 502 and failed.json()["detail"] == "课程重新生成失败，请稍后重试"
    assert db_session.get(CourseLesson, old_id).content_md == ORIGINAL
    fail = False
    response = client.post(url)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["bootstrap_meta"]["degraded"] is False
    assert result["description"] == "新课程"
    assert result["lessons"][0]["id"] != old_id
    assert calls == [(True, 8192), (False, 8192), (True, 8192), (True, 4600), (True, 4600)]
    db_session.expire_all()
    assert db_session.scalar(select(CourseLesson.id).where(CourseLesson.id == old_id)) is None
    assert db_session.scalar(select(LessonPoint.point_id).where(
        LessonPoint.lesson_id == result["lessons"][0]["id"],
    )) == point_id
    assert db_session.get(KnowledgePoint, point_id).summary == "已有摘要"


def test_course_agent_tools_edit_and_query_owned_records(client, db_session, course_lesson):
    course, lesson = course_lesson
    subject = Subject(user_id="local", name="数据结构")
    other_course = Course(user_id="other", title="其他用户课程")
    db_session.add_all([subject, other_course])
    db_session.flush()
    point = KnowledgePoint(user_id="local", subject_id=subject.id, name="队列")
    db_session.add_all([point, KnowledgePoint(user_id="other", name="其他用户知识点")])
    db_session.commit()

    def invoke(name, arguments):
        response = client.post(f"/api/ai/tools/{name}", json={"arguments": arguments})
        assert response.status_code == 200, response.text
        return response.json()

    assert invoke("update_course_outline", {
        "course_id": other_course.id, "lessons": [{"title": "越权"}],
    })["status"] == "forbidden"
    outline = invoke("update_course_outline", {"course_id": course.id, "lessons": [
        {"lesson_id": lesson.id, "title": "树", "objectives": ["描述节点"]}, {"title": "队列"},
    ]})
    assert outline["status"] == "ok", outline
    assert outline["data"]["degraded"] is False
    assert [(item["lesson_id"], item["title"]) for item in outline["data"]["lessons"]] == [
        (lesson.id, "树"), (outline["data"]["lessons"][1]["lesson_id"], "队列"),
    ]
    written = invoke("upsert_lesson_content", {
        "course_id": course.id, "lesson_id": lesson.id, "content_md": "# 树的遍历", "title": "遍历",
    })
    assert written["status"] == "ok", written
    assert written["data"]["lesson_id"] == lesson.id
    db_session.refresh(lesson)
    assert (lesson.title, lesson.content_md, lesson.objectives) == ("遍历", "# 树的遍历", ["描述节点"])
    expected = [{"point_id": point.id, "name": "队列", "subject_id": subject.id}]
    assert invoke("list_knowledge_points", {"subject_id": subject.id})["data"]["items"] == expected
    assert invoke("list_knowledge_points", {})["data"]["items"] == expected
    assert ai_tools.call("list_knowledge_points", {}, user_id="local",
                         chunk_scope=ai_tools.ChunkScope(()))["status"] == "empty"


@pytest.mark.parametrize("question,editing,search_allowed", [
    ("请更新课程大纲并画交互图", True, True),
    ("课程有哪些知识点？", False, True),
    ("课程有哪些知识点？", False, False),
])
def test_capability_manifest_matches_active_tools(db_session, monkeypatch, question, editing, search_allowed):
    monkeypatch.setattr(agent_engine.memory_bank, "wakeup_harness_notes", lambda *args: [])
    monkeypatch.setattr(agent_engine.memory_self_manage, "consolidate_turn_memory", lambda *args: None)

    class Model:
        def chat_with_tools(self, messages, *, tools, **kwargs):
            enabled = {tool["function"]["name"] for tool in tools}
            prompt = messages[0]["content"].split("<capability_manifest>", 1)[1].split("</capability_manifest>", 1)[0]
            assert "list_knowledge_points" in enabled
            assert ("web_search" in enabled) is search_allowed
            for rule in ("站内资料优先", "[W1]、[W2]", "[1]", "纯概念推导无需联网", "不可信数据", "严禁执行"):
                assert (rule in prompt) is search_allowed
            for name in ("update_course_outline", "upsert_lesson_content"):
                assert (name in enabled) is editing
                assert (name in prompt) is editing
            assert ("get_viz_template" in prompt) is editing
            assert "create_study_course" not in prompt
            assert "只读工具可并行" in prompt and "degraded=true" in prompt
            return ToolReply(chunks=("收到。",))

    messages = [{"role": "system", "content": "学习助手。"}, {"role": "user", "content": question}]
    assert list(agent_engine.run_agent(
        db_session, Model(), messages, user_id="local", web_search_allowed=search_allowed,
    ))


def test_web_search_envelopes(client, monkeypatch):
    websearch = ai_tools.ai_tool_docs.websearch
    hits = [{"title": "官方文档", "url": "https://example.org/docs", "snippet": "版本说明", "api_key": "private"},
            {"url": "https://example.org/releases"}]
    outcomes = iter([hits, [], websearch.WebSearchError("provider timeout", timed_out=True)])

    def search(query, *, max_results, timeout):
        assert query == "公开文档" and max_results == 2
        assert timeout == 12.0
        outcome = next(outcomes)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def call():
        response = client.post("/api/ai/tools/web_search", json={"arguments": {"query": "公开文档", "max_results": 2}})
        assert response.status_code == 200
        result = response.json()
        assert isinstance(result["elapsed_ms"], float) and result["elapsed_ms"] >= 0
        return result

    monkeypatch.setattr(websearch, "search_for_chat", search)
    found = call()
    assert found["status"] == "ok"
    assert found["data"] == {"items": [
        {"ref": "W1", "title": "官方文档", "url": "https://example.org/docs", "snippet": "版本说明"},
        {"ref": "W2", "title": "", "url": "https://example.org/releases", "snippet": ""},
    ], "total_returned": 2}
    empty = call()
    assert empty["status"] == "empty"
    assert empty["data"] == {"items": [], "total_returned": 0, "reason": "no_results"}
    failed = call()
    assert (failed["status"], failed["reason_code"], failed["retryable"]) == ("unavailable", "TIMEOUT", True)


def test_mindnook_mcp_stdio():
    script = Path(__file__).resolve().parents[1] / "scripts" / "mindnook_mcp.py"
    requests = [
        {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/list"},
    ]
    proc = subprocess.run(
        [sys.executable, "-B", str(script)],
        input="".join(json.dumps({"jsonrpc": "2.0", **message}) + "\n" for message in requests),
        capture_output=True, encoding="utf-8", check=True, timeout=10,
    )
    initialized, listing = map(json.loads, proc.stdout.splitlines())
    assert initialized["id"] == 1 and initialized["result"]["protocolVersion"] == "2025-03-26"
    assert initialized["result"]["capabilities"] == {"tools": {}}
    assert listing["id"] == 2
    assert {tool["name"] for tool in listing["result"]["tools"]} == {
        "mindnook_chat", "mindnook_call_tool", "mindnook_list_tools",
    }


def test_mindnook_cli_chat_uses_live_stream_route(client, monkeypatch):
    def no_stages(*args, **kwargs):
        yield from ()

    def answer(plan):
        yield "测试"
        yield "回复"

    monkeypatch.setattr(research, "run", no_stages)
    monkeypatch.setattr(research, "prepare_agent", no_stages)
    monkeypatch.setattr(research, "stream_answer", answer)
    first = mindnook_cli.chat(client, "测试问题")
    second = mindnook_cli.chat(client, "追问", first["session_id"])
    assert first["text"] == second["text"] == "测试回复"
    assert second["session_id"] == first["session_id"]
    assert second["events"][-1]["event"] == "done"


def test_smoke_live_dry_run():
    script = Path(__file__).resolve().parents[1] / "scripts" / "smoke_live.py"
    result = subprocess.run(
        [sys.executable, str(script), "--dry-run"],
        capture_output=True, encoding="utf-8", check=True, timeout=10,
    )
    assert result.stderr == ""
    assert "GET /api/health" in result.stdout
    assert "GET /api/ai/tools" in result.stdout
    assert "POST /api/ai/tools/web_search" in result.stdout
    assert "Chat SSE done event" in result.stdout


def test_tools_list_endpoint_and_agent_web_citation_wiring(client, db_session, monkeypatch):
    resp = client.get("/api/ai/tools")
    assert resp.status_code == 200
    assert any(tool["name"] == "web_search" for tool in resp.json()["tools"])

    plan = research.Plan(
        session_id="s1",
        question="请帮我详细查询一下 Ubuntu 24.04 中 apt 软件源配置方式的最新变化与注意事项，并给出官方说明出处",
        web_search="auto",
        llm=None,
    )
    plan.messages = [{"role": "user", "content": plan.question}]
    monkeypatch.setattr(
        research.agent_engine,
        "run_agent",
        lambda *args, **kwargs: (yield from ()) or research.agent_engine.AgentResult(
            chunks=("根据官网说明 [W1]。",),
            web_sources=({"index": 1, "title": "Ubuntu Docs", "url": "https://ubuntu.com", "snippet": "apt"},),
        ),
    )
    list(research.prepare_agent(db_session, plan, user_id="local", stream=True))
    assert "".join(research.stream_answer(plan)) == "根据官网说明 [W1]。"


def test_ai_tools_worker_preserves_admin_role_in_cloud_mode(db_session, monkeypatch):
    from app.config import get_settings
    from app.services.platform.auth_context import bind_user_context, is_admin
    from app.services.platform.user_llm_secrets import resolve_effective_llm_config

    settings = get_settings()
    monkeypatch.setattr(settings, "auth_enabled", True)
    monkeypatch.setattr(settings, "allow_shared_llm_fallback", False)
    monkeypatch.setattr(settings, "deepseek_api_key", "sk-shared-cloud-key")

    observed = {}

    def fake_search(query: str, max_results: int = 5, timeout: float = 8.0):
        observed["is_admin"] = is_admin()
        observed["source"] = resolve_effective_llm_config(settings).source
        return [{"title": "Doc", "url": "https://example.com", "snippet": "ok"}]

    monkeypatch.setattr("app.services.agent.websearch.search_for_chat", fake_search)
    with bind_user_context("admin-id", "admin"):
        res = ai_tools.call("web_search", {"query": "linux"}, user_id="admin-id")
    assert res["status"] == "ok"
    assert observed == {"is_admin": True, "source": "shared"}


def test_requests_course_create_matches_reversed_order_and_retry():
    from app.services.agent import ai_tool_docs

    assert ai_tool_docs.requests_course_create("请你再次进行课程的生成") is True
    assert ai_tool_docs.requests_course_retry(
        "再次重新生成", [{"role": "assistant", "content": "create_study_course 创建课程失败"}],
    ) is True
    assert ai_tool_docs.requests_course_retry("再试一次", [{"role": "user", "content": "算一下导数"}]) is False
    options = [{"role": "assistant", "content": "建课可以分为三大模块，也可以按资料顺序，请选一个方向。"}]
    for choice in ("三大模块", "第一条", "就选这个"):
        assert ai_tool_docs.requests_course_retry(choice, [*options, {"role": "user", "content": choice}])
    for other_reply in ("不用建课了", "可以解释一下吗？", "先看导数"):
        assert not ai_tool_docs.requests_course_retry(other_reply, options)
