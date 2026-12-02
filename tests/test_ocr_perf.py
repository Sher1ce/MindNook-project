import asyncio
import importlib.util
import json
from pathlib import Path
from time import perf_counter, sleep

import httpx
import pytest

from app.config import Settings, get_settings
from app.services.materials import ocr, ocr_calibrate
from test_ocr import PNG


@pytest.mark.parametrize("text", [
    "setprecision(2）", "array[0］", "obj{a｝", '输出 "value”', "‘value'",
    "含有\u3000空格", "three   spaces", "使用Python程序", "结果123错误",
    "ASCII中文", "中文ASCII", "(already closed) then (2）",
    '"one” and "two”', '“one" and “two"',
])
def test_suspicious_features(text):
    assert ocr_calibrate.needs_calibration(text)


@pytest.mark.parametrize("text", [
    "", "普通中文，标点（正常）。", "doubled=12.3", "x = 12;", "two  spaces",
    '"straight quotes"', "“正常引号”", '"hello" and “world”',
    "(English) 与（中文）", "第7行修改为 cout << value;", "正文\nASCII",
    "(outer（inner）)",
    '“outer "inner" text”',
])
def test_clean_features(text):
    assert not ocr_calibrate.needs_calibration(text)


def test_nothing_to_fix_creates_no_worker_or_client(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("clean text must not initialize any async/network worker")

    monkeypatch.setattr(ocr_calibrate, "Thread", forbidden)
    monkeypatch.setattr(httpx, "AsyncClient", forbidden)
    monkeypatch.setattr(asyncio, "run", forbidden)
    blocks = [{"type": "text", "text": "普通中文。\ndoubled=12.3"},
              {"type": "code", "text": '    f(2）;   cout << "坏引号”;'}]
    started = perf_counter()
    result = ocr_calibrate.calibrate(blocks, Settings(_env_file=None, deepseek_api_key="key"))
    assert perf_counter() - started < 0.01
    assert result == {"blocks": blocks, "calibrated": False, "skip_reason": "nothing_to_fix"}


def test_trigger_precedes_deterministic_normalization(monkeypatch):
    calls = []

    async def request(text, config):
        calls.append(text)
        return json.dumps({"corrected": text})

    monkeypatch.setattr(ocr_calibrate, "_request_correction", request)
    original = [{"type": "text", "text": "setprecision(2）"}]
    result = ocr_calibrate.calibrate(original, Settings(_env_file=None, deepseek_api_key="key"))
    assert result["calibrated"]
    assert calls == ["setprecision(2)"]
    assert original[0]["text"] == "setprecision(2）"


@pytest.mark.parametrize("text,reason", [("clean text", "nothing_to_fix"), ("bad   spaces", None)])
def test_preview_calibration_timing(client, monkeypatch, text, reason):
    monkeypatch.setattr(get_settings(), "deepseek_api_key", "key")
    monkeypatch.setattr(ocr, "extract_items", lambda _: [{
        "box": [[0, 0], [100, 0], [100, 20], [0, 20]], "text": text, "score": 1,
    }])

    async def request(text, config):
        sleep(0.025)
        return json.dumps({"corrected": text})

    monkeypatch.setattr(ocr_calibrate, "_request_correction", request)
    result = client.post("/api/ocr/preview", files={"file": ("x.png", PNG)}).json()
    assert type(result["calibration_ms"]) is int
    assert result["calibration_skipped"] == result["skip_reason"] == reason
    if reason:
        assert result["calibration_ms"] == 0
    else:
        assert 20 <= result["calibration_ms"] <= result["elapsed_ms"]


def test_failed_request_reports_time_without_retry(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "deepseek_api_key", "key")
    monkeypatch.setattr(ocr, "extract_items", lambda _: [{
        "box": [[0, 0], [100, 0], [100, 20], [0, 20]], "text": "bad   spaces", "score": 1,
    }])
    calls = []

    def handle(request):
        calls.append(request)
        sleep(0.025)
        return httpx.Response(503)

    real_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: real_client(
        **kwargs, transport=httpx.MockTransport(handle)))
    result = client.post("/api/ocr/preview", files={"file": ("x.png", PNG)}).json()
    assert len(calls) == 1
    assert result["skip_reason"] == result["calibration_skipped"] == "request_failed"
    assert 20 <= result["calibration_ms"] <= result["elapsed_ms"]


