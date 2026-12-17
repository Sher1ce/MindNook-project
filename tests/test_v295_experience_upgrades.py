"""v2.9.5 (Q1-Q9) 体验升级与长期记忆专项测试。"""
from __future__ import annotations

import base64
from datetime import timedelta
from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace

from PIL import Image
import pytest
from sqlalchemy import select

from app.routers.agent import chat as router_chat
from app.config import get_settings
from app.models import (
    AiNote, ChatDrill, ChatMessage, ChatSession, Course, CourseLesson, Document, LearningEvent,
    Question, Quiz, QuizAttempt, Subject, now,
)
from app.models.memory_models import LearnerMemory
from app.schemas.agent_actions import DraftArgs, RememberMemoryArgs, WorkspaceArgs
from app.services.agent import agent_actions, agent_engine, chat_images, chat_save, research, viz_templates, workspace
from app.services.platform import prompts
from app.services.wisdom import wisdom_router
from app.services.agent.ai_contract import ToolError
from app.services.agent.llm import ToolReply
from app.services.wisdom.wisdom_policy import select_pedagogical_action, serialize_tutor_brief
from app.models.wisdom_models import DocumentProfile, WisdomNode, WisdomObservation


def test_docker_followup_keeps_previous_turn_in_model_messages(db_session):
    question = "可以多讲一点吗"
    decision = select_pedagogical_action(reveal_allowed=True)
    brief = serialize_tutor_brief(
        route_and_action={"action": decision.action, "allow_answer_reveal": True},
        citations=[
            {"handle": f"[{index}]", "doc_title": "Docker 数据库笔记", "locator": f"第 {index} 节",
             "snippet": "Docker volumes persist PostgreSQL data across container restarts. " * 5}
            for index in range(1, 7)
        ],
    )
    previous_turn = [
        {"role": "user", "content": "你可以给我讲解一下docker数据库的有关知识吗"},
        {"role": "assistant", "content": "Docker 中可以运行 PostgreSQL。\n" + "用命名卷保存数据，让容器重建后仍能读到数据库。\n" * 80},
    ]
    followup = {"role": "user", "content": question}
    system = {"role": "system", "content": prompts.wisdom_chat_system("tutor", [], brief.text)}
    requests = []

    class RecordingLLM:
        def chat_with_tools(self, messages, **kwargs):
            requests.append(messages)
            return ToolReply(chunks=("我们展开讲 Docker 命名卷。",))

    list(agent_engine.run_agent(
        db_session, RecordingLLM(), [system, *previous_turn, followup], user_id="local", decision=decision,
    ))

    (messages,) = requests
    assert prompts.WISDOM_TUTOR_SYSTEM in messages[0]["content"]
    assert agent_engine._size(messages[0]["content"]) <= 10 * 1024
    assert messages[1:] == [*previous_turn, followup]


def test_docker_question_does_not_select_unrelated_calculus_subject_or_node(db_session):
    subject = Subject(user_id="local", name="高等数学")
    db_session.add(subject)
    db_session.flush()
    node = WisdomNode(user_id="local", subject_id=subject.id, node_key="chapter-1", title="第一章")
    document = Document(user_id="local", subject_id=subject.id, title="高等数学第一章", source_type="text", status="ready")
    db_session.add_all([node, document])
    db_session.flush()
    db_session.add(DocumentProfile(user_id="local", document_id=document.id, profile_status="ready"))
    db_session.commit()

    route = wisdom_router.route_wisdom(db_session, "local", "你可以给我讲解一下docker数据库的有关知识吗")
    assert route.subject_id is None
    assert route.selected_node_ids == []
    assert route.target_node_id is None and route.target_subskill_id is None
    assert route.brief.payload["route_and_action"]["subject_title"] == ""
    assert route.brief.payload["page_projection"]["focus_title"] == ""

    chapter = wisdom_router.route_wisdom(db_session, "local", "第一章讲什么")
    assert chapter.subject_id is None
    assert chapter.target_node_id == node.id


