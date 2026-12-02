import asyncio
import base64
from copy import deepcopy
import json
from pathlib import Path
from threading import Event
from time import perf_counter, sleep

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.config import Settings, get_settings
from app.models import Chunk
from app.services.materials import ocr, ocr_calibrate, ocr_layout, parsing


PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII="
)


def item(text, x=0, y=0, width=None, height=20):
    width = len(text) * 10 if width is None else width
    return {"box": [[x, y], [x + width, y], [x + width, y + height], [x, y + height]],
            "text": text, "score": 0.9}


def layout(items, width=1000):
    return ocr_layout.build_layout(items, width, 1000)


def test_same_row_number_and_code_merge_sorted_by_x():
    result = layout([item("cout << x;", x=45, y=1), item("5)", x=10)])
    assert result["lines"] == ["5) cout << x;"]
    assert result["blocks"] == [{"type": "code", "text": "5) cout << x;"}]


@pytest.mark.parametrize("label", ["1", "10", "5)", "10)"])
@pytest.mark.parametrize("gap,offset,merged", [
    (35, 8, True), (35.01, 8, False), (35, 8.01, False),
])
def test_short_label_merge_thresholds(label, gap, offset, merged):
    result = layout([item("x = 1;", x=len(label) * 10 + gap, y=offset), item(label)])
    assert len(result["lines"]) == (1 if merged else 2)
    if merged:
        assert result["lines"] == [f"{label} x = 1;"]


def test_long_label_keeps_standard_horizontal_threshold():
    assert len(layout([item("1234"), item("x = 1;", x=60)])["lines"]) == 2


def test_label_chain_keeps_rightmost_fragment_as_short_label():
    result = layout([item("5"), item("5)", x=40), item("x = 1;", x=90)])
    assert result["lines"] == ["5 5) x = 1;"]


def test_offset_sidebar_cannot_split_matching_label_and_code():
    result = layout([item("navigation", y=0, width=90, height=30),
                     item("3", x=300, y=15), item("3)", x=340, y=15),
                     item("using namespace std;", x=390, y=15)])
    assert "3 3) using namespace std;" in result["lines"]


def test_ten_numbered_code_lines_form_one_code_block():
    code = ["#include<iostream>", "#include<iomanip>", "using namespace std;",
            "int main() {", "cout << 1;", "float f = 1;", "cout << f;",
            "double d = 2;", "cout << d;", "}"]
    items = [item("Program", y=0)]
    for number, text in enumerate(code, 1):
        items.extend([item(str(number), y=number * 40),
                      item(text, x=len(str(number)) * 10 + 35, y=number * 40)])
    items.append(item("After the program", y=480))
    result = layout(list(reversed(items)), width=0)
    assert [block["type"] for block in result["blocks"]] == ["text", "code", "text"]
    assert result["blocks"][1]["text"].splitlines() == [
        f"{number} {text}" for number, text in enumerate(code, 1)]
    assert len(result["lines"]) == 12


def test_labels_beyond_merge_threshold_do_not_fragment_code_block():
    items = [item("Program")]
    for number, text in enumerate(["x = 1;", "y = 2;", "z = 3;"], 1):
        items.extend([item(str(number), y=number * 40),
                      item(f"{number})", x=40, y=number * 40),
                      item(text, x=200, y=number * 40)])
    items.append(item("After the program", y=200))
    result = layout(items, width=0)
    assert [block["type"] for block in result["blocks"]] == ["text", "code", "text"]
    assert len(result["blocks"][1]["text"].splitlines()) == 6
    assert "\n".join(result["lines"]) == "\n".join(b["text"] for b in result["blocks"])


def test_short_prose_next_to_code_is_not_promoted_to_code_label():
    result = layout([item("Note"), item("hi", y=40), item("x = 1;", x=200, y=40)])
    assert result["blocks"][0] == {"type": "text", "text": "Note\nhi"}


@pytest.mark.parametrize("y,height", [(11, 20), (20, 30), (30, 20)])
def test_vertical_rules_prevent_merge(y, height):
    result = layout([item("first", height=height), item("second", x=55, y=y)])
    assert result["lines"] == ["first", "second"]


@pytest.mark.parametrize("gap,merged", [(15, True), (15.01, False)])
def test_horizontal_threshold_is_inclusive(gap, merged):
    result = layout([item("hello"), item("world", x=50 + gap)])
    assert len(result["lines"]) == (1 if merged else 2)


def test_vertical_thresholds_are_inclusive():
    assert layout([item("hello"), item("world", x=50, y=10)])["lines"] == ["hello world"]


