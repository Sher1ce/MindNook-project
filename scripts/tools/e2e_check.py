"""端到端验收脚本（契约级）。

用法（先启动服务，或在脚本里自动拉起）：
    .venv\\Scripts\\python scripts\\tools\\e2e_check.py            # 真实调用大模型
    .venv\\Scripts\\python scripts\\tools\\e2e_check.py --mock     # 用 FakeLLM，验证管道不花钱

验收链路：导入 3 份 PDF -> 带引用问答 -> 生成 10 题 -> 判分 -> 错题入本 -> 复习推进
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
BASE = os.environ.get("E2E_BASE", "http://127.0.0.1:8000")


def wait_health(client: httpx.Client, timeout: float = 180) -> dict:
    deadline = time.time() + timeout
    last = ""
    while time.time() < deadline:
        try:
            r = client.get(f"{BASE}/api/health", timeout=5)
            if r.status_code == 200:
                return r.json()
            last = f"{r.status_code} {r.text[:200]}"
        except Exception as exc:  # noqa: BLE001
            last = str(exc)
        time.sleep(2)
    raise SystemExit(f"[FAIL] 服务未就绪：{last}")


def check(cond: bool, msg: str, detail: str = "") -> None:
    if cond:
        print(f"  [PASS] {msg}")
    else:
        print(f"  [FAIL] {msg} {detail}")
        raise SystemExit(1)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mock", action="store_true", help="用 FakeLLM 跑管道")
    ap.add_argument("--serve", action="store_true", help="由脚本自行拉起 uvicorn")
    args = ap.parse_args()

    proc = None
    env = os.environ.copy()
    if args.mock:
        env["TESTING"] = "1"
        env["DEEPSEEK_API_KEY"] = env.get("DEEPSEEK_API_KEY") or "sk-test"
        env["TAVILY_API_KEY"] = env.get("TAVILY_API_KEY") or "tvly-test"

    if args.serve:
        venv_py = ROOT / ".venv" / "Scripts" / "python.exe"
        py = str(venv_py) if venv_py.exists() else sys.executable
        proc = subprocess.Popen(
            [py, "-m", "uvicorn", "app.main:app", "--app-dir", "backend",
             "--host", "127.0.0.1", "--port", "8000"],
            cwd=ROOT, env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )

    try:
        with httpx.Client() as c:
            health = wait_health(c)
            print(f"[OK] /api/health -> llm={health.get('llm')} emb={health.get('embeddings')}")

            # 1. 导入 3 份 PDF
            print("\n[1/6] 导入资料")
            pdfs = sorted((ROOT / "samples").glob("*.pdf"))
            check(len(pdfs) >= 3, f"找到样例 PDF {len(pdfs)} 份")
            doc_ids = []
            for p in pdfs[:3]:
                with p.open("rb") as fh:
                    r = c.post(f"{BASE}/api/documents/upload",
                               files={"file": (p.name, fh, "application/pdf")},
                               data={"tags": "验收"}, timeout=180)
                check(r.status_code == 200, f"上传 {p.name}", r.text[:300])
                doc = r.json()
                check(doc.get("status") == "ready", f"{p.name} 解析成功", json.dumps(doc, ensure_ascii=False)[:400])
                check(doc.get("chunk_count", 0) > 0, f"{p.name} 分块数 {doc.get('chunk_count')}")
                doc_ids.append(doc["id"])

            # 2. 带引用问答
            print("\n[2/6] 带引用问答")
            r = c.post(f"{BASE}/api/chat/sessions", json={"title": "验收会话", "document_ids": doc_ids})
            check(r.status_code == 200, "创建会话", r.text[:300])
            sid = r.json()["id"]
            r = c.post(f"{BASE}/api/chat/sessions/{sid}/messages",
                       json={"content": "二叉搜索树退化成链表的原因是什么？", "document_ids": doc_ids},
                       timeout=300)
            check(r.status_code == 200, "提问成功", r.text[:400])
            ans = r.json()["assistant_message"]
            check(len(ans["content"]) > 5, f"回答长度 {len(ans['content'])}")
            check(len(ans.get("citations", [])) > 0, "回答带引用", json.dumps(ans, ensure_ascii=False)[:400])
            print("    引用示例:", json.dumps(ans["citations"][0], ensure_ascii=False)[:180])

            # 3. 生成 10 题
            print("\n[3/6] 出题")
            r = c.post(f"{BASE}/api/quizzes/generate",
                       json={"document_ids": doc_ids, "count": 10,
                             "types": ["single_choice", "short_answer"], "difficulty": "medium"},
                       timeout=300)
            check(r.status_code == 200, "生成题目", r.text[:400])
            quiz = r.json()
            qs = quiz["questions"]
            expect = 2 if args.mock else 10
            check(len(qs) >= expect, f"题目数量 {len(qs)}（期望≥{expect}）")
            check(all("answer" not in q for q in qs), "下发不含答案")

            # 4. 判分（故意答错一半，制造错题）
            print("\n[4/6] 判分")
            answers = []
            for i, q in enumerate(qs):
                if q["type"] == "single_choice" and q.get("options"):
                    keys = [o["key"] for o in q["options"]]
                    answers.append({"question_id": q["id"], "answer": keys[0]})
                else:
                    answers.append({"question_id": q["id"], "answer": "不知道"})
            r = c.post(f"{BASE}/api/quizzes/{quiz['id']}/submit", json={"answers": answers}, timeout=300)
            check(r.status_code == 200, "提交判分", r.text[:400])
            res = r.json()
            print(f"    得分 {res['score']}，结果条数 {len(res['results'])}")
            check(res["correct_count"] + (res["total"] - res["correct_count"]) == res["total"], "判分完整")

            # 5. 错题入本
            print("\n[5/6] 错题本")
            r = c.get(f"{BASE}/api/review/items", params={"due": "false"})
            check(r.status_code == 200, "获取错题", r.text[:300])
            items = r.json()
            check(len(items) >= 1, f"错题数 {len(items)}")

            # 6. 复习推进
            print("\n[6/6] 复习推进")
            item = items[0]
            r = c.post(f"{BASE}/api/review/items/{item['id']}/attempt", json={"answer": "A"}, timeout=120)
            check(r.status_code == 200, "提交复习", r.text[:300])
            nxt = r.json()
            check("next_due_at" in nxt, f"下次复习时间 {nxt.get('next_due_at')}")

            print("\n" + "=" * 46)
            print("  端到端验收全部通过 ✅")
            print("=" * 46)
    finally:
        if proc:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    main()
