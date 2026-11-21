"""批次 B：极简建课与薄资料教学（拍目录/报书名 + 历年真题反推考纲 + 随学随拍 Just-in-Time Grounding）全链路测试。"""
from sqlalchemy import select

from app.models import KnowledgePoint, KnowledgePrerequisite, Subject
from app.services import research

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
