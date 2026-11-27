"""Versioned source snapshots and cached summaries for archive jobs."""

import json
from copy import deepcopy
from hashlib import sha256

from pydantic import BaseModel, ConfigDict, Field

from ..config import get_settings
from ..schemas import Nonempty
from . import prompts

SNAPSHOT_VERSION = 1
HASH_VERSION = "archive-input-v1"
SUMMARY_VERSION = "archive-summary-v1"
BATCH_CHARS = 8000
BATCH_CHUNKS = 8


class _Summary(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)


class _BatchSummary(_Summary):
    points: list[Nonempty] = Field(min_length=1)


class _DocumentSummary(_BatchSummary):
    summary: Nonempty


class _Outline(_BatchSummary):
    chapter: Nonempty


class _SubjectSummary(_Summary):
    overview: Nonempty = Field(max_length=300)
    outline: list[_Outline] = Field(min_length=1)
    exam_focus: list[Nonempty] = Field(min_length=1)
    pitfalls: list[Nonempty] = Field(min_length=1)
    priorities: list[Nonempty] = Field(min_length=1)


def _normalize(value):
    return value.replace("\r\n", "\n").replace("\r", "\n")


def _digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":")).encode("utf-8")).hexdigest()


def _versions():
    settings = get_settings()
    model = {"model": settings.deepseek_model, "base_url": settings.deepseek_base_url}
    return {
        "summary_version": SUMMARY_VERSION,
        "summary_signature": _digest({"version": SUMMARY_VERSION, "model": model,
                                      "prompts": [prompts.ARCHIVE_BATCH, prompts.ARCHIVE_DOC],
                                      "schemas": [_BatchSummary.model_json_schema(),
                                                  _DocumentSummary.model_json_schema()],
                                      "batch_chars": BATCH_CHARS, "batch_chunks": BATCH_CHUNKS}),
        "subject_version": _digest({"model": model, "prompt": prompts.ARCHIVE_SUBJECT,
                                    "schema": _SubjectSummary.model_json_schema()}),
    }


def _source_batches(source):
    # Legacy/imported chunks may exceed the normal chunker's size limit.
    batch, length = [], 0
    for chunk in source["chunks"]:
        for offset in range(0, len(chunk["text"]), BATCH_CHARS):
            content = chunk["text"][offset:offset + BATCH_CHARS]
            if batch and (len(batch) == BATCH_CHUNKS or length + len(content) > BATCH_CHARS):
                yield {"document_id": source["document_id"], "title": source["title"], "chunks": batch}
                batch, length = [], 0
            batch.append({"ordinal": chunk["ordinal"], "text": content})
            length += len(content)
    if batch:
        yield {"document_id": source["document_id"], "title": source["title"], "chunks": batch}


def _historical_manifest(result):
    """Recover only a verifiable ID set, independently of summary compatibility."""
    if not isinstance(result, dict):
        return {}
    manifest = result.get("source_manifest")
    if manifest is None:
        documents = result.get("documents")
        if not isinstance(documents, list):
            return {}
        manifest = [{"document_id": doc.get("id")} for doc in documents
                    if isinstance(doc, dict)]
    if not isinstance(manifest, list):
        return {}
    if any(not isinstance(item, dict) or not isinstance(item.get("document_id"), str)
           or not item["document_id"] for item in manifest):
        return {}
    indexed = {item["document_id"]: item for item in manifest}
    return indexed if len(indexed) == len(manifest) else {}


def _cache_valid(result, versions):
    try:
        if (not isinstance(result, dict) or result.get("snapshot_schema_version") != SNAPSHOT_VERSION
                or result.get("hash_version") != HASH_VERSION
                or result.get("summary_version") != versions["summary_version"]
                or result.get("summary_signature") != versions["summary_signature"]
                or result.get("truncated") is not False or not result.get("markdown")):
            return False
        if result.get("snapshot_checksum") != _digest({key: value for key, value in result.items()
                                                       if key != "snapshot_checksum"}):
            return False
        manifest = _historical_manifest(result)
        if len(manifest) != len(result["source_manifest"]):
            return False
        summaries = result["document_summaries"]
        if len(summaries) != len(manifest) or {item["document_id"] for item in summaries} != set(manifest):
            return False
        if result["documents"] != [{"id": item["document_id"], "title": item["title"]}
                                   for item in result["source_manifest"]]:
            return False
        for item in manifest.values():
            digest = item["content_hash"]
            if (item["complete"] is not True or len(digest) != 64
                    or any(char not in "0123456789abcdef" for char in digest)
                    or item["chunk_count"] < 1 or item["batch_count"] < 1):
                return False
        for summary in summaries:
            item = manifest[summary["document_id"]]
            _DocumentSummary.model_validate(summary)
            if (summary["complete"] is not True or summary["content_hash"] != item["content_hash"]
                    or summary["title"] != item["title"]):
                return False
        counts = dict.fromkeys(manifest, 0)
        for batch in result["batches"]:
            _BatchSummary.model_validate(batch)
            counts[batch["document_id"]] += 1
        if any(counts[key] != item["batch_count"] for key, item in manifest.items()):
            return False
        if len(result["context_hash"]) != 64:
            return False
        if manifest:
            _SubjectSummary.model_validate(result)
        else:
            if any(result[key] for key in ("outline", "exam_focus", "pitfalls", "priorities")):
                return False
        return True
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def _read_snapshot(snapshot):
    try:
        frozen = snapshot["data"]
        if snapshot["checksum"] != _digest(frozen):
            raise ValueError("checksum")
        if (frozen["snapshot_schema_version"] != SNAPSHOT_VERSION
                or frozen["hash_version"] != HASH_VERSION
                or any(frozen[key] != value for key, value in _versions().items())):
            raise ValueError("version")
        return deepcopy(frozen)
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("归档输入快照损坏或版本不兼容，请重新归档") from exc