def test_q3_stage_chat_images_rotates_exif_orientation(tmp_path, monkeypatch):
    monkeypatch.setattr(chat_images, "ROOT_DIR", tmp_path)
    img = Image.new("RGB", (80, 40), color=(90, 140, 200))
    exif = Image.Exif()
    exif[274] = 6  # 需顺时针 90° / 逆时针 270° 扶正为 40x80
    buf = BytesIO()
    img.save(buf, format="JPEG", exif=exif)
    data_url = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

    staged = chat_images.stage_chat_images([data_url])
    assert len(staged) == 1
    with Image.open(Path(staged[0]["path"])) as loaded:
        assert loaded.size == (40, 80)
        assert loaded.getexif().get(274, 1) == 1


def test_q3_answer_reveal_unlocked_for_chat_and_locked_for_exam_or_hint(db_session, monkeypatch):
    subj = Subject(user_id="local", name="高等物理")
    db_session.add(subj)
    db_session.commit()

    captured_safe: list[bool] = []
    real_retrieve = wisdom_router.retrieve

    def spy_retrieve(*args, **kwargs):
        captured_safe.append(bool(kwargs.get("safe_chunks_only")))
        return real_retrieve(*args, **kwargs)

    monkeypatch.setattr(wisdom_router, "retrieve", spy_retrieve)

    normal = wisdom_router.route_wisdom(db_session, "local", "请推导简谐波公式", allow_answer_reveal=True)
    assert normal.decision.allow_answer_reveal is True
    assert captured_safe[-1] is False

    hint = wisdom_router.route_wisdom(db_session, "local", "先别直接讲，给个提示吧", allow_answer_reveal=True)
    assert hint.decision.allow_answer_reveal is False
    assert captured_safe[-1] is True

    quiz = Quiz(user_id="local", title="物理随堂测验")
    db_session.add(quiz)
    db_session.flush()
    db_session.add(QuizAttempt(
        user_id="local", quiz_id=quiz.id, mode="normal", status="in_progress", contract_version=1,
    ))
    db_session.commit()

    exam = wisdom_router.route_wisdom(db_session, "local", "请推导简谐波公式", allow_answer_reveal=True)
    assert exam.decision.allow_answer_reveal is False
    assert captured_safe[-1] is True


@pytest.mark.parametrize(("question", "intent"), [
    ("先别直接讲，给个提示吧", "ask_hint"),
    ("不要直接给我讲", "auto"),
    ("不用直接解释", "auto"),
    ("跳过诊断，给我个提示", "ask_hint"),
    ("给我提示", "ask_hint"),
    ("给点线索", "ask_hint"),
    ("直接给我讲", "direct_explain"),
])
def test_q1_student_intent_respects_negation_and_hint_priority(question, intent):
    assert wisdom_router.detect_student_intent(question) == intent


def test_q4_viz_templates_wave_and_memory_stack():
    wave = viz_templates.get_viz_template(None, "local", viz_templates.VizTemplateArgs(category="wave_motion")).data
    wave_html = wave["reference_html"]
    assert "$" not in wave_html
    assert 'class="num-input"' in wave_html
    assert "stroke-dasharray" in wave_html
    for marker in ("y₁", "y₂", "y = y₁ + y₂", "A₁", "A₂", "A合", "φ合", "pause()"):
        assert marker in wave_html

    stack = viz_templates.get_viz_template(None, "local", viz_templates.VizTemplateArgs(category="memory_stack")).data
    stack_html = stack["reference_html"]
    assert "$" not in stack_html
    assert 'class="code-pane"' in stack_html
    assert 'class="step-note"' in stack_html
    assert "返回地址" in stack_html and "SP" in stack_html