def test_local_height_prevents_large_distant_heading_from_merging_rows():
    items = [item("title", y=0, height=200)]
    items += [item("nearby", y=400), item("separate", x=70, y=411)]
    assert layout(items)["lines"] == ["title", "nearby", "separate"]


def test_mixed_chinese_english_fragments_have_separator():
    assert layout([item("输出"), item("value", x=25)])["lines"] == ["输出 value"]


def sidebar_items(label="目录", side_width=60, side_text=None):
    side = [item(side_text or f"{label}{i}", x=10, y=i * 40, width=side_width) for i in range(3)]
    body = [item(f"这是主要正文的第{i}行，包含完整解释和说明。", x=300, y=i * 40, width=550)
            for i in range(7)]
    return side + body


def test_sidebar_requires_three_conditions_and_keeps_all_content():
    items = sidebar_items()
    result = layout(items)
    assert result["lines"][-3:] == ["目录0", "目录1", "目录2"]
    assert result["blocks"][-1] == {"type": "text", "text": "目录0\n目录1\n目录2"}
    assert result["side_lines"] == ["目录0", "目录1", "目录2"]
    assert sorted(result["lines"]) == sorted(i["text"] for i in items)
    assert "\n".join(result["lines"]) == "\n".join(b["text"] for b in result["blocks"])


@pytest.mark.parametrize("label", ["A.", "B.", "C.", "D.", "1)", "10)"])
def test_sidebar_options_never_relocated(label):
    result = layout(sidebar_items(label=label))
    assert result["lines"][0] == f"{label}0"


@pytest.mark.parametrize("width,text", [(150, None), (151, None), (60, "这是十二个字符的边栏内容啊")])
def test_sidebar_width_and_length_are_strict(width, text):
    items = sidebar_items(side_width=width, side_text=text)
    assert layout(items)["lines"][0] == items[0]["text"]


def test_two_rows_do_not_establish_sidebar():
    items = [item("目录", x=10, y=i * 40) for i in range(2)]
    items += [item("长正文" * 8, x=300, y=i * 40) for i in range(2)]
    assert layout(items)["lines"][0] == "目录"


def test_balanced_columns_preserve_reading_order():
    items = [item(f"左栏{i}", x=10, y=i * 40) for i in range(4)]
    items += [item(f"右栏{i}", x=300, y=i * 40) for i in range(4)]
    assert layout(items)["lines"] == [value for i in range(4) for value in (f"左栏{i}", f"右栏{i}")]


def test_spanning_stem_excludes_sidebar():
    items = sidebar_items() + [item("横跨两栏的题干", x=10, y=300, width=800)]
    assert layout(items)["lines"][0] == "目录0"


def test_unknown_page_width_disables_sidebar_relocation():
    assert layout(sidebar_items(), width=0)["lines"][0] == "目录0"


def test_code_group_local_indent_blank_rows_and_cap():
    items = [item("正文说明", y=0), item("int main() {", x=200, y=40),
             item("x = 1;", x=240, y=80), item("", x=200, y=120, width=0),
             item("y = 2;", x=280, y=160), item("z = 3;", x=600, y=200),
             item("后续正文", y=240)]
    result = layout(items)
    assert [b["type"] for b in result["blocks"]] == ["text", "code", "text"]
    assert result["blocks"][1]["text"] == "int main() {\n    x = 1;\n\n        y = 2;\n" + " " * 32 + "z = 3;"
    assert "\n".join(result["lines"]) == "\n".join(b["text"] for b in result["blocks"])


def test_code_requires_two_distinct_signals():
    items = [item("a;b", y=0), item("#include <iostream>", y=40),
             item("x = 1;", y=80), item("just prose", x=100, y=120)]
    assert [b["type"] for b in layout(items)["blocks"]] == ["text", "code", "text"]


def test_adjacent_text_and_empty_layout():
    assert layout([]) == {"lines": [], "blocks": [], "side_lines": []}
    assert layout([item("正文一"), item("正文二", y=40)])["blocks"] == [
        {"type": "text", "text": "正文一\n正文二"}]


def settings(**kwargs):
    return Settings(_env_file=None, deepseek_api_key="test-key", **kwargs)


def response(monkeypatch, corrected):
    calls = []

    async def request(text, config):
        calls.append(text)
        return json.dumps({"corrected": corrected}, ensure_ascii=False)

    monkeypatch.setattr(ocr_calibrate, "_request_correction", request)
    return calls


