import json
import os
import time
from collections.abc import Iterator
from ipaddress import ip_address

import httpx
from fastapi import HTTPException
from openai import OpenAI

from .services.materials.downloads import resolve_target
from .services.platform.user_llm_secrets import resolve_effective_llm_config


class LLMError(Exception):
    pass


class LLMNotConfigured(LLMError):
    pass


def public_provider_requests(request: httpx.Request) -> Iterator[httpx.Request]:
    """Connect to a checked public IP while preserving the provider's TLS identity."""
    try:
        target, addresses = resolve_target(str(request.url))
    except HTTPException as exc:
        raise httpx.ConnectError("Provider address must resolve to the public network", request=request) from exc
    # The general download policy allows proxy fake IPs. Cloud BYOK connects
    # directly and requires real public addresses.
    if target.scheme != "https" or not all(ip_address(address).is_global for address in addresses):
        raise httpx.ConnectError("Provider address must use public HTTPS", request=request)
    for address in addresses:
        yield httpx.Request(
            request.method, target.copy_with(host=address),
            headers={**request.headers, "host": target.netloc.decode("ascii")},
            stream=request.stream,
            extensions={**request.extensions, "sni_hostname": target.host},
        )


class PublicProviderTransport(httpx.HTTPTransport):
    def handle_request(self, request: httpx.Request) -> httpx.Response:
        for pinned in public_provider_requests(request):
            try:
                return super().handle_request(pinned)
            except (httpx.ConnectError, httpx.ConnectTimeout):
                continue
        raise httpx.ConnectError("Provider could not be reached", request=request)


def public_provider_client(*, timeout: float = 120) -> httpx.Client:
    return httpx.Client(
        transport=PublicProviderTransport(trust_env=False), trust_env=False,
        follow_redirects=False, timeout=timeout,
    )


class LLMClient:
    def __init__(self, model: str | None = None):
        config = resolve_effective_llm_config()
        self.model = config.model if model is None else model
        self.disable_thinking = False
        self.client = OpenAI(
            base_url=config.base_url,
            api_key=config.api_key,
            **({"http_client": public_provider_client()} if config.pin_public_endpoint else {}),
            timeout=120,
            max_retries=0,
        )

    def chat_with_usage(self, messages, json_mode=False, temperature=0.3,
                        max_tokens=8192, timeout=60):
        """One orchestrated request, with provider usage and no hidden retries."""
        kwargs = dict(model=self.model, messages=messages, temperature=temperature,
                      max_tokens=max_tokens, timeout=timeout)
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        if self.disable_thinking:
            kwargs["extra_body"] = {"thinking": {"type": "disabled"}}
        response = self.client.chat.completions.create(**kwargs)
        content = response.choices[0].message.content
        usage = response.usage
        return {"content": content, "usage": {
            "prompt_tokens": usage.prompt_tokens,
            "completion_tokens": usage.completion_tokens,
            "total_tokens": usage.total_tokens,
        } if usage else None}

    def chat(self, messages, json_mode=False, temperature=0.3, max_tokens=8192):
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

    def chat_once(self, messages, json_mode=False, temperature=0.3,
                  max_tokens=2000, timeout=60):
        """Exactly one provider request: no hidden retries, errors normalized to LLMError.

        F1 论文导读用本方法统一控制供应商请求次数（生成最多 2 次、判分最多 1 次），
        请求 timeout 由调用方按剩余预算传入，避免后台继续重试产生额外计费。
        """
        try:
            content = self.chat_with_usage(messages, json_mode=json_mode,
                                           temperature=temperature,
                                           max_tokens=max_tokens, timeout=timeout)["content"]
        except LLMError:
            raise
        except Exception as exc:
            raise LLMError("模型服务调用失败，请稍后重试") from exc
        if not content:
            raise LLMError("模型返回了空内容")
        return content

    def chat_stream(self, messages, temperature=0.3, max_tokens=8192):
        """逐段产出模型增量；已经开始输出后不再重试，避免重复正文。"""
        stream = None
        try:
            stream = self.client.chat.completions.create(
                model=self.model, messages=messages, temperature=temperature,
                max_tokens=max_tokens, stream=True,
            )
            finished = False
            for chunk in stream:
                if not getattr(chunk, "choices", None):
                    continue
                text = getattr(chunk.choices[0].delta, "content", None)
                if text:
                    yield text
                reason = chunk.choices[0].finish_reason
                if reason is not None:
                    if reason != "stop":
                        raise LLMError("回答未完整生成，请重试")
                    finished = True
            if not finished:
                raise LLMError("模型连接中断，回答未完整生成，请重试")
        except Exception as exc:
            raise LLMError("模型服务调用失败，请稍后重试") from exc
        finally:
            if stream is not None:
                stream.close()


