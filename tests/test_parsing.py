from app.services.materials.parsing import clean_text, decode_symbol_pua


def test_symbol_pua_restored_to_math():
    # 典型 MathType/Word 公式 PDF：Symbol 字体私有区码位
    raw = "设A\uf03d(\uf02d\uf0a5,\uf02d6)\uf0c8(4,\uf02b\uf0a5)"
    assert decode_symbol_pua(raw) == "设A=(−∞,−6)∪(4,+∞)"


def test_symbol_pua_unknown_is_visible():
    assert decode_symbol_pua("a\uf0f6b") == "a⟦PUA:F0F6⟧b"


def test_clean_text_applies_symbol_decode():
    assert clean_text("x\uf0b3 1 ，\uf0ce U") == "x≥ 1 ，∈ U"