def test_calibrate_accepts_safe_changes_only_and_keeps_code(monkeypatch):
    original = "输出 value   = 12，结果 正确。\n下一行保持内容。"
    corrected = "输出 value = 12,结果 正确。\n下一行保持内容。"
    calls = response(monkeypatch, corrected)
    blocks = [{"type": "text", "text": original}, {"type": "code", "text": "x = 12;\n    y++;"}]
    saved = deepcopy(blocks)
    result = ocr_calibrate.calibrate(blocks, settings())
    assert result == {"blocks": [{"type": "text", "text": corrected}, blocks[1]],
                      "calibrated": True, "skip_reason": None}
    assert calls == [original]
    assert blocks == saved


@pytest.mark.parametrize("with_blank_lines", [False, True])
def test_calibrate_batches_all_text_once_and_restores_blocks(monkeypatch, with_blank_lines):
    blocks = [
        {"type": "text", "text": "第一段OCR，内容。\n第二行，内容。"},
        {"type": "code", "text": "x = 12;\n    y++;"},
        {"type": "text", "text": "第三行，内容。"},
        {"type": "text", "text": "第四行，内容。\n第五行，内容。"},
        {"type": "code", "text": 'cout << "，";'},
        {"type": "text", "text": "末段，内容。"},
    ]
    if with_blank_lines:
        blocks[0]["text"] += "\n"
        blocks[3]["text"] = "\n" + blocks[3]["text"]
        blocks.insert(2, {"type": "text", "text": ""})
        blocks.append({"type": "text", "text": " \n"})
    saved = deepcopy(blocks)
    combined = "\n".join(block["text"] for block in blocks if block["type"] == "text")
    calls = response(monkeypatch, combined.replace("，", ","))

    result = ocr_calibrate.calibrate(blocks, settings())

    assert len(calls) == 1
    assert calls == [combined]
    expected = [{**block, "text": block["text"].replace("，", ",")}
                if block["type"] == "text" else block for block in blocks]
    assert result == {"blocks": expected, "calibrated": True, "skip_reason": None}
    assert blocks == saved


@pytest.mark.parametrize("corrected", ["第一段OCR，内容。第二段，内容。", "第一段OCR，内容。\n第二段，内容。\n"])
def test_calibrate_rejects_combined_line_count_mismatch(monkeypatch, corrected):
    blocks = [{"type": "text", "text": "第一段OCR，内容。"},
              {"type": "code", "text": "x = 1;\ny = 2;"},
              {"type": "text", "text": "第二段，内容。"}]
    calls = response(monkeypatch, corrected)
    assert ocr_calibrate.calibrate(blocks, settings()) == {
        "blocks": blocks, "calibrated": False, "skip_reason": "validation_failed"}
    assert calls == ["第一段OCR，内容。\n第二段，内容。"]


def test_calibrate_preserves_per_block_length_validation(monkeypatch):
    blocks = [{"type": "text", "text": "字，"},
              {"type": "text", "text": "保持OCR原有正文内容。" * 10}]
    # The combined length passes, but the first block exceeds the original 25% limit.
    corrected = "字，，，\n" + blocks[1]["text"]
    assert ocr_calibrate._valid("\n".join(b["text"] for b in blocks), corrected)
    response(monkeypatch, corrected)
    assert ocr_calibrate.calibrate(blocks, settings()) == {
        "blocks": blocks, "calibrated": False, "skip_reason": "validation_failed"}


@pytest.mark.parametrize("corrected", [
    "输出 value = 13，结果正确。\n下一行内容。",  # number
    "输出 values = 12，结果正确。\n下一行内容。",  # identifier
    "输出 value = 12，结果正确。下一行内容。",  # newline
    "下一行内容。\n输出 value = 12，结果正确。",  # line order
    "输出 value + 12，结果正确。\n下一行内容。",  # operator
    "输出 value = 12，结果错误。\n下一行内容。",  # prose rewrite
    "输出 value = 12，结果正确。。。。。。。。。。。。。。。。。。\n下一行内容。",  # length
    None, 123, ["invalid"],
])
def test_calibrate_rejects_unsafe_changes(monkeypatch, corrected):
    blocks = [{"type": "text", "text": "输出value = 12，结果正确。\n下一行内容。"}]
    response(monkeypatch, corrected)
    assert ocr_calibrate.calibrate(blocks, settings()) == {
        "blocks": blocks, "calibrated": False, "skip_reason": "validation_failed"}


