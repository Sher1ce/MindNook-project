import json
import os
import time

from openai import OpenAI

from .config import get_settings


class LLMError(Exception):
    pass


class LLMNotConfigured(LLMError):
    pass


class LLMClient:
    def __init__(self):
        settings = get_settings()
        self.model = settings.deepseek_model
        self.client = OpenAI(
            base_url=settings.deepseek_base_url,
            api_key=settings.deepseek_api_key,
            timeout=60,
            max_retries=0,
        )

    def chat(self, messages, json_mode=False, temperature=0.3, max_tokens=2000):
        kwargs = dict(
            model=self.model, messages=messages, temperature=temperature, max_tokens=max_tokens
        )
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        for attempt in range(3):
            try:
                content = self.client.chat.completions.create(**kwargs).choices[0].message.content
                if not content:
                    raise LLMError("模型返回了空内容")
                return content
            except Exception as exc:
                if attempt == 2:
                    raise LLMError("模型服务调用失败，请稍后重试") from exc
                time.sleep((1, 3)[attempt])


class FakeLLM:
    def chat(self, messages, json_mode=False, temperature=0.3, max_tokens=2000):
        task = messages[0]["content"]
        if "任务：资料摘要" in task or "任务：错题解析" in task:
            payload = json.loads(messages[1]["content"])
            points = [{"name": f"资料要点{index + 1}", "summary": "依据资料整理的要点。",
                       "detail": "### 定义\n资料定义。\n### 要点\n关键概念。\n### 易错点\n注意适用条件。",
                       "importance": min(5, index + 1)} for index in range(5)]
            if "任务：资料摘要" in task:
                return json.dumps({"summary": "（测试模式）资料涵盖主要概念及其适用条件。",
                                   "knowledge_points": points}, ensure_ascii=False)
            return json.dumps({"answer": payload.get("correct_answer") or "测试参考答案",
                               "explanation": "（测试模式）先分析条件，再代入求解。",
                               "kp_analysis": "（测试模式）注意考点的适用条件与易错点。",
                               "knowledge_points": points[:2]}, ensure_ascii=False)
        if "任务：判分" in task:
            payload = json.loads(messages[1]["content"])
            answer = "".join(payload["answer"].casefold().split())
            reference = "".join(payload["reference"].casefold().split())
            verdict = "对" if answer == reference else "半对" if answer and answer in reference else "错"
            return json.dumps({"verdict": verdict, "feedback": "（测试模式）请对照资料核对关键概念。"}, ensure_ascii=False)
        if "任务：出题" in task or "任务：卡片" in task:
            payload = json.loads(messages[1]["content"])
            source = payload["sources"][0]
            quote = source["text"][:80]
            common = {"source_document_id": source["document_id"], "source_quote": quote}
            if "任务：卡片" in task:
                return json.dumps([
                    {**common, "front": f"资料要点 {index + 1}？", "back": quote + " [1]", "tags": []}
                    for index in range(payload["count"])
                ], ensure_ascii=False)
            questions = []
            types = payload["types"]
            for index in range(2):
                kind = types[index % len(types)]
                answer = {"single_choice": "A", "true_false": "true", "short_answer": "测试参考答案"}[kind]
                options = [{"key": "A", "text": "正确选项"}, {"key": "B", "text": "错误选项"}]
                questions.append({
                    **common, "type": kind, "stem": f"根据资料回答第 {index + 1} 题？",
                    "options": options if kind == "single_choice" else [],
                    "answer": answer, "explanation": "依据资料 [1]。",
                })
            return json.dumps(questions, ensure_ascii=False)
        context = task.split("资料上下文：\n", 1)[-1]
        return "（测试模式）根据资料…[1]" if context.startswith("[1] ") else "资料中未找到"


def get_llm():
    if os.environ.get("TESTING") == "1":
        return FakeLLM()
    if not get_settings().deepseek_api_key.strip():
        raise LLMNotConfigured("未配置 DEEPSEEK_API_KEY，请在 .env 中填写后重启")
    return LLMClient()
