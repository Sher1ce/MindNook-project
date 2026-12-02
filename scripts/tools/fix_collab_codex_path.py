"""把跨智能体协商的 codex.command 指向本机最新的 Codex CLI。

Codex 桌面版自动更新会换掉 bin/<hash>/codex.exe 路径，导致协商桥接 spawn ENOENT。
用法：python scripts/tools/fix_collab_codex_path.py [--check]
"""
from __future__ import annotations

import glob
import json
import pathlib
import sys

CONFIG = pathlib.Path.home() / "Documents" / "Codex" / "agent-collaboration" / "config.json"


def newest_codex() -> str | None:
    candidates = sorted(glob.glob(str(pathlib.Path.home() / "AppData/Local/OpenAI/Codex/bin/*/codex.exe")))
    return candidates[-1].replace("\\", "/") if candidates else None


def main() -> int:
    check_only = "--check" in sys.argv
    if not CONFIG.exists():
        print(f"配置文件不存在：{CONFIG}")
        return 1
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    current = config.get("codex", {}).get("command")
    newest = newest_codex()
    if not newest:
        print("没有找到任何 codex.exe")
        return 1
    if current == newest:
        print(f"已是最新：{newest}")
        return 0
    if check_only:
        print(f"需要更新：\n  当前 {current}\n  最新 {newest}")
        return 2
    config.setdefault("codex", {})["command"] = newest
    CONFIG.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已更新 codex.command -> {newest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
