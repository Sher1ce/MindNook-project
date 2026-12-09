"""Run smoke checks against a running MindNook API."""

import argparse
import sys
from urllib.parse import quote

from mindnook_cli import ClientError, call_tool, chat, connect, list_tools

REQUIRED_TOOLS = {
    "web_search",
    "create_study_course",
    "update_course_outline",
    "upsert_lesson_content",
    "list_knowledge_points",
}


def check_health(client):
    response = client.get("/api/health").raise_for_status()
    if response.status_code != 200 or response.json().get("db") != "ok":
        raise ClientError("Health check expected HTTP 200 and db=ok.")


def check_tool_list(client):
    names = {tool["name"] for tool in list_tools(client)["tools"]}
    missing = REQUIRED_TOOLS - names
    if missing:
        raise ClientError(f"Missing tools: {', '.join(sorted(missing))}")


def check_web_search(client):
    result = call_tool(client, "web_search", {"query": "Ubuntu 24.04 apt", "max_results": 2})
    if result.get("status") != "ok" or "elapsed_ms" not in result:
        raise ClientError("web_search expected status=ok and elapsed_ms.")


def check_chat(client):
    session = client.post("/api/chat/sessions", json={"title": "Live smoke test"}).raise_for_status().json()
    session_id = session["id"]
    try:
        # The CLI helper raises if the stream ends before the done event.
        chat(client, "Reply with OK.", session_id=session_id)
    finally:
        client.delete(f"/api/chat/sessions/{quote(session_id, safe='')}").raise_for_status()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url")
    parser.add_argument("--user")
    parser.add_argument("--password")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--skip-chat", action="store_true")
    args = parser.parse_args(argv)
    checks = [
        ("GET /api/health (HTTP 200, db=ok)", check_health),
        ("GET /api/ai/tools (required tool names)", check_tool_list),
        ("POST /api/ai/tools/web_search (status=ok, elapsed_ms)", check_web_search),
    ]
    if not args.skip_chat:
        checks.append(("Chat SSE done event and temporary session cleanup", check_chat))
    if args.dry_run:
        print("Live smoke test checklist:")
        for label, _ in checks:
            print(f"- {label}")
        return 0

    try:
        with connect(args.url, args.user, args.password) as client:
            for label, check in checks:
                check(client)
                print(f"PASS {label}", flush=True)
    except (ClientError, ValueError, KeyError) as exc:
        print(f"FAIL {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
