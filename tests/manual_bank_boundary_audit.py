"""教域: re-audit two preserved before candidates with explicit public/private boundaries."""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

PROMPT = (
    "任务：冻结题库边界复核。只有public_prompts公开展示。private_reference中的answer/explanation/anchors"
    "全部是私有评分对照，含完整答案是合法且必要的；绝不能因此判unsafe。交叉泄漏只能来自另一个public_prompt。"
    "逐题检查公开prompt是否实际含完整答案/解析/同义完整结论；是否可直接从其他公开prompt照抄完整答案；"
    "或仅需是非猜测。共享知识点名称、已知条件、公式符号、要求判断且解释推理的开放题不构成泄漏。"
    "返回JSON {safe:bool,reasons:[str]}；若unsafe，reasons必须给题号、公开题面原文以及被泄漏的完整结论。"
    "不得从私有字段引用文字并声称它是公开题面；没有真实公开证据则safe=true且reasons=[]。"
)


def main(label):
    from app.llm import get_llm
    folder = ROOT / "tests" / "artifacts" / "bank-quality" / label
    events = [json.loads(line) for line in (folder / "calls.jsonl").read_text(encoding="utf-8").splitlines()]
    first_for_block = {}
    block = None
    for event in events:
        if event["kind"] == "start":
            block = event["block_id"]
        if "questions" in event:
            first_for_block.setdefault(block, event)
    destination = folder / "explicit-boundary-audit.jsonl"
    for block_id, event in list(first_for_block.items())[:2]:
        questions = event["questions"]
        payload = {"public_prompts": {k: q["prompt"] for k, q in questions.items()},
                   "private_reference": {k: {field: value for field, value in q.items() if field != "prompt"}
                                         for k, q in questions.items()}}
        raw = get_llm().chat([{"role": "system", "content": PROMPT},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
            json_mode=True, temperature=0, max_tokens=2000)
        item = {"block_id": block_id, "prompt_sha256": hashlib.sha256(PROMPT.encode()).hexdigest(),
                "original_raw": event["raw"], "raw": raw}
        with destination.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(item, ensure_ascii=False) + "\n")
        print(json.dumps(item, ensure_ascii=True), flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