def test_q5_session_title_generation_and_sse_done_fields(client, db_session, monkeypatch):
    assert router_chat._fallback_session_title("你好！", "你好呀") == "日常交流"
    assert router_chat._fallback_session_title("！", "正文") != "！"
    assert router_chat._fallback_session_title("帮我解答一下这道题可以吗", "## 简谐波相量叠加\n正文") == "简谐波相量叠加"
    assert len(router_chat._fallback_session_title("长题干内容" * 12, "普通回答正文")) <= 20

    class SemanticLLM:
        def chat_once(self, messages, **kwargs):
            return "简谐波相量叠加详解"

        def chat_stream(self, messages, **kwargs):
            yield "## 简谐波合成\n"
            yield "我们用相量法把两个同频率简谐振动合成为一个。"

    assert router_chat._generate_session_title("波叠加怎么做", "内容", SemanticLLM()) == "简谐波相量叠加详解"

    monkeypatch.setattr(research, "get_llm", lambda: SemanticLLM())
    sess_res = client.post("/api/chat/sessions", json={})
    assert sess_res.status_code == 200, sess_res.text
    sid = sess_res.json()["id"]

    stream_res = client.post(
        f"/api/chat/sessions/{sid}/messages/stream",
        json={"content": "波的相量合成怎么看？", "web_search": "off"},
    )
    assert stream_res.status_code == 200, stream_res.text
    events = {}
    for block in stream_res.text.split("\n\n"):
        name, data = None, None
        for line in block.splitlines():
            if line.startswith("event: "):
                name = line[len("event: "):]
            elif line.startswith("data: "):
                data = json.loads(line[len("data: "):])
        if name:
            events[name] = data

    done = events["done"]
    assert done["message_id"]
    assert done["user_message_id"]
    assert done["session_title"] == "简谐波相量叠加详解"
    user_row = db_session.get(ChatMessage, done["user_message_id"])
    assert user_row is not None and user_row.role == "user"
    assert client.get(f"/api/chat/sessions/{sid}").json()["title"] == "简谐波相量叠加详解"


def test_q6_prompt_chip_and_general_chat_note(client, db_session):
    ok = agent_actions.suggest_workspace_actions(
        db_session,
        "local",
        WorkspaceArgs(
            kind="prompt",
            reason_code="follow_up_prompt",
            label="需要我整理成笔记吗？",
            prompt="请把刚才的重点整理成可打印笔记",
        ),
    )
    assert ok.data["item"]["route"] == "#prompt"
    assert ok.data["item"]["label"] == "需要我整理成笔记吗？"
    assert ok.data["item"]["prompt"] == "请把刚才的重点整理成可打印笔记"

    with pytest.raises(ToolError):
        agent_actions.suggest_workspace_actions(
            db_session,
            "local",
            WorkspaceArgs(kind="prompt", reason_code="follow_up_prompt", label="缺提示词", prompt=""),
        )
    with pytest.raises(ToolError):
        agent_actions.suggest_workspace_actions(
            db_session,
            "local",
            WorkspaceArgs(kind="prompt", reason_code="structured_reading", label="错原因码", prompt="整理笔记"),
        )

    out = agent_actions.save_note_or_card_draft(
        db_session,
        "local",
        DraftArgs(kind="note", title="相量法叠加笔记", content="## 相量合成\n同频率简谐波可用旋转矢量相减求相位差。"),
    )
    draft_id = out.data["draft_id"]
    ev_row = db_session.get(LearningEvent, draft_id)
    assert ev_row is not None and ev_row.kind == "note"
    assert ev_row.idempotency_key == f"agent-draft-note:{draft_id}" and "draft_id" not in ev_row.detail
    obs_row = db_session.scalar(select(WisdomObservation).where(WisdomObservation.origin_key == f"chat_draft:{draft_id}"))
    assert obs_row is not None and obs_row.origin_kind == "chat_save"
    archive = client.get("/api/notes/archive")
    assert archive.status_code == 200, archive.text
    assert any(item["id"] == draft_id and item["title"] == "相量法叠加笔记" for item in archive.json()["items"])
    assert ev_row.detail["text"] in workspace.read_file("对话笔记/相量法叠加笔记.md")
    db_session.commit()

    second = agent_actions.save_note_or_card_draft(
        db_session, "local", DraftArgs(kind="note", title="第二条笔记", content="另存一条对话笔记。"),
    )
    second_id = second.data["draft_id"]
    assert second_id != draft_id
    assert db_session.get(LearningEvent, second_id).kind == "note"
    assert db_session.query(AiNote).count() == 0


