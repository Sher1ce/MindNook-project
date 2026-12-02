"""教域: real bank isolation diagnosis/acceptance on an isolated SQLite backup.

Run: .venv/Scripts/python.exe tests/manual_bank_quality_live.py --label before --explain
Lead acceptance: same command with --label after --answer --require-model 2
Only listens on 127.0.0.1:8010. Lifespan/background recovery are disabled.
Evidence and a disposable DB snapshot stay under tests/artifacts/bank-quality/.
"""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def append(path, value):
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(value, ensure_ascii=False) + "\n")


def serve(snapshot, evidence):
    os.environ.pop("TESTING", None)
    os.environ["DATABASE_URL"] = "sqlite:///" + snapshot.as_posix()
    from app.services.teaching import session_machine as machine
    from app.main import app
    import uvicorn
    original = machine._bank_chat

    def observed(messages, *, stage="generation", **kwargs):
        started = time.perf_counter()
        item = {"kind": "llm", "stage": stage, "max_tokens": kwargs.get("max_tokens")}
        if stage == "semantic":
            payload = json.loads(messages[1]["content"])
            questions = ({key: {"prompt": prompt, **payload["private_reference"][key]}
                          for key, prompt in payload["public_prompts"].items()}
                         if "public_prompts" in payload else payload)
            item["questions"] = questions
            item["question_summary"] = {
                key: {"prompt": q["prompt"], "characters": len(q["prompt"]),
                      "sha256": hashlib.sha256(q["prompt"].encode()).hexdigest()}
                for key, q in questions.items()}
        try:
            result = original(messages, stage=stage, **kwargs)
            if stage == "semantic":
                item["raw"] = result
            return result
        except Exception as exc:
            item["error_category"] = getattr(exc, "category", "llm_error")
            item["error_type"] = type(exc).__name__
            raise
        finally:
            item["seconds"] = round(time.perf_counter() - started, 2)
            append(evidence, item)

    original_once = machine._freeze_bank_once

    def observed_once(block, feedback):
        try:
            return original_once(block, feedback)
        except machine.InvalidBank as exc:
            append(evidence, {"kind": "rejection", "block_id": block.id,
                              "category": exc.category, "stage": exc.stage,
                              "reasons": getattr(exc, "reasons", [])})
            raise

    machine._bank_chat = observed
    machine._freeze_bank_once = observed_once
    uvicorn.run(app, host="127.0.0.1", port=8010, lifespan="off", log_level="warning")