def _fake_course_evidence(payload, index=0):
    sources = payload.get("sources", [])
    if not sources:
        return []
    source = sources[index % len(sources)]
    return [{"source_id": source["source_id"], "quote": " ".join(source["text"].split())[:35]}]


class FakeLLM:
    def chat_with_usage(self, messages, json_mode=False, temperature=0.3,
                        max_tokens=8192, timeout=60):
        # 供应商边界由 chat_once 计数；usage 在测试模式下无意义。
        return {"content": self.chat(messages, json_mode=json_mode, temperature=temperature,
                                     max_tokens=max_tokens), "usage": None}

    def chat_once(self, messages, json_mode=False, temperature=0.3,
                  max_tokens=2000, timeout=60):
        """与 LLMClient.chat_once 同契约的单次请求；测试在供应商边界计数。"""
        return self.chat(messages, json_mode=json_mode, temperature=temperature,
                         max_tokens=max_tokens)

    def chat(self, messages, json_mode=False, temperature=0.3, max_tokens=8192):
        task = messages[0]["content"]
        if "ORCHESTRATOR_REVIEW" in task:
            return json.dumps({"conclusion": "approve", "basis": "测试模式结构化审核",
                               "issues": []}, ensure_ascii=False)
        if "ORCHESTRATOR_REVISE" in task:
            return json.dumps({"patches": []})
        if "任务：变式考点核验" in task:
            payload = json.loads(messages[1]["content"])
            points = payload.get("knowledge_points", [])
            return json.dumps({"matches": True, "knowledge_point_ids": [point["id"] for point in points],
                               "name": "资料要点应用", "summary": "测试模式共同考点"}, ensure_ascii=False)
        if "任务：独立生成参考答案" in task:
            return json.dumps({"answer": "测试参考答案", "steps": ["（测试模式）依据题干推导。"],
                               "verification": "（测试模式）独立核验题目条件。", "confidence": "medium",
                               "warnings": ["测试模式参考答案"]}, ensure_ascii=False)
        if "任务：论文对比字段抽取" in task:
            payload = json.loads(messages[1]["content"])
            source = payload["sources"][0]
            evidence = {"ref_no": payload["ref_no"], "locator": source["locator"], "quote": source["text"][:80]}
            return json.dumps({"fields": [
                {"key": key, "ref_no": payload["ref_no"],
                 "text": "原文未说明" if key == "metrics" else "（测试模式，仅据正文片段）" + source["text"][:80],
                 "status": "missing" if key == "metrics" else "reported",
                 "evidence": [] if key == "metrics" else [evidence]}
                for key in ("research_question", "methods", "data", "metrics", "conclusions", "limitations")
            ]}, ensure_ascii=False)
        if "任务：多篇论文综述" in task:
            payload = json.loads(messages[1]["content"])
            evidence = {}
            for field in payload["fields"]:
                if field["evidence"]:
                    evidence.setdefault(field["ref_no"], field["evidence"][0])
            refs = list(evidence)
            return json.dumps({
                "differences": [{"text": "（测试模式）各论文的方法和实验条件需要对照原文逐项辨别。",
                                 "ref_nos": refs, "evidence": list(evidence.values()), "kind": "inferred"}]
                if len(refs) >= 2 else [],
                "consensus": [],
                "applicability": [{"text": "（测试模式）据资料片段推断适用场景，实际应用需核对完整条件。",
                                   "ref_nos": refs, "evidence": list(evidence.values()), "kind": "inferred"}]
                if refs else [],
            }, ensure_ascii=False)
        if "任务：论文分析" in task:
            return json.dumps({
                "research_question": "（测试模式）依据原文研究材料的行为与适用条件。",
                "methods": "（测试模式）根据原文整理方法；原文未说明的步骤不作补充。",
                "data_and_experiments": "原文未说明完整数据与实验设置。",
                "main_findings": ["（测试模式）结论须对照原文核实。"],
                "limitations": ["原文未说明完整适用范围。"],
                "reproducibility": ["原文未说明代码、数据及环境。"],
                "glossary": [{"term": "适用条件", "explanation": "结论成立所需的条件。"}],
                "key_formulas": [],
            }, ensure_ascii=False)
        if "任务：检索词改写" in task:
            try:
                question = json.loads(messages[1]["content"]).get("question", "")
            except (ValueError, KeyError, TypeError, AttributeError):
                question = ""
            return json.dumps({"queries": [question] if question else []}, ensure_ascii=False)
        if ("分类" in task or "归类" in task) and "任务：解题辅导" not in task:
            try:
                subject_id = json.loads(messages[1]["content"])["subjects"][0]["id"]
            except (ValueError, KeyError, IndexError, TypeError):
                subject_id = None
            return json.dumps({"subject_id": subject_id, "chapter_id": None,
                               "knowledge_point_ids": [], "confidence": 0.9 if subject_id else 0.1,
                               "reason": "测试模式"}, ensure_ascii=False)
        if "写作题目" in task:
            return json.dumps({
                "prompt": "（测试模式）Write a short essay about campus life.",
                "tips": "围绕校园生活展开，注意结构与语言准确性。", "direction": "zh2en",
            }, ensure_ascii=False)
        if "写作评分" in task or "批改" in task:
            return json.dumps({
                "score": 11, "band": "良好（10-12）",
                "band_desc": "结构完整，表达清楚，有少量语言错误",
                "dimensions": [
                    {"name": "内容", "score": 4, "max": 5, "comment": "切题，但缺少具体例证"},
                    {"name": "组织", "score": 2.5, "max": 3, "comment": "分段合理，衔接词偏少"},
                    {"name": "语言", "score": 4.5, "max": 7, "comment": "存在主谓一致错误"},
                ],
                "overall": "最大失分点是语言准确性，应检查主谓一致并补充具体例证。",
                "sentence_fixes": [{"original": "Campus life are very important.",
                                    "issue": "主谓不一致", "suggestion": "Campus life is very important."}],
                "upgrades": [{"original": "very important", "better": "crucial", "note": "词汇升级"}],
                "reference": "Campus life plays a crucial role in students' personal growth. "
                             "By taking part in campus activities, students can develop useful skills "
                             "and build lasting friendships.",
            }, ensure_ascii=False)
        if "任务：极简冷启动建课" in task:
            payload = json.loads(messages[1]["content"])
            mode = str(payload.get("mode") or "outline_only")
            book = str(payload.get("textbook_title") or payload.get("title") or "核心课程").strip()
            isbn = str(payload.get("isbn") or "").strip()
            toc = str(payload.get("toc_text") or "").strip()
            exam_text = str(payload.get("exam_text") or "").strip()
            toc_lines = [line.strip(" -#*\t") for line in toc.splitlines() if line.strip(" -#*\t")]
            if not toc_lines:
                toc_lines = [item["text"].splitlines()[0].strip(" #") for item in payload.get("sources", [])]
                toc_lines = list(dict.fromkeys(toc_lines))
            if not toc_lines:
                toc_lines = [f"第 {i} 章 {book}核心专题{i}" for i in range(1, 5)]
            lessons = []
            for idx, heading in enumerate(toc_lines[:6], 1):
                weight = ("high" if idx <= 2 else "medium" if idx <= 4 else "low") if mode in {"exam_reverse", "hybrid"} else None
                q_types = ["single_choice", "short_answer"] if mode in {"exam_reverse", "hybrid"} else []
                lessons.append({
                    "order_index": idx,
                    "title": heading[:60],
                    "objectives": [f"掌握「{heading[:24]}」的核心定义与先修推导", f"能独立完成「{heading[:24]}」典型例题"],
                    "content_md": (
                        f"# {heading[:60]}\n\n"
                        f"> 【薄资料教学提示】本节基于{'教材目录与真题考纲叠加' if mode == 'hybrid' else '历年真题反推考纲' if mode == 'exam_reverse' else '教材目录大纲'}与通用学科知识生成，未核对教材原文，不引用具体教材页码，可随时补拍本节书页升级为精讲。\n\n"
                        f"## 核心概念与定义\n- 围绕 **{heading[:28]}** 建立知识骨架与适用前提。\n- 核心关系式：$f(x) = a x + b$。\n\n"
                        f"## 典型推导与易错边界\n1. 先明确定义域与先修条件。\n2. 再按步骤推导结论。\n"
                    ),
                    "exam_weight": weight,
                    "question_types": q_types,
                    "evidence": _fake_course_evidence(payload, idx - 1),
                    "knowledge_points": [
                        {"name": f"{heading[:16]}核心概念", "summary": f"{heading[:20]}的定义与判据", "importance": 5 if weight == "high" else 3}
                    ],
                })
            gaps = (
                ["边界条件与反例辨析（历年真题暂未直接设问，但属必考前置基础）", "跨章节综合证明题（建议结合教材例题补充）"]
                if mode in {"exam_reverse", "hybrid"} else []
            )
            scope_boundary = (
                f"已按教材《{book}》" + (f"（ISBN: {isbn}）" if isbn else "") + "锁定术语体系与先修边界"
                if mode in {"outline_only", "hybrid"} else "按历年真题高频考点反推知识拓扑"
            )
            return json.dumps({
                "title": str(payload.get("title") or f"{book}（{'考纲反推' if mode == 'exam_reverse' else '极简建课'}）"),
                "description": f"（测试模式）{scope_boundary}。" + (f" 已拆解真题样本（{len(exam_text)}字）。" if exam_text else ""),
                "scope_boundary": scope_boundary,
                "coverage_gaps": gaps,
                "lessons": lessons,
            }, ensure_ascii=False)
        if "任务：课程大纲" in task:
            payload = json.loads(messages[1]["content"])
            count = max(1, min(8, int(payload.get("lesson_count", 4))))
            title = payload.get("title") or payload.get("goal") or "课程"
            topics = {}
            for source in payload.get("sources", []):
                topics.setdefault(source["topic_id"], source)
            general = ("基本对象", "常用记号", "定义和判定", "典型推导", "反例分析", "综合题目", "迁移应用", "独立自检")
            lessons = []
            for index in range(count):
                if topics:
                    topic_id, source = list(topics.items())[index]
                    label = str(source.get("heading") or source["text"].splitlines()[0]).strip(" #").rstrip("。")[:36]
                    evidence = _fake_course_evidence({"sources": [source]})
                else:
                    topic_id, label, evidence = None, f"{title[:24]}{general[index]}", []
                lessons.append({"title": f"第 {index + 1} 课：{label}", "objectives": [f"说明{label}的适用条件"],
                                "assessment_focus": label, "topic_id": topic_id, "evidence": evidence})
            description = "（测试模式）按学习目标与先修条件规划课程。"
            return json.dumps({"title": f"（测试）{title}课程", "description": description, "lessons": lessons},
                              ensure_ascii=False)
        if "任务：课时内容" in task:
            payload = json.loads(messages[1]["content"])
            lessons = []
            for item in payload["lessons"]:
                focus = item["assessment_focus"]
                evidence = _fake_course_evidence(item)
                claim = f'> {evidence[0]["quote"]} [L{evidence[0]["source_id"]}]' if evidence else ""
                content = (
                    f"# {item['title']}\n\n## 核心概念\n{claim}\n"
                    f"[通用] 针对{focus}先列出已知条件，再逐项解释所用规则为什么适用于题面。\n\n"
                    "## 完整示例\n[通用]\n"
                    "输入：给定直角三角形两直角边分别为 3 和 4。\n"
                    "步骤：确认是直角三角形，将两个直角边代入 $a^2+b^2=c^2$ 并计算平方和。\n"
                    "结果：平方和为 25，斜边长度为 5。\n\n"
                    "## 易错点\n仅凭题目的标题作判断会忽略条件，应先检查给定数据。\n\n"
                    f"## 独立练习\n给定两边长为 5 和 12、夹角为 60 度的三角形，说明{focus}含有哪些适用条件。\n"
                )
                lessons.append({**item, "content_md": content, "evidence": evidence})
            return json.dumps({"lessons": lessons}, ensure_ascii=False)
        if "任务：主讲教练" in task:
            payload = json.loads(messages[1]["content"])
            content = str(payload.get("content_md") or "").strip()
            key_point = content.split("\n")[0][:40] or "本块核心概念"
            return json.dumps({
                "lecture_md": (
                    "## （测试模式）我们先把本块讲清楚\n\n"
                    f"{key_point}。我们先用一句话抓住主线，再看它在原文里的位置。\n\n"
                    "（依据：原文定义。）\n\n"
                    "## 一步步理解\n\n"
                    "第一步，先确认这个说法解决的是什么问题；第二步，再看它的适用条件。"
                    "你觉得哪一步最容易漏掉？\n\n"
                    "一句话小结：抓住主线与适用条件，下面用一道题检查理解。"
                ),
                "questions": [
                    {"stem": "根据本块原文，下列判断正确的是？", "type": "single_choice",
                     "options": [{"key": "A", "text": "与原文一致的判断"},
                                 {"key": "B", "text": "与原文相反的判断"}],
                     "answer": "A", "reason": "测试模式：原文明确支持该判断",
                     "pitfall": "测试模式：不要与相反说法混淆"},
                    {"stem": "请用自己的话概括本块的核心要点。", "type": "short_answer",
                     "options": [], "answer": key_point,
                     "reason": "测试模式：答出本块核心要点即可",
                     "pitfall": "测试模式：不要照抄整段原文"},
                ],
            }, ensure_ascii=False)
        if "任务：学习归纳" in task:
            try:
                payload = json.loads(messages[1]["content"])
            except (ValueError, TypeError):
                payload = {}
            blocks = [item for item in (payload.get("blocks") or []) if isinstance(item, dict)]
            block_id = blocks[0].get("block_id") if blocks else None
            return json.dumps({
                "drafts": [
                    {"name": f"（测试）本次要点{index + 1}",
                     "essence": "测试模式归纳的本质要点。",
                     "pitfall": "测试模式下需要注意的易错点。",
                     "source_block_id": block_id}
                    for index in range(3)
                ],
                "note_md": "（测试模式）本次学习整理了三个核心要点，先复习本质，再各做一道同类题检查易错点。",
            }, ensure_ascii=False)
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
            for index in range(payload["count"]):
                kind = types[index % len(types)]
                answer = {"single_choice": "A", "true_false": "true", "short_answer": "测试参考答案",
                          "calculation": "测试参考答案"}[kind]
                options = [{"key": "A", "text": "正确选项"}, {"key": "B", "text": "错误选项"}]
                questions.append({
                    **common, "type": kind,
                    "stem": f"根据资料回答第 {index + 1} 题的变式情境？" if payload.get("variant_instruction") else f"根据资料回答第 {index + 1} 题？",
                    "options": options if kind == "single_choice" else [],
                    "answer": answer, "explanation": "依据资料 [1]。",
                })
            return json.dumps(questions, ensure_ascii=False)
        if "任务：单词例句" in task:
            try:
                word = json.loads(messages[1]["content"]).get("word", "")
            except (ValueError, KeyError, TypeError, AttributeError):
                word = ""
            base = word or "word"
            return json.dumps({"examples": [
                {"en": f"We practiced how to use \"{base}\" in a short English sentence.",
                 "zh": f"我们练习了如何在简短英文句中使用“{base}”。"},
                {"en": f"The teacher gave us a clear example with the word \"{base}\".",
                 "zh": f"老师用“{base}”这个单词给我们举了一个清楚的例子。"},
            ]}, ensure_ascii=False)
        if "任务：单词音标" in task:
            try:
                word = json.loads(messages[1]["content"]).get("word", "")
            except (ValueError, KeyError, TypeError, AttributeError):
                word = ""
            return json.dumps({"phonetic_uk": f"uk-{word}", "phonetic_us": f"us-{word}"}, ensure_ascii=False)
        if "任务：论文四阶段导读" in task:
            payload = json.loads(messages[1]["content"])
            analysis = payload.get("analysis", {})

            def field(name):
                value = analysis.get(name)
                if isinstance(value, list):
                    value = "；".join(str(item) for item in value)
                return str(value or "原文未说明").strip()

            def build(index, field_name, question):
                text = field(field_name)
                return {
                    "goal": f"（测试模式）理解本阶段（第{index + 1}阶段）。",
                    "content_blocks": [{"kind": "text",
                                        "text": f"（测试模式）依据原文：{text[:200]}"}],
                    "analogy": f"（测试模式）第{index + 1}阶段的生活类比。",
                    "checkpoint": {"question": question, "answer": "测试参考答案要点",
                                   "explanation": "（测试模式）判分依据。",
                                   "anchors": {"correct_reasoning": "正确推理要点",
                                               "conclusion_only": "只有结论",
                                               "misconception": "常见误解"}},
                    "source_refs": [{"quote": text[:120], "locator": field_name}],
                }

            return json.dumps({"stages": [
                build(0, "research_question", "请说明这篇论文要解决什么问题？"),
                build(1, "methods", "请概括这篇论文的方法要点？"),
                build(2, "data_and_experiments", "实验如何支持论文的结论？"),
                build(3, "main_findings", "这篇论文的主要结论是什么？"),
            ]}, ensure_ascii=False)
        if "任务：论文导读检查点判分" in task:
            payload = json.loads(messages[1]["content"])
            answer = "".join(str(payload.get("answer", "")).casefold().split())
            reference = "".join(str(payload.get("reference", "")).casefold().split())
            if answer and answer == reference:
                return json.dumps({"verdict": "对", "feedback": "（测试模式）与参考答案要点一致。",
                                   "misconception": ""}, ensure_ascii=False)
            return json.dumps({"verdict": "错", "feedback": "（测试模式）与参考答案要点不符。",
                               "misconception": "（测试模式）可能误解了本阶段要点，建议重读讲解。"},
                              ensure_ascii=False)
        if "任务：自我评述诊断" in task:
            payload = json.loads(messages[1]["content"])
            stem = str(payload.get("stem") or "当前题目").strip()
            confidence = str(payload.get("confidence_level") or "guessed")
            note = str(payload.get("self_note") or "").strip()
            focus = note[:40] if note else ("排除法未验算核心条件" if confidence == "eliminated" else "靠直觉猜测，缺少正面推导")
            return json.dumps({
                "diagnosis": f"（测试模式）你在「{stem[:36]}」中虽然选对，但属于{confidence}（{focus}），尚未建立正面因果链路。",
                "probing_question": f"如果不借助选项排除，请用自己的话正面解释「{stem[:30]}」成立的必要前提是什么？",
                "variants": [
                    {
                        "type": "short_answer",
                        "stem": f"【去幸运化变式 1】去掉选项提示后，请直接写出「{stem[:28]}」的核心判定条件与推导结论。",
                        "options": [],
                        "answer": "需满足适用前提并按定义正面推导得出结论。",
                        "explanation": "（测试模式）改为简答以消除排除法与蒙猜空间，直接检验核心原理。",
                    },
                    {
                        "type": "single_choice",
                        "stem": f"【去幸运化变式 2】若将「{stem[:24]}」中的关键前提反转，下列结论依然成立的是？",
                        "options": [
                            {"key": "A", "text": "原结论不再成立，需按边界条件重新判定"},
                            {"key": "B", "text": "原结论无条件恒成立"},
                            {"key": "C", "text": "仅在数值翻倍时成立"},
                        ],
                        "answer": "A",
                        "explanation": "（测试模式）通过反转前提检验是否真正理解适用边界，而非死记表面特征。",
                    },
                ],
            }, ensure_ascii=False)
        if "任务：会话记忆提炼" in task:
            payload = json.loads(messages[1]["content"])
            questions = [str(q).strip() for q in (payload.get("questions") or []) if str(q).strip()]
            head = questions[0][:40] if questions else "本轮问答核心概念"
            return json.dumps({
                "title": f"提问记忆：{head[:24]}",
                "summary": f"（测试模式）学生围绕「{head}」展开了 {len(questions) or 1} 次追问，重点关注概念适用条件与推导步骤。",
                "error_tag": payload.get("error_tag") or "concept",
            }, ensure_ascii=False)
        if "任务：解题辅导" in task:
            return (
                "## 考查要点\n本题主要考查导数的定义，需要掌握幂函数求导与代入计算。\n"
                "知识点归类：导数定义、幂函数求导\n\n"
                "## 解题思路\n1. 明确函数与所求点。\n2. 求导函数。\n3. 代入得出结果。\n\n"
                "## 关键点\n先求导函数，再代入 $x=1$。\n\n"
                "## 步骤1：确定函数表达式\n我们先明确 $f(x)=x^2$，所求为 $f'(1)$。\n\n"
                "## 步骤2：求导函数\n由幂函数求导公式得 $f'(x)=2x$。\n\n"
                "## 步骤3：代入求值\n我们把 $x=1$ 代入导函数。\n"
                "$$\n\\begin{aligned}\nf'(1)&=2\\times 1\\\\\n&=2\n\\end{aligned}\n$$\n\n"
                "## 方法总结\n对于可用幂函数求导公式的函数，你可以先求导函数，再代入指定点求值。\n"
                "你独立完成下一道同类题的表现，可以帮助我们判断掌握层级。\n\n"
                "## 答案\n$$\n\\boxed{f'(1)=2}\n$$\n\n"
                "## 易错点\n注意，求导时要保留幂次产生的系数。\n\n"
                "## 理解检查\n轮到你思考，请求出 $g(x)=x^3$ 的导函数。\n"
            )
        # 对话系统消息附带资料上下文，资料标题也可能含“学科归档”。
        archive_task = task.split("\n资料上下文：\n", 1)[0]
        if "归档批次" in archive_task or "要点压缩" in archive_task:
            return json.dumps({"points": ["（测试）要点一", "（测试）要点二"]}, ensure_ascii=False)
        if "文档归档" in archive_task or "合并要点" in archive_task:
            return json.dumps({"summary": "（测试）文档摘要", "points": ["要点一"]}, ensure_ascii=False)
        if "学科归档" in archive_task:
            return json.dumps({
                "overview": "（测试）课程涵盖基础概念与应用，建议先学定义，再做练习。",
                "outline": [{"chapter": "第一章 基础概念", "points": ["（测试）掌握基本定义与适用条件。"]}],
                "exam_focus": ["基本定义", "公式应用", "适用条件"],
                "pitfalls": ["混淆概念", "忽略条件", "计算疏漏"],
                "priorities": ["先复习掌握度低的知识点", "重做错题", "整理章节联系"],
            }, ensure_ascii=False)
        context = task.split("资料上下文：\n", 1)[-1]
        return "（测试模式）根据资料…[1]" if context.startswith("[1] ") else "资料中未找到"

    def chat_stream(self, messages, temperature=0.3, max_tokens=8192):
        # 固定切成小段，测试覆盖增量到达与跨段引用编号。
        text = self.chat(messages)
        for index in range(0, len(text), 7):
            yield text[index:index + 7]


def get_llm():
    if os.environ.get("TESTING") == "1":
        return FakeLLM()
    if not resolve_effective_llm_config().api_key:
        raise LLMNotConfigured("未配置 DEEPSEEK_API_KEY，请在 .env 中填写后重启")
    return LLMClient()


def get_fast_llm():
    if os.environ.get("TESTING") == "1":
        return FakeLLM()
    config = resolve_effective_llm_config()
    if not config.api_key:
        raise LLMNotConfigured("未配置 DEEPSEEK_API_KEY，请在 .env 中填写后重启")
    return LLMClient(model=config.fast_model or config.model)


def get_course_writer():
    """Use the configured model's non-thinking mode for DeepSeek lecture prose."""
    client = get_fast_llm()
    if isinstance(client, LLMClient) and client.client.base_url.host == "api.deepseek.com":
        client.disable_thinking = True
    return client
