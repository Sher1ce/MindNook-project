"""批次 B：极简建课与薄资料教学（拍目录/报书名 + 历年真题反推考纲 + 随学随拍 Just-in-Time Grounding）全链路测试。"""
from concurrent.futures import ThreadPoolExecutor
import json
from threading import Barrier
from contextlib import nullcontext

import pytest
from sqlalchemy import select

from app.llm import FakeLLM, LLMNotConfigured
from app.models import Course, CourseLesson, KnowledgePoint, KnowledgePrerequisite, LessonPoint, Subject
from app.services.teaching import course_bootstrap
from app.services.agent import research


def test_bootstrap_concurrent_requests_replay_one_course(client, db_session, monkeypatch):
    # Exercise the database race independently of single-worker admission.
    from app.services.teaching import course_generation
    monkeypatch.setattr(course_generation, "heavy_work_slot", lambda operation: nullcontext())
    rendezvous = Barrier(2, timeout=10)

    class SynchronizedModel:
        def chat_once(self, *args, **kwargs):
            rendezvous.wait()
            raise LLMNotConfigured("使用本地大纲")

    monkeypatch.setattr(course_bootstrap, "get_llm", SynchronizedModel)
    request = {"request_id": "boot-concurrent", "toc_text": "第一章 极限\n第二章 导数"}
    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = [pool.submit(client.post, "/api/courses/bootstrap", json=request) for _ in range(2)]
        responses = [result.result(timeout=20) for result in pending]

    assert all(response.status_code == 200 for response in responses), [r.text for r in responses]
    first, second = [response.json() for response in responses]
    assert first["id"] == second["id"]
    assert first["lessons"] == second["lessons"]
    assert sorted(len(result["created_knowledge_points"]) for result in (first, second)) == [0, 2]
    assert list(db_session.scalars(select(Course.id))) == [first["id"]]
    assert len(list(db_session.scalars(select(CourseLesson.id)))) == 2


def test_bootstrap_deduplicates_normalized_point_names_across_lessons(client, db_session, monkeypatch):
    def lesson(title, names):
        return {"title": title, "objectives": [f"解释{title}的定义并应用到一个练习中"],
                "content_md": f"## {title}\n\n先写出定义及适用条件，逐项核对题目给出的条件。遇到边界情况时，构造反例检验每一项条件的必要性。",
                "knowledge_points": [{"name": name} for name in names]}

    class RepeatedPointsModel:
        def chat_once(self, *args, **kwargs):
            return json.dumps({"lessons": [
                lesson("极限", [" 极限 ", "极限"]),
                lesson("导数", ["导数", "极限", "高阶导数"]),
            ]})

    monkeypatch.setattr(course_bootstrap, "get_llm", RepeatedPointsModel)
    response = client.post("/api/courses/bootstrap", json={"title": "微积分", "toc_text": "极限\n导数"})
    assert response.status_code == 200, response.text
    detail = response.json()
    first_lesson, second_lesson = [lesson["id"] for lesson in detail["lessons"]]
    points = detail["created_knowledge_points"]
    assert [(point["name"], point["lesson_id"]) for point in points] == [
        ("极限", first_lesson), ("导数", second_lesson), ("高阶导数", second_lesson),
    ]
    assert set(db_session.scalars(select(KnowledgePoint.name))) == {"极限", "导数", "高阶导数"}
    assert set(db_session.execute(select(LessonPoint.lesson_id, LessonPoint.point_id))) == {
        (point["lesson_id"], point["id"]) for point in points
    }
    assert set(db_session.execute(select(KnowledgePrerequisite.point_id, KnowledgePrerequisite.prerequisite_id))) == {
        (points[1]["id"], points[0]["id"]), (points[2]["id"], points[1]["id"]),
    }


@pytest.mark.parametrize("recovery_succeeds", [True, False])
def test_bootstrap_timeout_recovers_or_leaves_request_retryable(client, db_session, monkeypatch, recovery_succeeds):
    calls = []

    class Model(FakeLLM):
        def chat_once(self, messages, *, json_mode, timeout, **kwargs):
            if "任务：课程大纲" in messages[0]["content"]:
                calls.append((json_mode, timeout))
                if json_mode or not recovery_succeeds:
                    raise TimeoutError("provider timeout")
            return super().chat_once(messages, json_mode=json_mode, timeout=timeout, **kwargs)

    monkeypatch.setattr(course_bootstrap, "get_fast_llm", Model)
    payload = {"title": "微积分", "goal": "用定义判断函数极限", "request_id": "bootstrap-timeout"}
    response = client.post("/api/courses/bootstrap", json=payload)
    assert [json_mode for json_mode, _ in calls] == [True, False]
    assert 0 < calls[1][1] < calls[0][1]
    if recovery_succeeds:
        assert response.status_code == 200, response.text
        course = response.json()
        assert not course["bootstrap_meta"]["degraded"]
        assert all("独立练习" in lesson["content_md"] for lesson in course["lessons"])
    else:
        assert response.status_code == 504 and "重试" in response.json()["detail"]
        assert list(db_session.scalars(select(Course.id))) == []
        monkeypatch.setattr(course_bootstrap, "get_fast_llm", FakeLLM)
        assert client.post("/api/courses/bootstrap", json=payload).status_code == 200