@pytest.mark.parametrize("old,new", [("x + y + x", "x + x + y"), ("a_b", "a b"),
                                     ("x[1]", "x(1)"), ("a < b", "a > b"),
                                     ("a & b", "a ! b"), ("数值①", "数值②")])
def test_protected_token_order_brackets_and_noneditable_symbols(old, new):
    assert not ocr_calibrate._valid(old, new)


@pytest.mark.parametrize("raw", ["not json", "[]", "{}", '{"corrected": false}', '"text"'])
def test_calibrate_rejects_malformed_output(monkeypatch, raw):
    async def request(*args):
        return raw

    monkeypatch.setattr(ocr_calibrate, "_request_correction", request)
    assert ocr_calibrate.calibrate([{"type": "text", "text": "原文   。"}], settings())["skip_reason"] == "validation_failed"


def test_validation_failure_rolls_back_all_text_blocks(monkeypatch):
    blocks = [{"type": "text", "text": "文本OCR，内容。"}, {"type": "code", "text": "x=1;"},
              {"type": "text", "text": "值为123。"}]

    async def request(text, config):
        return json.dumps({"corrected": text.replace("，", ",").replace("123", "124")})

    monkeypatch.setattr(ocr_calibrate, "_request_correction", request)
    result = ocr_calibrate.calibrate(blocks, settings())
    assert result["blocks"] == blocks and result["skip_reason"] == "validation_failed"


@pytest.mark.parametrize("error", [TimeoutError(), httpx.ReadTimeout("timeout"), httpx.ConnectTimeout("timeout")])
def test_calibration_timeout_returns_original(monkeypatch, error):
    async def request(*args):
        raise error

    monkeypatch.setattr(ocr_calibrate, "_request_correction", request)
    blocks = [{"type": "text", "text": "保留OCR原文。"}]
    assert ocr_calibrate.calibrate(blocks, settings()) == {
        "blocks": blocks, "calibrated": False, "skip_reason": "timeout"}


def test_deadline_covers_combined_request_and_returns_original(monkeypatch):
    calls = []

    async def request(text, config):
        calls.append(text)
        await asyncio.sleep(1.6)
        return json.dumps({"corrected": text.replace("，", ",")})

    monkeypatch.setattr(ocr_calibrate, "_request_correction", request)
    blocks = [{"type": "text", "text": "文本OCR，内容。"}, {"type": "code", "text": "x=1;"},
              {"type": "text", "text": "第二段，内容。"}]
    started = perf_counter()
    result = ocr_calibrate.calibrate(blocks, settings(ocr_llm_fix_timeout=1))
    assert 0.9 <= perf_counter() - started < 1.4
    assert calls == ["文本OCR，内容。\n第二段，内容。"]
    assert result == {"blocks": blocks, "calibrated": False, "skip_reason": "timeout"}


@pytest.mark.parametrize("phase", ["setup", "cleanup"])
def test_hard_deadline_covers_blocking_http_client_lifecycle(monkeypatch, phase):
    finished = Event()
    real_client = httpx.AsyncClient

    class SlowClient:
        def __init__(self, **kwargs):
            if phase == "setup":
                sleep(1.8)
            self.client = real_client(**kwargs, transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json={"choices": [
                    {"message": {"content": '{"corrected":"Original   text."}'}}]})))

        async def __aenter__(self):
            return await self.client.__aenter__()

        async def __aexit__(self, *args):
            try:
                if phase == "cleanup":
                    sleep(1.8)
                return await self.client.__aexit__(*args)
            finally:
                finished.set()

    monkeypatch.setattr(httpx, "AsyncClient", SlowClient)
    blocks = [{"type": "text", "text": "Original   text."}]
    try:
        started = perf_counter()
        result = ocr_calibrate.calibrate(blocks, settings(ocr_llm_fix_timeout=1))
        elapsed = perf_counter() - started
        assert 0.9 <= elapsed <= 1.5
        assert result == {"blocks": blocks, "calibrated": False, "skip_reason": "timeout"}
    finally:
        assert finished.wait(3)


def test_hard_deadline_covers_slow_cancellation_cleanup(monkeypatch):
    finished = Event()

    async def request(*args):
        try:
            await asyncio.sleep(10)
        finally:
            sleep(0.8)
            finished.set()

    monkeypatch.setattr(ocr_calibrate, "_request_correction", request)
    blocks = [{"type": "text", "text": "Original   text."}]
    try:
        started = perf_counter()
        result = ocr_calibrate.calibrate(blocks, settings(ocr_llm_fix_timeout=1))
        assert 0.9 <= perf_counter() - started <= 1.5
        assert result == {"blocks": blocks, "calibrated": False, "skip_reason": "timeout"}
    finally:
        assert finished.wait(3)


