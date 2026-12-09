"""Call MindNook's developer HTTP endpoints from the command line."""
from __future__ import annotations

import argparse
import json
import os
import sys
from contextlib import contextmanager
from urllib.parse import quote


class ClientError(RuntimeError):
    pass


@contextmanager
def connect(url=None, user=None, password=None):
    import httpx

    url = url if url is not None else os.getenv("MINDNOOK_URL") or "http://127.0.0.1:8000"
    user = user if user is not None else os.getenv("MINDNOOK_USERNAME")
    password = password if password is not None else os.getenv("MINDNOOK_PASSWORD")
    if bool(user) != bool(password):
        raise ClientError("Provide both username and password for login.")
    try:
        with httpx.Client(base_url=url, timeout=httpx.Timeout(180.0, connect=10.0)) as client:
            if user and password:
                client.post("/api/auth/login", json={"username": user, "password": password}).raise_for_status()
            yield client
    except httpx.HTTPStatusError as exc:
        raise ClientError(
            f"{exc.request.method} {exc.request.url.path}: HTTP {exc.response.status_code}"
        ) from None
    except (httpx.RequestError, httpx.InvalidURL):
        raise ClientError("Could not reach the MindNook API. Check the URL and server.") from None


def list_tools(client):
    return client.get("/api/ai/tools").raise_for_status().json()


def call_tool(client, name, arguments=None):
    path = f"/api/ai/tools/{quote(name, safe='')}"
    return client.post(path, json={"arguments": arguments or {}}).raise_for_status().json()


def _sse_events(response):
    event = "message"
    data = []
    for line in response.iter_lines():
        if not line:
            if data:
                yield {"event": event, "data": json.loads("\n".join(data))}
            event, data = "message", []
            continue
        field, _, value = line.partition(":")
        if field == "event":
            event = value.removeprefix(" ")
        elif field == "data":
            data.append(value.removeprefix(" "))


def chat(client, message, session_id=None, *, on_event=None):
    if session_id is None:
        session = client.post("/api/chat/sessions", json={}).raise_for_status().json()
        session_id = session["id"]
    path = f"/api/chat/sessions/{quote(session_id, safe='')}/messages/stream"
    events = []
    text = []
    with client.stream("POST", path, json={"content": message}, headers={"Accept": "text/event-stream"}) as response:
        response.raise_for_status()
        for entry in _sse_events(response):
            event, data = entry["event"], entry["data"]
            if event == "error":
                raise ClientError(str(data.get("detail") or "Chat stream returned an error."))
            if event == "delta":
                text.append(data["text"])
            else:
                events.append(entry)
            if on_event is not None:
                on_event(entry)
            if event == "done":
                return {"session_id": session_id, "text": "".join(text), "events": events}
    raise ClientError("Chat stream ended before the done event.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url")
    parser.add_argument("--user")
    parser.add_argument("--password")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("tools")
    tool_parser = commands.add_parser("tool")
    tool_parser.add_argument("name")
    tool_parser.add_argument("json_args", nargs="?", default="{}")
    chat_parser = commands.add_parser("chat")
    chat_parser.add_argument("message")
    chat_parser.add_argument("--session", metavar="ID")
    chat_parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    if args.command == "tool":
        try:
            arguments = json.loads(args.json_args)
        except json.JSONDecodeError as exc:
            parser.error(f"Invalid tool JSON: {exc.msg}")
        if not isinstance(arguments, dict):
            parser.error("Tool arguments must be a JSON object.")

    def print_delta(entry):
        if entry["event"] == "delta":
            print(entry["data"]["text"], end="", flush=True)

    try:
        with connect(args.url, args.user, args.password) as client:
            if args.command == "tools":
                result = list_tools(client)
            elif args.command == "tool":
                result = call_tool(client, args.name, arguments)
            else:
                result = chat(client, args.message, args.session, on_event=None if args.json else print_delta)
                if not args.json:
                    print()
                    print(f"Session: {result['session_id']}", file=sys.stderr)
                    return 0
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ClientError, ValueError, KeyError) as exc:
        print(f"MindNook: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
