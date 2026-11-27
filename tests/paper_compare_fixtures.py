import json
import shutil
import subprocess
import unicodedata
from copy import deepcopy
from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from sqlalchemy import func, select

from app import db
from app.llm import FakeLLM
from app.models import Chunk, Document, PaperAnalysis, PaperComparison


@pytest.fixture
def sources(client, db_session):
    result = []
    for index in range(6):
        document = Document(title=f"论文 {index}", source_type="pdf", status="ready",
                            source_url=f"https://papers.example/paper{index}.pdf")
        db_session.add(document)
        db_session.flush()
        db_session.add(Chunk(document_id=document.id, ordinal=0, locator="p.1",
                             text=f"论文 {index} 研究使用图神经网络预测细胞状态，样本来自不同实验。" * 8))
        record = PaperAnalysis(document_id=document.id, title=document.title, source_url=document.source_url,
                               result={"research_question": "细胞状态预测", "methods": "图神经网络",
                                       "data_and_experiments": "原文未说明", "main_findings": ["研究结论"],
                                       "limitations": ["样本有限"], "reproducibility": ["原文未说明"],
                                       "glossary": [], "key_formulas": []})
        db_session.add(record)
        db_session.flush()
        result.append({"analysis_id": record.id, "document_id": document.id})
    db_session.commit()
    return result


def post_compare(client, sources, count=2, **extra):
    return client.post("/api/papers/compare", json={
        "sources": [{"analysis_id": item["analysis_id"]} for item in sources[:count]], **extra})


def assert_empty(db_session):
    assert db_session.scalar(select(func.count()).select_from(PaperComparison)) == 0
    assert db_session.scalar(select(func.count()).select_from(Document).where(Document.source_type == "text")) == 0


@pytest.fixture
def verified_metrics(sources, db_session, monkeypatch):
    contexts = [{"metric": "accuracy", "dataset": "cells", "split": "test", "task": "classification",
                 "unit": "%", "direction": "higher", "setting": "seed42", "value": str(90 + index)}
                for index in range(2)]
    quotes = []
    for source, context in zip(sources, contexts):
        quote = "; ".join(f"{key}: {value}" for key, value in context.items()) + f"; accuracy {context['value']}%"
        quotes.append(quote)
        db_session.scalar(select(Chunk).where(Chunk.document_id == source["document_id"])).text = quote
    db_session.commit()
    original = FakeLLM.chat

    def grounded(self, messages, **kwargs):
        result = json.loads(original(self, messages, **kwargs))
        if "字段抽取" in messages[0]["content"]:
            payload = json.loads(messages[1]["content"])
            index = payload["ref_no"] - 1
            result["fields"][3].update(text=f"accuracy {contexts[index]['value']}%", status="reported",
                metric_context=contexts[index], evidence=[{"ref_no": index + 1,
                    "locator": payload["sources"][0]["locator"], "quote": quotes[index]}])
        return json.dumps(result)

    monkeypatch.setattr(FakeLLM, "chat", grounded)
    return contexts, quotes, grounded


def forge_invalid_evidence(original, fault):
    def forge(self, messages, **kwargs):
        result = json.loads(original(self, messages, **kwargs))
        extraction = "字段抽取" in messages[0]["content"]
        if extraction and fault in {"quote", "ref", "locator_and_quote"}:
            evidence = result["fields"][0]["evidence"][0]
            if fault == "ref":
                evidence["ref_no"] = 5
            else:
                evidence["quote"] = "伪造数据"
                if fault == "locator_and_quote":
                    evidence["locator"] = "伪造位置"
        elif extraction and fault == "missing_field":
            result["fields"].pop()
        elif extraction and fault == "duplicate_field":
            result["fields"][-1] = deepcopy(result["fields"][0])
        elif extraction and fault == "field_order":
            result["fields"].reverse()
        elif not extraction:
            claim = result["differences"][0]
            if fault == "claim_ref":
                claim["ref_nos"] = [1, 5]
            elif fault == "claim_coverage":
                claim["evidence"] = claim["evidence"][:1]
            elif fault == "claim_one_ref":
                claim["ref_nos"] = [1]
                claim["evidence"] = claim["evidence"][:1]
            elif fault == "scenario_reported":
                result["applicability"][0]["kind"] = "reported"
            elif fault == "inline_ref":
                claim["text"] += "[P99]"
        return json.dumps(result, ensure_ascii=False)

    return forge


def vary_evidence(original, sources, stage, variation):
    def vary(self, messages, **kwargs):
        result = json.loads(original(self, messages, **kwargs))
        extraction = "字段抽取" in messages[0]["content"]
        if extraction != (stage == "extract"):
            return json.dumps(result)
        claims = result["fields"] if extraction else [claim for section in result.values() for claim in section]
        for claim in claims:
            for item in claim["evidence"]:
                if variation == "locator":
                    item["locator"] = "伪造位置"
                elif variation == "other_locator":
                    # Even an existing locator must not override the quote's real source.
                    with db.SessionLocal() as session:
                        other = session.scalar(select(Chunk).where(
                            Chunk.document_id == sources[item["ref_no"] - 1]["document_id"], Chunk.ordinal == 1))
                        item["locator"] = f"p.2 [chunk:{other.id}]"
                elif variation == "whitespace":
                    item["quote"] = " \n\t".join(item["quote"])
                elif variation == "nfkc":
                    item["quote"] = unicodedata.normalize("NFKC", item["quote"])
                else:
                    item["quote"] = item["quote"].upper()
        return json.dumps(result)

    return vary


def forge_noncontiguous_evidence(original, stage, fault, texts):
    def forge(self, messages, **kwargs):
        result = json.loads(original(self, messages, **kwargs))
        extraction = "字段抽取" in messages[0]["content"]
        if extraction != (stage == "extract"):
            return json.dumps(result)
        claim = result["fields"][0] if extraction else result["differences"][0]
        item = claim["evidence"][0]
        if fault == "whitespace_only":
            item["quote"] = " \n\t\u3000"
        elif fault == "other_paper":
            item["quote"] = texts[2 - item["ref_no"]].strip()
        elif fault == "joined_sources":
            item["quote"] = texts[item["ref_no"] - 1] + "Another separate source reports 41.8 BLEU."
        elif fault == "paraphrase":
            item["quote"] = "The paper achieves a perfect 100 percent score."
        elif fault == "punctuation":
            item["quote"] = texts[item["ref_no"] - 1].replace(".", ",")
        else:
            item["quote"] = "Additional separate evidence outside the extracted quote."
        return json.dumps(result)

    return forge


def render_export_markdown(markdown):
    script = r'''
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
const req = createRequire(process.cwd() + '/frontend/package.json');
const React = req('react');
const {renderToStaticMarkup} = req('react-dom/server');
const {default: Markdown} = await import(pathToFileURL(req.resolve('react-markdown')));
const {default: gfm} = await import(pathToFileURL(req.resolve('remark-gfm')));
let input = '';
process.stdin.setEncoding('utf8');
for await (const part of process.stdin) input += part;
process.stdout.write(renderToStaticMarkup(React.createElement(Markdown, {children: input, remarkPlugins: [gfm]})));
'''
    rendered = subprocess.run([shutil.which("node"), "--input-type=module", "-e", script], input=markdown,
                              cwd=Path(__file__).resolve().parents[1], capture_output=True,
                              text=True, encoding="utf-8", timeout=30)
    assert rendered.returncode == 0, rendered.stderr
    return BeautifulSoup(rendered.stdout, "html.parser")