def run(args):
    import httpx
    from sqlalchemy import select
    from sqlalchemy.orm import Session
    from app.config import get_settings
    from app.models import Course, LectureBlock, Subject
    from app import db

    with socket.socket() as check:
        if check.connect_ex(("127.0.0.1", 8010)) == 0:
            raise RuntimeError("8010 already occupied; existing process left untouched")
    folder = ROOT / "tests" / "artifacts" / "bank-quality" / args.label
    folder.mkdir(parents=True, exist_ok=True)
    evidence = folder / "calls.jsonl"
    if evidence.exists():
        raise RuntimeError("Use a new --label; existing evidence will not be overwritten")
    snapshot = folder / "study.snapshot.db"
    from app.services.teaching import session_machine as machine
    metadata = {"domain": "教", "model": get_settings().deepseek_model,
                "source_sha256": hashlib.sha256(Path(machine.__file__).read_bytes()).hexdigest(),
                "generation_prompt_sha256": hashlib.sha256(machine.GENERATION.encode()).hexdigest()}
    (folder / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    source = ROOT / "data" / "study.db"
    with sqlite3.connect(source.as_uri() + "?mode=ro", uri=True) as origin:
        with sqlite3.connect(snapshot) as target:
            origin.backup(target)
    engine = db.make_engine("sqlite:///" + snapshot.as_posix())
    with Session(engine) as session:
        rows = session.execute(select(Subject.name, Subject.id, LectureBlock.id, LectureBlock.content_md)
            .join(Course, Course.subject_id == Subject.id)
            .join(LectureBlock, LectureBlock.course_id == Course.id)
            .where(Subject.user_id == get_settings().default_user_id,
                   Course.user_id == get_settings().default_user_id)
            .order_by(Subject.name, LectureBlock.order_index)).all()
    engine.dispose()
    picked = {}
    for name, subject_id, block_id, content in rows:
        if content and content.strip():
            picked.setdefault(subject_id, (name, subject_id, block_id, content))
    if len(picked) < 3:
        raise RuntimeError("Need three distinct subjects with non-empty blocks")
    results = []
    log = (folder / "server.log").open("w", encoding="utf-8")
    process = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--serve",
                               str(snapshot), "--evidence", str(evidence)],
                              cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        with httpx.Client(base_url="http://127.0.0.1:8010", timeout=1200, trust_env=False) as client:
            for _ in range(150):
                if process.poll() is not None:
                    raise RuntimeError("8010 process exited; inspect server.log")
                try:
                    if client.get("/api/teaching/sessions/nonexistent").status_code == 404:
                        break
                except httpx.ConnectError:
                    pass
                time.sleep(0.2)
            else:
                raise RuntimeError("8010 startup timed out")
            for name, subject_id, block_id, content in list(picked.values())[:3]:
                append(evidence, {"kind": "start", "subject": name, "block_id": block_id})
                started = time.perf_counter()
                response = client.post("/api/teaching/sessions", json={
                    "subject_id": subject_id, "block_id": block_id})
                response.raise_for_status()
                created = response.json()
                result = {"subject": name, "block_id": block_id,
                          "create_status": response.status_code,
                          "seconds": round(time.perf_counter() - started, 2),
                          "bank_quality": created["bank_quality"], "session_id": created["session_id"]}
                if args.answer:
                    from app.llm import get_llm
                    answer = get_llm().chat([
                        {"role": "system", "content": "你是学生。依据讲义独立回答题目，给出具体结论、推理及适用条件。只返回作答。"},
                        {"role": "user", "content": json.dumps({"lecture": content,
                            "question": created["question"]["prompt"]}, ensure_ascii=False)}],
                        temperature=0, max_tokens=1800)
                    advanced = client.post("/api/teaching/sessions/" + created["session_id"] + "/answer",
                                           json={"answer": answer})
                    advanced.raise_for_status()
                    result.update({"answer_status": advanced.status_code, **advanced.json()})
                append(evidence, {"kind": "result", **result})
                results.append(result)
                print(json.dumps(result, ensure_ascii=False), flush=True)
    finally:
        process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)
        log.close()
    events = [json.loads(line) for line in evidence.read_text(encoding="utf-8").splitlines()]
    if args.explain:
        from app.llm import get_llm
        for event in events:
            if event.get("stage") != "semantic" or "questions" not in event:
                continue
            audit = get_llm().chat([
                {"role": "system", "content": (
                    "独立诊断核验。仅questions[*].prompt公开展示，answer/explanation/anchors均私有，"
                    "这些私有字段含答案是合法且必须的，不得因此判不安全。交叉泄漏只看其他prompt，不能看其他answer。"
                    "检查公开题面是否实际出现私有完整答案/同义结论/解析，或题间交叉泄漏、"
                    "只需照抄或是非猜测。知识点名称、情境描述、无答案值的公式符号是正常条件。"
                    "返回JSON {safe:bool,reasons:[str],original_check_possible_causes:[str]}。"
                    "reasons逐项列题号和题面原文证据，无真实泄漏时为空；不要把教学质量/锚点风格当作泄漏。"
                    "possible_causes仅是推断，不得假称已知原核验内心原因。")},
                {"role": "user", "content": json.dumps({"questions": event["questions"],
                    "original_raw": event.get("raw")}, ensure_ascii=False)}],
                json_mode=True, temperature=0, max_tokens=1400)
            append(folder / "independent-audit.jsonl", {"raw": audit,
                "question_hashes": {k: v["sha256"] for k, v in event["question_summary"].items()}})
    summary = {"results": results, "failure_categories": dict(Counter(
        e["category"] for e in events if e["kind"] == "rejection")),
        "reason_categories": dict(Counter(reason.split(":", 1)[0] for e in events
            if e["kind"] == "rejection" for reason in e.get("reasons", []))),
        "model": sum(r["bank_quality"] == "model" for r in results), "created": len(results),
        "port_released": True, "production_db": "read-only SQLite backup API"}
    (folder / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False), flush=True)
    assert summary["model"] >= args.require_model, "Model ratio below requested target"
    if args.answer:
        assert any(r["next_phase"] == "teach" for r in results), "No independent answer advanced to teach"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label", default="acceptance")
    parser.add_argument("--explain", action="store_true")
    parser.add_argument("--answer", action="store_true")
    parser.add_argument("--require-model", type=int, default=0)
    parser.add_argument("--serve", type=Path)
    parser.add_argument("--evidence", type=Path)
    options = parser.parse_args()
    if options.serve:
        serve(options.serve, options.evidence)
    else:
        run(options)