def test_request_token_budget_scales_with_text(monkeypatch):
    text = "text   " * 100

    def handle(request):
        payload = json.loads(request.content)
        assert len(payload["messages"]) == 1
        assert payload["messages"][0]["role"] == "user"
        assert payload["max_tokens"] == int(len(text) * 1.3)
        return httpx.Response(200, json={"choices": [{"message": {
            "content": json.dumps({"corrected": text})}}]})

    real_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: real_client(
        **kwargs, transport=httpx.MockTransport(handle)))
    assert ocr_calibrate.calibrate([{"type": "text", "text": text}],
                                  Settings(_env_file=None, deepseek_api_key="key"))["calibrated"]


@pytest.fixture
def benchmark_module():
    path = Path(__file__).resolve().parents[1] / "scripts" / "tools" / "ocr_benchmark.py"
    spec = importlib.util.spec_from_file_location("ocr_benchmark", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_benchmark_recall_accuracy_and_order(benchmark_module):
    result = benchmark_module.score_lines(["abcde", "12345", "sidebar", "missing"],
                                          ["sidebar", "1234X", "abcde", "extra"])
    assert result["line_recall"] == 0.75
    assert result["char_accuracy"] == pytest.approx(16 / 17)
    assert result["missing_lines"] == ["missing"]
    assert result["extra_lines"] == ["extra"]


def test_benchmark_matching_is_one_to_one_at_threshold(benchmark_module):
    assert benchmark_module.score_lines(["abcde"] * 2, ["abcdX"])["matched_lines"] == 1
    assert benchmark_module.score_lines(["abcd"], ["abcX"])["matched_lines"] == 0
    # A greedy nearest match would consume abcde, preventing the second match.
    result = benchmark_module.score_lines(["abcdX", "xbcde"], ["abcde", "abcdY"])
    assert result["matched_lines"] == 2
    # An augmenting path must not sacrifice an exact match for two fuzzy ones.
    result = benchmark_module.score_lines(["abcde", "abcdf"], ["abcde", "abcdd"])
    assert result["char_edits"] == 1


def test_benchmark_empty_inputs_and_blank_indent(benchmark_module):
    assert benchmark_module.score_lines([], ["extra"])["line_recall"] == 1
    assert benchmark_module.score_lines(["truth"], [])["char_accuracy"] == 0
    assert benchmark_module.score_lines(["   abcde", ""], ["abcde   ", " "])["char_accuracy"] == 1
    result = benchmark_module.score_lines([f"missing-{i}" for i in range(12)], [])
    assert result["missing_line_count"] == 12 and len(result["missing_lines"]) == 10


def test_benchmark_character_accuracy_is_weighted(benchmark_module):
    result = benchmark_module.score_lines(["abcde", "0123456789"], ["abcdX", "012345678X"])
    assert result["char_accuracy"] == pytest.approx(13 / 15)
    assert benchmark_module.edit_distance("kitten", "sitting") == 3


@pytest.mark.parametrize("calibrate", [False, True])
def test_benchmark_cli_and_calibration_opt_in(benchmark_module, tmp_path, monkeypatch, calibrate):
    truth = tmp_path / "truth.txt"
    truth.write_text("text\ncode\nside\n", encoding="utf-8-sig")
    output = tmp_path / "nested" / "result.json"
    monkeypatch.setattr(ocr, "extract_items", lambda _: [])
    monkeypatch.setattr(benchmark_module.ocr_layout, "build_layout", lambda *args: {
        "lines": ["text", "code", "side"], "side_lines": ["side"],
        "blocks": [{"type": "text", "text": "text"}, {"type": "code", "text": "code"},
                   {"type": "text", "text": "side"}],
    })
    calls = []

    def correction(blocks, settings):
        calls.append(True)
        return {"blocks": blocks, "calibrated": True, "skip_reason": None}

    monkeypatch.setattr(ocr_calibrate, "calibrate", correction)
    argv = ["--image", str(tmp_path / "image.png"), "--truth", str(truth), "--output", str(output)]
    benchmark_module.main(argv + (["--calibrate"] if calibrate else []))
    result = json.loads(output.read_text(encoding="utf-8"))
    assert result["line_recall"] == result["char_accuracy"] == 1
    assert result["code_block_lines"] == result["side_lines"] == 1
    assert calls == ([True] if calibrate else [])
