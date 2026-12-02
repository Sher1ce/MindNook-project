"""Opt-in reference-alignment check using the configured real DeepSeek API."""
import hashlib
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import get_settings
from app.llm import LLMClient
from app.services.platform.prompts import chat_system

QUESTIONS = {
    "A": "已知 f(x)=x^3(x>=0), -x(x<0)，求 f'_-(0)、f'_+(0)，判断 f'(0) 是否存在",
    "B": "f(x)=x^3 sin(1/x) (x≠0), 0 (x=0)，讨论 x=0 处连续性与可导性",
}


def run(item):
    label, question = item
    llm = LLMClient()
    messages = [
        {"role": "system", "content": chat_system("tutor", [])},
        {"role": "user", "content": question},
    ]
    try:
        answer = llm.chat(messages, temperature=0) if label == "A" else "".join(
            llm.chat_stream(messages, temperature=0)
        )
    finally:
        llm.client.close()
    headings = re.findall(r"^## .+$", answer, re.MULTILINE)
    fixed = ["## 考查要点", "## 解题思路", "## 关键点", "## 方法总结", "## 答案", "## 易错点", "## 理解检查"]
    steps = [heading for heading in headings if heading.startswith("## 步骤")]
    numbers = [int(value) for value in re.findall(r"^## 步骤(\d+)：.+$", answer, re.MULTILINE)]
    check_section = answer.split("## 理解检查", 1)[-1].strip()
    checks = {
        "ordered_structure": headings == fixed[:3] + steps + fixed[3:] and bool(steps),
        "consecutive_action_steps": numbers == list(range(1, len(steps) + 1)),
        "knowledge_tags": "知识点归类" in answer,
        "at_most_four_tags": bool(re.search(r"知识点归类[：:].+", answer)) and len(
            re.search(r"知识点归类[：:](.+)", answer)[1].split("、")
        ) <= 4,
        "numbered_approach": bool(re.search(r"^1\. ", answer, re.MULTILINE)),
        "dialogue": "我们" in answer and "你" in answer,
        "aligned": r"\begin{aligned}" in answer and r"\end{aligned}" in answer,
        "cases": r"\begin{cases}" in answer and r"\end{cases}" in answer,
        "boxed_answer": r"\boxed{" in answer.split("## 答案", 1)[-1].split("## 易错点", 1)[0],
        "display_math": "$$" in answer,
        "named_reasons": "导数定义" in answer and (label == "A" or "夹逼" in answer),
        "general_citations": "[通用]" in answer and not re.search(r"\[(?:W)?\d+\]", answer),
        "check_without_answer": bool(check_section) and not any(
            token in check_section for token in ["答案", "解析", r"\boxed"]
        ),
        "at_most_one_check_question": check_section.count("？") + check_section.count("?") <= 1,
        "single_task_request": check_section.count("请") == 1,
    }
    print(json.dumps({"question": label, "checks": checks, "characters": len(answer)}, ensure_ascii=False), flush=True)
    return {
        "question_id": label, "question": question,
        "entry_point": "LLMClient.chat" if label == "A" else "LLMClient.chat_stream",
        "prompt_sha256": hashlib.sha256(messages[0]["content"].encode("utf-8")).hexdigest(),
        "max_tokens": 2000, "temperature": 0, "checks": checks, "answer": answer,
    }


if __name__ == "__main__":
    settings = get_settings()
    assert settings.deepseek_api_key.strip(), "DeepSeek API key is missing"
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(run, QUESTIONS.items()))
    path = Path(__file__).with_name("tutor-reference-live.json")
    previous_runs = []
    if path.exists():
        previous = json.loads(path.read_text(encoding="utf-8"))
        previous_runs = previous.pop("previous_runs", []) + [previous]
    path.write_text(json.dumps({
        "tested_at": datetime.now(timezone.utc).isoformat(),
        "model": settings.deepseek_model, "transport": "direct DeepSeek API",
        "endpoint_host": urlsplit(settings.deepseek_base_url).hostname,
        "previous_runs": previous_runs,
        "results": results,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Recorded {path}", flush=True)
    assert all(all(result["checks"].values()) for result in results), "Inspect recorded answers"