def test_bootstrap_outline_only_zero_text_course_and_thin_teaching(client, db_session, monkeypatch):
    """模式 1：outline_only（报书名/ISBN + 目录文本），0 正文即可开课，讲授与答疑显式携带 grounding_mode 与 grounding_notice。"""
    sub = Subject(id="sub-ds", user_id="local", name="数据结构")
    db_session.add(sub)
    db_session.commit()

    toc = (
        "第一章 绪论与算法复杂度分析\n"
        "第二章 线性表（顺序表与链表）\n"
        "第三章 栈与队列\n"
        "第四章 二叉树与遍历算法"
    )
    res = client.post(
        "/api/courses/bootstrap",
        json={
            "subject_id": "sub-ds",
            "mode": "outline_only",
            "textbook_title": "数据结构（C语言版·第2版）",
            "isbn": "978-7-115-37950-4",
            "toc_text": toc,
            "goal": "掌握线性表与二叉树核心操作",
            "request_id": "boot-outline-1",
        },
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["mode"] == "outline_only"
    assert data["grounding_mode"] == "outline_only"
    assert data["grounding_notice"] and "未核对教材原文" in data["grounding_notice"]
    assert "978-7-115-37950-4" in data["scope_boundary"]
    assert data["total_lessons"] == len(data["lessons"]) == 4
    assert len(data["created_knowledge_points"]) == 4

    # 验证先修拓扑已按章节顺序自动串联
    edges = list(
        db_session.scalars(
            select(KnowledgePrerequisite).where(KnowledgePrerequisite.user_id == "local")
        )
    )
    assert len(edges) == 3

    for lesson in data["lessons"]:
        assert lesson["grounding_mode"] == "outline_only"
        assert lesson["grounding_notice"] and "未核对教材原文" in lesson["grounding_notice"]
        assert "未核对教材原文" in lesson["content_md"]

    # 幂等 request_id 重放直接复用同一课程
    replay = client.post(
        "/api/courses/bootstrap",
        json={"mode": "outline_only", "textbook_title": "数据结构", "request_id": "boot-outline-1"},
    )
    assert replay.status_code == 200
    assert replay.json()["id"] == data["id"]

    # 生成课时讲义块并调用主讲教练 teach，检查返回的 grounding_mode 与 grounding_notice
    first_lesson = data["lessons"][0]
    blocks_res = client.post(
        f"/api/courses/{data['id']}/lessons/{first_lesson['id']}/blocks"
    )
    assert blocks_res.status_code == 200, blocks_res.text
    blocks = blocks_res.json()
    assert len(blocks) >= 1

    teach_res = client.post(f"/api/learning/blocks/{blocks[0]['id']}/teach")
    assert teach_res.status_code == 200, teach_res.text
    teach_data = teach_res.json()
    assert teach_data["grounding_mode"] == "outline_only"
    assert teach_data["grounding_notice"] and "未核对教材原文" in teach_data["grounding_notice"]

    # 课程 tutor 答疑提示词中也注入薄资料边界说明（禁止编造页码）
    captured_prompts = []

    class StubTutor:
        def chat(self, messages, **kwargs):
            captured_prompts.append(messages[0]["content"])
            return "（测试回答）复杂度按渐近上界 O(n) 分析。[通用]"

        def chat_stream(self, messages, **kwargs):
            yield self.chat(messages, **kwargs)

    monkeypatch.setattr(research, "get_llm", lambda: StubTutor())
    tutor_res = client.post(
        f"/api/courses/{data['id']}/tutor",
        json={"lesson_id": first_lesson["id"], "question": "时间复杂度怎么算？", "stream": False},
    )
    assert tutor_res.status_code == 200, tutor_res.text
    assert any("薄资料教学边界" in p and "严禁编造教材页码" in p for p in captured_prompts)

def test_bootstrap_exam_reverse_weights_and_coverage_gaps(client, db_session):
    """模式 2：exam_reverse（历年真题反推考纲），统计考频权重（high/medium/low）、题型标签，并给出 coverage_gaps 盲区提示。"""
    sub = Subject(id="sub-os", user_id="local", name="操作系统")
    db_session.add(sub)
    db_session.commit()

    exam_doc = client.post(
        "/api/documents/text",
        json={
            "title": "2023-2025 操作系统期末真题汇编",
            "subject_id": "sub-os",
            "text": (
                "# 真题一：进程调度与死锁（银行家算法）\n"
                + "计算安全序列并判断死锁必要条件。" * 40
                + "\n# 真题二：虚拟内存页面置换（LRU与OPT缺页率）\n"
                + "计算缺页中断次数与物理块分配。" * 40
            ),
        },
    ).json()

    res = client.post(
        "/api/courses/bootstrap",
        json={
            "subject_id": "sub-os",
            "mode": "exam_reverse",
            "title": "操作系统真题逆向冲刺课",
            "document_ids": [exam_doc["id"]],
        },
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["mode"] == "exam_reverse"
    assert data["grounding_mode"] == "exam_reverse"
    assert data["grounding_notice"] and "历年真题反推考纲" in data["grounding_notice"]
    assert len(data["coverage_gaps"]) >= 1
    assert any(lesson["exam_weight"] == "high" for lesson in data["lessons"])
    assert all(lesson["question_types"] for lesson in data["lessons"])

def test_bootstrap_hybrid_and_just_in_time_attach_material(client, db_session):
    """模式 3：hybrid（教材目录 + 历年真题叠加）及随学随拍（attach-material）将小节升级为 grounded。"""
    sub = Subject(id="sub-cpp", user_id="local", name="程序设计")
    db_session.add(sub)
    db_session.commit()

    res = client.post(
        "/api/courses/bootstrap",
        json={
            "subject_id": "sub-cpp",
            "mode": "hybrid",
            "textbook_title": "C++ Primer 第5版",
            "isbn": "978-7-121-15535-2",
            "toc_text": "第1章 指针与引用\n第2章 拷贝控制与移动语义",
            "exam_text": "2024真题：简述左值引用与右值引用在移动构造函数中的区别（15分）。",
        },
    )
    assert res.status_code == 200, res.text
    course = res.json()
    assert course["mode"] == "hybrid"
    assert "C++ Primer" in course["scope_boundary"]
    assert course["coverage_gaps"]
    assert len(course["lessons"]) == 2
    lesson_1 = course["lessons"][0]
    lesson_2 = course["lessons"][1]
    assert lesson_1["grounding_mode"] == "hybrid"
    assert lesson_1["exam_weight"] == "high"

    # 先为第 1 节生成讲义块
    blocks = client.post(
        f"/api/courses/{course['id']}/lessons/{lesson_1['id']}/blocks"
    ).json()
    assert len(blocks) >= 1

    # 学生学到第 1 节时随学随拍，上传该节教材实拍书页并挂载到该小节
    page_doc = client.post(
        "/api/documents/text",
        json={
            "title": "C++ Primer 第1章实拍书页",
            "subject_id": "sub-cpp",
            "text": "# 指针与引用教材原文\n" + "引用即别名（alias），定义引用时必须初始化且不能重新绑定。" * 50,
        },
    ).json()

    attach_res = client.post(
        f"/api/courses/{course['id']}/lessons/{lesson_1['id']}/attach-material",
        json={"document_id": page_doc["id"]},
    )
    assert attach_res.status_code == 200, attach_res.text
    attached_data = attach_res.json()
    assert attached_data["lesson"]["grounding_mode"] == "grounded"
    assert attached_data["lesson"]["grounding_notice"] is None
    assert attached_data["attached_document_ids"] == [page_doc["id"]]
    assert attached_data["upgraded_blocks"] == len(blocks)
    # 第 2 节尚未挂载，课程整体仍为 hybrid
    assert attached_data["course_grounding_mode"] == "hybrid"

    # 再为第 2 节也挂载实拍资料后，整门课程自动升级为 grounded
    attach_2 = client.post(
        f"/api/courses/{course['id']}/lessons/{lesson_2['id']}/attach-material",
        json={"document_ids": [page_doc["id"]]},
    )
    assert attach_2.status_code == 200, attach_2.text
    assert attach_2.json()["course_grounding_mode"] == "grounded"

    # 校验参数缺失时的 422 拦截
    assert (
        client.post("/api/courses/bootstrap", json={"mode": "outline_only"}).status_code
        == 422
    )
    assert (
        client.post("/api/courses/bootstrap", json={"mode": "exam_reverse"}).status_code
        == 422
    )
    assert (
        client.post(
            "/api/courses/bootstrap",
            json={"mode": "hybrid", "textbook_title": "只有书名没有真题"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/courses/{course['id']}/lessons/{lesson_1['id']}/attach-material",
            json={},
        ).status_code
        == 422
    )
    assert db_session.scalar(select(KnowledgePoint).where(KnowledgePoint.subject_id == "sub-cpp")) is not None