def test_deadline_covers_connection_attempts_and_retries(monkeypatch):
    attempts = []
    finished = Event()

    async def request(*args):
        try:
            for attempt in range(10):
                attempts.append(attempt)
                try:
                    await asyncio.sleep(0.35)
                    raise httpx.ConnectError("retryable connection failure")
                except httpx.ConnectError:
                    continue
        finally:
            finished.set()

    monkeypatch.setattr(ocr_calibrate, "_request_correction", request)
    blocks = [{"type": "text", "text": "Original   text."}]
    try:
        started = perf_counter()
        result = ocr_calibrate.calibrate(blocks, settings(ocr_llm_fix_timeout=1))
        assert 0.9 <= perf_counter() - started <= 1.5
        assert len(attempts) == 3
        assert result == {"blocks": blocks, "calibrated": False, "skip_reason": "timeout"}
    finally:
        assert finished.wait(3)


@pytest.mark.parametrize("mode,reason", [("no_key", "no_key"), ("disabled", "disabled"), ("code", "no_text")])
def test_calibrate_immediate_skip_without_client(monkeypatch, mode, reason):
    def forbidden(*args):
        pytest.fail("跳过时不得创建客户端或事件循环")

    monkeypatch.setattr(ocr_calibrate.asyncio, "run", forbidden)
    config = settings(ocr_llm_fix=mode != "disabled")
    if mode == "no_key":
        config.deepseek_api_key = "  "
    blocks = [{"type": "code" if mode == "code" else "text", "text": "x=1;"}]
    started = perf_counter()
    result = ocr_calibrate.calibrate(blocks, config)
    assert perf_counter() - started < 0.05
    assert result == {"blocks": blocks, "calibrated": False, "skip_reason": reason}


def test_service_error_is_a_safe_skip(monkeypatch):
    async def request(*args):
        raise RuntimeError("unavailable")

    monkeypatch.setattr(ocr_calibrate, "_request_correction", request)
    blocks = [{"type": "text", "text": "保留OCR。"}]
    result = ocr_calibrate.calibrate(blocks, settings())
    assert result == {"blocks": blocks, "calibrated": False, "skip_reason": "request_failed"}


def test_actual_request_contract_with_mock_transport(monkeypatch):
    def handle(request):
        assert str(request.url) == "https://api.deepseek.com/chat/completions"
        assert request.headers["Authorization"] == "Bearer test-key"
        payload = json.loads(request.content)
        assert payload["response_format"] == {"type": "json_object"}
        assert payload["messages"] == [{"role": "user", "content": ocr_calibrate._PROMPT + "\n\nOCR 文本：\n原文OCR，内容。"}]
        assert payload["max_tokens"] == 256
        assert "行序" in payload["messages"][0]["content"]
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"corrected":"原文OCR,内容。"}'}}]})

    real_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: real_client(
        **kwargs, transport=httpx.MockTransport(handle)))
    result = ocr_calibrate.calibrate([{"type": "text", "text": "原文OCR，内容。"}], settings())
    assert result["calibrated"] and result["blocks"][0]["text"] == "原文OCR,内容。"


def test_settings_env_switch_and_timeout_validation(monkeypatch):
    monkeypatch.delenv("OCR_LLM_FIX_TIMEOUT", raising=False)
    assert settings().ocr_llm_fix_timeout == 8.0
    monkeypatch.setenv("OCR_LLM_FIX", "off")
    monkeypatch.setenv("OCR_LLM_FIX_TIMEOUT", "10")
    config = Settings(_env_file=None)
    assert config.ocr_llm_fix is False and config.ocr_llm_fix_timeout == 10
    for value in (0.9, 10.1):
        with pytest.raises(ValidationError):
            settings(ocr_llm_fix_timeout=value)


def test_extract_items_filters_and_retains_geometry(monkeypatch):
    kept = item("有效")
    results = [(kept["box"], " 有效 ", 0.5), (kept["box"], "低分", 0.49), (kept["box"], "  ", 1)]
    monkeypatch.setattr(ocr, "_get_engine", lambda: lambda path: (results, None))
    assert ocr.extract_items(Path("test.png")) == [{**kept, "score": 0.5}]


