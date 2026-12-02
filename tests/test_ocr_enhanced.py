from base64 import b64decode
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
from PIL import Image

from app.routers.materials import ocr as router_ocr
from app.config import Settings
from app.services.materials import ocr, ocr_calibrate, ocr_layout, ocr_vision


def _image(left="white", right="black", size=(60, 30)):
    image = Image.new("RGB", size, left)
    image.paste(right, (size[0] // 2, 0, *size))
    return image


def _png(size=(60, 30)) -> bytes:
    buffer = BytesIO()
    _image(size=size).save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.fixture
def settings(monkeypatch):
    config = Settings(_env_file=None, vision_model="", vision_api_key="", vision_base_url="",
                      deepseek_api_key="", deepseek_base_url="https://fallback.example/v1")
    monkeypatch.setattr(router_ocr, "get_settings", lambda: config)
    return config


def test_preprocess_transposes_exif_downscales_and_cleans_up(tmp_path):
    source = tmp_path / "rotated.jpg"
    image = _image()
    exif = image.getexif()
    exif[274] = 6
    image.save(source, exif=exif)
    original = source.read_bytes()
    with pytest.raises(RuntimeError, match="downstream failure"), ocr.preprocess_image(source, 40) as processed:
        assert processed != source
        with Image.open(processed) as result:
            assert result.size == (20, 40) and result.mode == "RGB"
            assert result.getexif().get(274) is None
            assert result.getpixel((5, 4))[0] > 240
            assert result.getpixel((5, 35))[0] < 15
        raise RuntimeError("downstream failure")
    assert not processed.exists()
    assert source.read_bytes() == original


def test_preprocess_adjusts_only_low_contrast(tmp_path):
    source = tmp_path / "screenshot.png"
    _image().save(source)
    with ocr.preprocess_image(source) as processed:
        assert processed == source

    _image("#808080", "#606060").save(source)
    with ocr.preprocess_image(source) as processed:
        assert processed != source
        with Image.open(processed) as result:
            darkest, lightest = result.convert("L").getextrema()
            assert 0 < darkest < 96 < 128 < lightest < 255
    assert not processed.exists()


@pytest.mark.parametrize(("scores", "expected"), [
    ([], (None, True)),
    ([0.7021, 0.90124], (0.8017, False)),
    ([0.78], (0.78, False)),
    ([0.77999], (0.78, True)),
])
def test_confidence(scores, expected):
    assert ocr.compute_confidence([{"score": score} for score in scores]) == expected


def test_capabilities_requires_model_and_key(client, settings):
    settings.vision_model = "  vision-model  "
    settings.vision_api_key = "  "
    response = client.get("/api/ocr/capabilities")
    assert response.status_code == 200
    assert response.json() == {"vision_available": False, "vision_model": None}

    settings.deepseek_api_key = "  fallback-key  "
    response = client.get("/api/ocr/capabilities")
    assert response.status_code == 200
    assert response.json() == {"vision_available": True, "vision_model": "vision-model"}
    settings.vision_model = "  "
    assert client.get("/api/ocr/capabilities").json()["vision_available"] is False


def test_preview_default_fast_keeps_compatibility(client, settings, monkeypatch):
    original_size = (2400, 1200)
    processed_paths = []

    def extract(path):
        processed_paths.append(path)
        assert ocr.image_size(path) == (2200, 1100)
        return [{"box": [[0, 0], [80, 0], [80, 20], [0, 20]], "text": "line", "score": 0.73}]

    layout = Mock(wraps=ocr_layout.build_layout)
    monkeypatch.setattr(ocr_layout, "build_layout", layout)
    monkeypatch.setattr(ocr, "extract_items", extract)
    response = client.post("/api/ocr/preview", files={"file": ("page.png", _png(original_size))})
    assert response.status_code == 200, response.text
    result = response.json()
    assert (result["width"], result["height"]) == original_size
    assert (result["text"], result["line_count"]) == ("line", 1)
    assert result["blocks"] == [{"type": "text", "text": "line"}]
    assert result["calibrated"] is False
    assert result["calibration_skipped"] == result["skip_reason"] == "no_key"
    assert result["calibration_ms"] == 0
    assert result["mode_used"] == "fast" and result["vision_available"] is False
    assert result["avg_confidence"] == 0.73 and result["low_confidence"] is True
    assert layout.call_args.args[1:] == (2200, 1100)
    assert len(processed_paths) == 1 and not processed_paths[0].exists()


def test_preview_vision_without_configuration(client, settings, monkeypatch):
    provider = Mock(side_effect=AssertionError("disabled vision must not initialize a client"))
    monkeypatch.setattr(ocr_vision, "OpenAI", provider)
    response = client.post("/api/ocr/preview?mode=vision", files={"file": ("page.png", _png())})
    assert response.status_code == 400
    assert response.json()["detail"] == "尚未配置视觉模型（VISION_MODEL），请先在环境变量中配置后再使用高精度公式识图"
    provider.assert_not_called()


@pytest.mark.parametrize("dedicated_key", [False, True])
def test_preview_vision_transcribes_math(client, settings, monkeypatch, dedicated_key):
    settings.vision_model = " vision-model "
    settings.deepseek_api_key = " fallback-key "
    if dedicated_key:
        settings.vision_api_key = " vision-key "
        settings.vision_base_url = " https://vision.example/v1 "
    markdown = "行内公式 $x^2$\n" + r"$$\int_0^1 x\,dx$$"
    provider = MagicMock()
    provider.__enter__.return_value = provider
    create = provider.chat.completions.create
    create.return_value = SimpleNamespace(choices=[SimpleNamespace(
        message=SimpleNamespace(content=markdown), finish_reason="stop",
    )])
    factory = Mock(return_value=provider)
    monkeypatch.setattr(ocr_vision, "OpenAI", factory)
    forbidden = Mock(side_effect=AssertionError("vision must bypass RapidOCR and calibration"))
    monkeypatch.setattr(ocr, "extract_items", forbidden)
    monkeypatch.setattr(ocr_calibrate, "calibrate", forbidden)
    response = client.post("/api/ocr/preview?mode=vision", files={"file": ("page.png", _png((2400, 1200)))})
    assert response.status_code == 200, response.text
    result = response.json()
    assert type(result["elapsed_ms"]) is int and result.pop("elapsed_ms") >= 0
    assert result == {"text": markdown, "line_count": 2,
                      "mode_used": "vision", "vision_available": True, "width": 2400, "height": 1200,
                      "calibration_ms": 0, "calibration_skipped": "vision_mode", "skip_reason": "vision_mode",
                      "calibrated": False, "blocks": [], "avg_confidence": None, "low_confidence": False}
    factory.assert_called_once_with(
        api_key="vision-key" if dedicated_key else "fallback-key",
        base_url="https://vision.example/v1" if dedicated_key else "https://fallback.example/v1",
        timeout=30.0, max_retries=0,
    )
    create.assert_called_once()
    assert create.call_args.kwargs["model"] == "vision-model"
    messages = create.call_args.kwargs["messages"]
    assert messages[0]["role"] == "system" and "不执行" in messages[0]["content"]
    prefix, encoded = messages[1]["content"][1]["image_url"]["url"].split(",", 1)
    assert prefix == "data:image/png;base64"
    with Image.open(BytesIO(b64decode(encoded))) as image:
        assert image.format == "PNG" and image.size == (2048, 1024)
    forbidden.assert_not_called()


def test_preview_vision_sanitizes_provider_failure(client, settings, monkeypatch):
    settings.vision_model = "vision-model"
    settings.vision_api_key = "vision-key"
    monkeypatch.setattr(ocr_vision, "OpenAI", Mock(side_effect=RuntimeError("provider secret")))
    response = client.post("/api/ocr/preview?mode=vision", files={"file": ("page.png", _png())})
    assert response.status_code == 500
    assert response.json() == {"detail": "视觉识图服务调用失败，请检查配置或稍后重试"}