def test_q6_lesson_note_reuses_draft_and_records_separate_events(db_session):
    subject = Subject(user_id="local", name="大学物理")
    db_session.add(subject)
    db_session.flush()
    course = Course(user_id="local", subject_id=subject.id, title="波动", status="ready")
    db_session.add(course)
    db_session.flush()
    lesson = CourseLesson(user_id="local", course_id=course.id, order_index=1, title="相量", status="ready")
    db_session.add(lesson)
    db_session.commit()

    first = agent_actions.save_note_or_card_draft(
        db_session, "local", DraftArgs(kind="note", lesson_id=lesson.id, title="初稿", content="相量法。"),
    )
    second = agent_actions.save_note_or_card_draft(
        db_session, "local", DraftArgs(kind="note", lesson_id=lesson.id, title="修订稿", content="相量合成。"),
    )
    note_id = first.data["draft_id"]
    assert second.data["draft_id"] == note_id
    note = db_session.get(AiNote, note_id)
    assert note is not None and note.status == "draft" and note.title == "修订稿"
    assert note.content_json["markdown"] == "相量合成。"
    events = list(db_session.scalars(select(LearningEvent).where(LearningEvent.kind == "note")))
    assert len(events) == 2
    assert all(event.detail["draft_id"] == note_id for event in events)
    assert all(event.idempotency_key == f"agent-draft-note:{event.id}" for event in events)


def test_q7_long_term_memory_read_write_and_markdown_sync(client, db_session):
    subj = Subject(user_id="local", name="大学物理")
    db_session.add(subj)
    db_session.commit()

    first = agent_actions.remember_learner_memory(
        db_session,
        "local",
        RememberMemoryArgs(tier="core", title="讲解节奏偏好", summary="先讲核心思路，再询问是否需要完整推导"),
    )
    second = agent_actions.remember_learner_memory(
        db_session,
        "local",
        RememberMemoryArgs(tier="core", title="讲解节奏偏好", summary="先讲关键第一步，确认后再展示完整推导"),
    )
    assert first.data["memory_id"] == second.data["memory_id"]

    weak = agent_actions.remember_learner_memory(
        db_session,
        "local",
        RememberMemoryArgs(tier="subject", subject_id=subj.id, title="相量图夹角", summary="常把初相参考轴画错"),
    )
    assert db_session.query(LearnerMemory).filter_by(user_id="local", status="active").count() == 2

    md_text = workspace.read_file("记忆档案/长期学习记忆.md")
    assert "讲解节奏偏好" in md_text and "先讲关键第一步" in md_text
    assert "相量图夹角" in md_text and "常把初相参考轴画错" in md_text

    route = wisdom_router.route_wisdom(db_session, "local", "复习大学物理相量图", allow_answer_reveal=True)
    db_session.commit()
    brief = route.brief.payload
    assert any(p["title"] == "讲解节奏偏好" and "关键第一步" in p["summary"] for p in brief.get("learner_preferences", []))
    assert any(s.get("label") == "相量图夹角" and s.get("note") == "常把初相参考轴画错" for s in brief["learner_summary"])

    del_res = client.delete(f"/api/memories/{weak.data['memory_id']}")
    assert del_res.status_code == 200
    assert "相量图夹角" not in workspace.read_file("记忆档案/长期学习记忆.md")


def test_q9_delete_chat_message_truncates_and_respects_exam_lock(client, db_session):
    sess = ChatSession(user_id="local", title="撤回测试")
    db_session.add(sess)
    db_session.flush()
    t0 = now()
    msgs = [
        ChatMessage(session_id=sess.id, user_id="local", role="user", content="第一问", created_at=t0),
        ChatMessage(session_id=sess.id, user_id="local", role="assistant", content="第一答", created_at=t0 + timedelta(seconds=1)),
        ChatMessage(session_id=sess.id, user_id="local", role="user", content="第二问", created_at=t0 + timedelta(seconds=2)),
        ChatMessage(session_id=sess.id, user_id="local", role="assistant", content="第二答", created_at=t0 + timedelta(seconds=3)),
    ]
    db_session.add_all(msgs)
    db_session.flush()

    quiz = Quiz(user_id="local", title="测试卷")
    db_session.add(quiz)
    db_session.flush()
    q = Question(user_id="local", quiz_id=quiz.id, ordinal=1, type="single_choice", stem="1+1=?", options=["A.2"], answer="A")
    db_session.add(q)
    db_session.flush()
    drill = ChatDrill(
        user_id="local", message_id=msgs[1].id, question_id=q.id,
        expires_at=t0 + timedelta(hours=1), question_fingerprint="fp-q9",
    )
    db_session.add(drill)
    db_session.commit()

    res = client.delete(f"/api/chat/sessions/{sess.id}/messages/{msgs[0].id}?cascade=true")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["ok"] is True and body["deleted_count"] == 4
    assert body["deleted_ids"] == [m.id for m in msgs]
    assert client.get(f"/api/chat/sessions/{sess.id}/messages").json() == []
    db_session.expire_all()
    assert db_session.get(ChatDrill, drill.id).message_id is None

    kept = ChatMessage(session_id=sess.id, user_id="local", role="user", content="开考前消息")
    db_session.add(kept)
    db_session.add(QuizAttempt(user_id="local", quiz_id=quiz.id, mode="normal", status="in_progress", contract_version=1))
    db_session.commit()
    locked = client.delete(f"/api/chat/sessions/{sess.id}/messages/{kept.id}")
    assert locked.status_code == 409