def test_extract_lines_delegates_layout_and_wraps_failure(monkeypatch):
    items = [item("原文")]
    monkeypatch.setattr(ocr, "extract_items", lambda path: items)
    monkeypatch.setattr(ocr, "image_size", lambda path: (1000, 100))
    calls = []

    def build(data, width, height):
        calls.append((data, width, height))
        return {"lines": ["重建行"], "blocks": []}

    monkeypatch.setattr(ocr_layout, "build_layout", build)
    assert ocr.extract_lines(Path("test.png")) == ["重建行"]
    assert calls == [(items, 1000, 100)]

    def fail(*args):
        raise ValueError("bad layout")

    monkeypatch.setattr(ocr_layout, "build_layout", fail)
    with pytest.raises(ocr.OcrError, match="bad layout"):
        ocr.extract_lines(Path("test.png"))


def test_preview_exposes_calibrated_blocks_and_preserves_code(client, monkeypatch):
    items = [item("说明OCR，内容。"), item("int main() {", x=40, y=40), item("x = 1;", x=80, y=80)]
    monkeypatch.setattr(ocr, "extract_items", lambda path: items)
    monkeypatch.setattr(get_settings(), "deepseek_api_key", "test-key")
    calls = response(monkeypatch, "说明OCR,内容。")
    result = client.post("/api/ocr/preview", files={"file": ("shot.png", PNG)}).json()
    assert result["blocks"] == [{"type": "text", "text": "说明OCR,内容。"},
                                {"type": "code", "text": "int main() {\n    x = 1;"}]
    assert result["calibrated"] is True and result["skip_reason"] is None
    assert type(result["calibration_ms"]) is int
    assert result["calibration_skipped"] is None
    assert result["text"] == "说明OCR,内容。\nint main() {\n    x = 1;"
    assert result["line_count"] == 3
    assert calls == ["说明OCR，内容。"]


def test_preview_skip_reason_and_unknown_dimensions(client, monkeypatch):
    monkeypatch.setattr(ocr, "extract_items", lambda path: [item("正文")])
    monkeypatch.setattr(ocr, "image_size", lambda path: (0, 0))
    result = client.post("/api/ocr/preview", files={"file": ("shot.png", PNG)}).json()
    assert result["blocks"] == [{"type": "text", "text": "正文"}]
    assert result["calibrated"] is False and result["skip_reason"] == "no_key"
    assert result["calibration_ms"] == 0
    assert result["calibration_skipped"] == "no_key"
    assert result["width"] == result["height"] == 0


def mock_image_blocks(monkeypatch):
    blocks = [{"type": "text", "text": "正文说明"},
              {"type": "code", "text": "int main() {\n    x = 1;\n}"},
              {"type": "text", "text": "后续正文"},
              {"type": "code", "text": "if (x) {\n        y++;\n}"}]
    monkeypatch.setattr(ocr, "extract_items", lambda path: [item("ignored")])
    monkeypatch.setattr(ocr_layout, "build_layout", lambda *args: {"lines": [], "blocks": blocks})
    return blocks


def test_image_pages_use_blocks_and_preserve_code_indent(tmp_path, monkeypatch):
    blocks = mock_image_blocks(monkeypatch)
    (tmp_path / "test.png").write_bytes(PNG)
    pages = parsing.parse_file(tmp_path / "test.png", "image")
    assert [(p.locator, p.text) for p in pages] == [
        ("截图正文", "正文说明\n后续正文"), ("截图代码1", blocks[1]["text"]), ("截图代码2", blocks[3]["text"])]


def test_upload_stores_code_indentation_in_chunks(client, db_session, monkeypatch):
    blocks = mock_image_blocks(monkeypatch)
    result = client.post("/api/documents/upload", files={"file": ("test.png", PNG)}).json()
    assert result["status"] == "ready"
    chunks = db_session.scalars(select(Chunk).where(Chunk.document_id == result["id"])).all()
    text = "\n".join(chunk.text for chunk in chunks)
    assert blocks[1]["text"] in text and blocks[3]["text"] in text


def test_image_with_only_code_has_no_empty_body_page(tmp_path, monkeypatch):
    (tmp_path / "test.png").write_bytes(PNG)
    monkeypatch.setattr(ocr, "extract_items", lambda path: [])
    monkeypatch.setattr(ocr_layout, "build_layout", lambda *args: {
        "blocks": [{"type": "text", "text": " "}, {"type": "code", "text": "    x=1;"}], "lines": []})
    pages = parsing.parse_file(tmp_path / "test.png", "image")
    assert [(p.text, p.locator) for p in pages] == [("    x=1;", "截图代码1")]
