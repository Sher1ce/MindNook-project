"""Reproducible synthetic offline probes. All persistent study data stays untouched."""

import os
import sys
import argparse
import random
import html
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.update(TESTING="1", EMBEDDINGS="off", DATABASE_URL="sqlite:///:memory:")
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))


def retrieval(rng):
    from app import db
    from app.models import Subject, Document, Chunk, ChatSession
    from app.services.materials import retrieval_router as router
    from app.services.materials.retrieval import retrieve

    assert db.engine.url.database == ":memory:"
    db.init_db()
    from sqlalchemy.orm import Session

    with Session(db.engine) as session:
        uid = "probe"
        subjects = [Subject(name=name, user_id=uid) for name in ["数学", "物理"]]
        session.add_all(subjects)
        session.flush()
        docs = []
        terms = [
            "向量投影",
            "矩阵乘法",
            "积分换元",
            "导数极限",
            "动量守恒",
            "电场强度",
            "机械振动",
            "热力循环",
        ]
        for n, term in enumerate(terms):
            doc = Document(
                user_id=uid,
                title=term,
                subject_id=subjects[n // 4].id,
                status="ready",
                source_type="text",
            )
            session.add(doc)
            session.flush()
            docs.append(doc)
            session.add(
                Chunk(
                    document_id=doc.id,
                    user_id=uid,
                    ordinal=0,
                    text=(term + "的定义及应用。") * 8,
                    locator="p1",
                )
            )
        from app.services.materials.curation_changes import _fts
        from sqlalchemy import select

        session.flush()
        for chunk in session.scalars(select(Chunk)):
            _fts(session, chunk)
        session.commit()

        def local(*a, **kw):
            return retrieve(*a, **kw, cloud_allowed=False)

        for cross in (False, True):
            scores = {
                key: [] for key in ["普通检索", "禁用扩展（固定范围）", "完整路由"]
            }
            for i in rng.sample(range(8), 8):
                scope = [
                    d.id
                    for d in docs
                    if d.subject_id
                    == (subjects[1 - i // 4] if cross else subjects[i // 4]).id
                ]
                chat = ChatSession(
                    user_id=uid,
                    scope_mode="auto",
                    document_ids=scope,
                    subject_id=docs[4 - i // 4 * 4].subject_id
                    if cross
                    else docs[i].subject_id,
                    excluded_ids=[],
                )
                query = ("跨学科先修" if cross else "跨章节") + " " + terms[i]
                baseline = local(
                    session, query, scope, user_id=uid, k=6, safe_chunks_only=True
                )
                runs = [baseline]
                with patch.object(router, "retrieve", local):
                    for mode in ["pinned", "auto"]:
                        chat.scope_mode = mode
                        runs.append(router.route(session, chat, query, scope)[0])
                for key, hits in zip(scores, runs):
                    scores[key].append(
                        next(
                            (
                                1 / j
                                for j, h in enumerate(hits[:6], 1)
                                if h.chunk.document_id == docs[i].id
                            ),
                            0,
                        )
                    )
            for key, values in scores.items():
                yield (
                    "跨学科" if cross else "跨章节",
                    key,
                    8,
                    "Recall@6",
                    sum(map(bool, values)) / 8,
                    "MRR@6",
                    sum(values) / 8,
                )


def mastery(rng):
    from app.services.knowledge.knowledge_evidence import (
        calculate_understanding,
        STATUSES,
    )

    samples = []
    for kind in ["hint", "answer", "guess", "short", "duplicate", "valid"]:
        for _ in range(10):
            rows = [
                SimpleNamespace(
                    id=str(i),
                    source="quiz",
                    correct=True,
                    independent=kind not in ("hint", "answer", "guess"),
                    used_hint=kind == "hint",
                    used_answer=kind == "answer",
                    dedupe_key="same" if kind == "duplicate" else str(i),
                    detail={},
                    created_at=datetime(2025, 1, 1)
                    + timedelta(
                        hours=i
                        * (
                            rng.randrange(1, 24)
                            if kind == "short"
                            else rng.randrange(24, 72)
                        )
                    ),
                )
                for i in range(2)
            ]
            samples.append(
                (
                    kind == "valid",
                    calculate_understanding(rows)["understanding_status"]
                    in STATUSES[4:],
                )
            )
    for label, engine in [("连对两次", False), ("证据引擎", True)]:
        rates = []
        for actual in [False, True]:
            values = [
                not accepted if engine else False
                for truth, accepted in samples
                if truth == actual
            ]
            rates.append(sum(values) / len(values))
        yield ("掌握", label, len(samples), "虚假拦截", rates[0], "真实误拦", rates[1])


def history(rng):
    from app.services.agent.harness_graph import prepare_context, harness_size

    for rounds in (20, 50):
        turns = []
        constraints = [
            "请始终用中文回答",
            "不要直接给出答案",
            "以后只使用几何方法",
            "必须保留物理单位",
        ]
        for i in range(rounds):
            turns.extend(
                [
                    dict(
                        role="user",
                        content=constraints[i] if i < 4 else "继续讨论第%d步" % i,
                    ),
                    dict(
                        role="assistant",
                        content="请说明条件和推理过程。" * rng.randrange(4, 9),
                    ),
                ]
            )
        budget = 1800
        tail = []
        for t in reversed(turns):
            if harness_size([t, *tail]) > budget:
                break
            tail.insert(0, t)
        ctx = [
            dict(role="system", content="导师"),
            *turns,
            dict(role="user", content="继续"),
        ]
        result = prepare_context(
            dict(history=turns, context=ctx, context_budget=budget)
        )["context"]
        for label, items in [("末尾截断", tail), ("Harness", result)]:
            yield (
                str(rounds) + "轮",
                label,
                4,
                "约束保持",
                sum(any(c in t["content"] for t in items) for c in constraints) / 4,
                "",
                None,
            )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--suite", choices=["all", "retrieval", "mastery", "history"], default="all"
    )
    parser.add_argument("--mode", choices=["offline"], default="offline")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    lines = [
        f"# S3pro offline · seed {args.seed}",
        "合成探针，非真实用户效果。检索每题一个目标文档，跨学科目标在初始范围外。掌握含50组虚假与10组真实。约束按上下文原文保留计，未测试模型遵循。",
        "",
        "|任务|方法|N|指标|值|指标|值|",
        "|---|---|---|---|---|---|---|",
    ]
    for suite in (retrieval, mastery, history):
        if args.suite in ("all", suite.__name__):
            for row in suite(random.Random(args.seed)):
                lines.append(
                    "|"
                    + "|".join(
                        f"{v:.3f}" if isinstance(v, float) else str(v or "")
                        for v in row
                    )
                    + "|"
                )
    out = Path("reports/s3pro") / datetime.now(timezone.utc).strftime(
        "%Y%m%dT%H%M%S%fZ"
    )
    out.mkdir(parents=True)
    methods = [
        "检索使用两个学科各四份单章合成资料，查询包含目标术语。普通检索与固定范围消融只看初始学科，完整路由可按先修提示扩展。跨学科差值反映范围扩展能力。",
        "掌握以达到熟练稳定或更高为通过。提示、答案、猜测、间隔不足和重复证据各十组，另有十组间隔至少 24 小时的独立成功。",
        "长对话在前四轮分别写入约束，历史预算 1800 字节。每种长度只测一段对话。保持率统计压缩后仍逐字存在的约束比例。",
        "小样本功能验证，不能推断线上效果、回答正确率或真实学习收益。",
    ]
    md = "\n".join([*lines, "", "## 实验设计与限制", "", *("- " + m for m in methods)])
    (out / "comparison.md").write_text(md, encoding="utf8")
    table = []
    for n, line in enumerate([lines[3], *lines[5:]]):
        tag = "th" if n == 0 else "td"
        cells = "".join(
            f"<{tag}>{html.escape(v)}</{tag}>"
            for v in line.strip("\n")[1:-1].split("|")
        )
        table.append("<tr>" + cells + "</tr>")
    page = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>S3pro 离线消融评测</title>
    <style>body{font:16px/1.7 system-ui;color:#18334a;margin:5vw auto;padding:0 4vw;max-width:980px}
    h1{border-top:5px solid #14766e;padding-top:12px}section{overflow:auto}
    table{border-collapse:collapse;width:100%;white-space:nowrap;font-variant-numeric:tabular-nums}
    th,td{padding:9px 14px;text-align:left;border-bottom:1px solid #cedcde}
    th{background:#184753;color:white}tr:nth-child(odd){background:#eff7f6}
    li{margin:.6rem auto}p{color:#426074}</style>"""
    page += (
        "<h1>" + html.escape(lines[0][2:]) + "</h1><p>" + html.escape(lines[1]) + "</p>"
    )
    page += (
        "<section><table>"
        + "".join(table)
        + "</table></section><h2>实验设计与限制</h2><ul>"
    )
    page += "".join("<li>" + html.escape(m) + "</li>" for m in methods) + "</ul></html>"
    (out / "comparison.html").write_text(page, encoding="utf8")
    print(out.resolve(), md, sep="\n")


if __name__ == "__main__":
    main()