@pytest.mark.parametrize("question,has_history,skips", [
    ("你好", False, True), ("我学不进去", False, True),
    ("整理成一份笔记", False, True), ("请记住我的偏好", False, True),
    ("为什么会这样？", True, True), ("继续", False, False),
    ("继续讲，最新版本是什么？", True, False), ("帮我整理成官网文档清单", True, False),
])
def test_research_classifies_non_search_followups(question, has_history, skips):
    assert research._is_non_search_followup(question, has_history) is skips
    assert not research._TOOL_INTENT.search("为什么会这样？")
    assert research._TOOL_INTENT.search("搞懂这个易错点")


def test_research_recent_query_context_and_rewrite_payload(db_session):
    session = ChatSession(user_id="local", title="Docker")
    db_session.add(session)
    db_session.flush()
    stamp = now()
    for index in range(5):
        db_session.add(ChatMessage(
            session_id=session.id, role="user" if index % 2 else "assistant",
            content=f"第{index}条" + "卷" * 200, created_at=stamp + timedelta(seconds=index),
        ))
    db_session.flush()

    context = research._recent_query_context(db_session, session.id)
    assert research._recent_query_context(db_session, None) == ""
    assert len(context) == 600
    lines = context.splitlines()
    assert [line.partition("卷")[0] for line in lines] == [
        "[user] 第1条", "[assistant] 第2条", "[user] 第3条", "[assistant] 第4条",
    ]
    assert len(lines[0].removeprefix("[user] ")) == 160

    payloads = []

    class RewriteLLM:
        def chat(self, messages, **kwargs):
            payloads.append(json.loads(messages[-1]["content"]))
            return '{"queries":["Docker 卷行为"]}'

    question = "它是怎么工作的？"
    assert research.rewrite_queries(question, RewriteLLM(), f"  {context}超长  ") == ["Docker 卷行为"]
    assert research.rewrite_queries(question, RewriteLLM(), "  ") == ["Docker 卷行为"]
    assert payloads == [{"question": question, "recent_context": context}, {"question": question}]


def test_research_run_skips_only_auto_followups_and_accepts_legacy_rewrite(db_session, monkeypatch):
    session = ChatSession(user_id="local", title="Docker")
    db_session.add(session)
    db_session.flush()
    db_session.add(ChatMessage(session_id=session.id, role="user", content="讲讲 Docker 卷"))
    db_session.commit()
    monkeypatch.setattr(get_settings(), "tavily_api_key", "test-key")
    model = object()
    monkeypatch.setattr(research, "get_llm", lambda: model)
    searches = []

    def fetch(plan, queries, *_):
        searches.append((plan.question, queries))
        yield {"stage": "web_search"}

    monkeypatch.setattr(research, "search_and_fetch", fetch)
    rewrites = []

    def rewrite(question, llm, recent_context):
        rewrites.append((question, llm, recent_context))
        return ["Docker 最新版本"]

    monkeypatch.setattr(research, "rewrite_queries", rewrite)
    for question in ("继续", "请整理成笔记", "请记住我的偏好"):
        plan = research.Plan(session.id, question)
        list(research.run(db_session, plan))
        assert plan.skip_reason == "not_needed"
    assert not searches and not rewrites

    question = "继续讲 Docker 的最新版本"
    list(research.run(db_session, research.Plan(session.id, question)))
    assert rewrites == [(question, model, "[user] 讲讲 Docker 卷")]
    assert searches == [(question, ["Docker 最新版本"])]

    monkeypatch.setattr(research, "rewrite_queries", lambda question, llm: ["旧版检索词"])
    for mode in ("fallback", "always"):
        plan = research.Plan(session.id, "继续", web_search=mode)
        list(research.run(db_session, plan))
        assert plan.search_query == "旧版检索词"
        assert plan.skip_reason is None
    assert searches[1:] == [("继续", ["旧版检索词"])] * 2


def test_followup_action_synthesis_and_guards(db_session, monkeypatch):
    extract = agent_actions.extract_followup_prompt_action
    offer = "这是关键一步。要不要我帮你把刚才的重点整理成一份笔记？"
    action = extract(db_session, offer, [])
    assert action == {
        "kind": "prompt", "target_id": None, "route": "#prompt", "reason_code": "follow_up_prompt",
        "label": "帮我整理成笔记存下来", "prompt": "好的，请帮我把刚才的重点整理成一份笔记草稿存下来",
    }
    assert extract(db_session, "顺便把这两个区别整理成复习卡？", [])["label"] == "帮我整理成复习卡"
    assert extract(db_session, "想不想我给你汇总成知识点清单？", [])["label"] == "帮我整理成知识点"
    assert extract(db_session, offer + "正文" * 145, []) is None
    assert extract(db_session, offer, [action]) is None
    assert extract(db_session, offer, [{"kind": "courses"}] * 3) is None
    for allow, name in (
        (False, "DIRECT_EXPLAIN"), (True, "DIAGNOSE_STEP"), (True, "SCAFFOLD_HINT"),
        (True, "MICRO_VERIFY"), (True, "CONTRAST_DRILL"),
    ):
        route = SimpleNamespace(wisdom_active=True, decision=SimpleNamespace(allow_answer_reveal=allow, action=name))
        assert extract(db_session, offer, [], route) is None
    monkeypatch.setattr(agent_actions.exam_mode, "active_for", lambda _: object())
    assert extract(db_session, offer, []) is None


@pytest.mark.parametrize("stream", [False, True])
def test_followup_actions_reach_chat_clients_without_agent(client, monkeypatch, stream):
    answer = "因为命名卷独立于容器。要不要我帮你整理成笔记？"

    class TextLLM:
        def chat(self, messages, **kwargs):
            return answer

        def chat_stream(self, messages, **kwargs):
            yield answer

    monkeypatch.setattr(router_chat, "get_llm", TextLLM)
    monkeypatch.setattr(research, "get_llm", TextLLM)
    monkeypatch.setattr(agent_engine, "run_agent", pytest.fail)
    session = client.post("/api/chat/sessions", json={}).json()
    path = f"/api/chat/sessions/{session['id']}/messages"
    seed = client.post(path, json={"content": "什么是命名卷？"})
    assert seed.status_code == 200, seed.text
    response = client.post(path + ("/stream" if stream else ""), json={"content": "为什么会这样？"})
    assert response.status_code == 200, response.text
    history = client.get(path)
    assert history.status_code == 200, history.text
    stored = history.json()[-1]
    action = stored["agent_actions_json"]
    assert action["message_id"] == stored["id"] and action["items"][0]["kind"] == "prompt"
    if stream:
        events = {
            event.removeprefix("event: "): json.loads(data.removeprefix("data: "))
            for event, data in (block.splitlines() for block in response.text.strip().split("\n\n"))
        }
        assert events["meta"]["skip_reason"] == "off"
        assert events["actions"].pop("seq") < events["done"]["seq"]
        assert events["actions"].pop("turn_id") == events["done"]["turn_id"]
        assert events["actions"] == action and events["done"]["message_id"] == stored["id"]
        assert stored["web_search_skipped_reason"] == "off"
    else:
        assert response.json()["assistant_message"]["agent_actions_json"] == action


def test_chat_save_workspace_cleans_latex_filename(tmp_path, monkeypatch):
    monkeypatch.setattr(workspace, "ROOT_DIR", tmp_path)
    safe = "极限：sin_2x-2x比x3_型解法"
    chat_save._sync_workspace(r"极限：$\frac{\sin 2x-2x}{x^3}$ 型解法", "保留正文公式 $x^3$。")
    assert workspace.list_files() == [f"对话笔记/{safe}.md"]
    assert workspace.read_file(f"对话笔记/{safe}.md") == f"# {safe}\n\n保留正文公式 $x^3$。"
    assert chat_save._clean_filename_title(r"$\frac{\frac{a}{b}}{\mathbf{c}}$") == "a比b比c"
    assert chat_save._clean_filename_title(". __ $$") == "对话笔记"
