"""Expose the MindNook developer API as MCP tools over JSON-RPC stdio."""
from __future__ import annotations

import json
import sys

if __package__:
    from .mindnook_cli import ClientError, call_tool, chat, connect, list_tools
else:
    from mindnook_cli import ClientError, call_tool, chat, connect, list_tools


PROTOCOL_VERSION = "2025-06-18"
SUPPORTED_VERSIONS = ("2024-11-05", "2025-03-26", PROTOCOL_VERSION)
TOOLS = [
    {
        "name": "mindnook_chat", "description": "Send a chat message to MindNook.",
        "inputSchema": {
            "type": "object", "required": ["message"], "additionalProperties": False,
            "properties": {"message": {"type": "string"}, "session_id": {"type": "string"}},
        },
    },
    {
        "name": "mindnook_call_tool", "description": "Call a MindNook developer tool.",
        "inputSchema": {
            "type": "object", "required": ["name"], "additionalProperties": False,
            "properties": {"name": {"type": "string"}, "arguments": {"type": "object"}},
        },
    },
    {
        "name": "mindnook_list_tools", "description": "List MindNook developer tools and their input schemas.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
]
HANDLERS = {"mindnook_chat": chat, "mindnook_call_tool": call_tool, "mindnook_list_tools": list_tools}
ARGUMENT_TYPES = {"string": str, "object": dict}


def _error(request_id, code, message):
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _text_result(text, *, is_error=False):
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def handle_request(request):
    if not isinstance(request, dict):
        return _error(None, -32600, "Invalid Request")
    request_id = request.get("id")
    method = request.get("method")
    if request.get("jsonrpc") != "2.0" or not isinstance(method, str):
        return _error(request_id, -32600, "Invalid Request")
    if "id" not in request:
        return None

    params = request.get("params", {})
    if not isinstance(params, dict):
        return _error(request_id, -32602, "Invalid params")
    if method == "initialize":
        requested = params.get("protocolVersion")
        version = requested if requested in SUPPORTED_VERSIONS else PROTOCOL_VERSION
        result = {
            "protocolVersion": version,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "mindnook", "version": "1.0.0"},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        name = params.get("name")
        tool = next((item for item in TOOLS if item["name"] == name), None)
        if tool is None:
            return _error(request_id, -32602, "Unknown tool")
        schema = tool["inputSchema"]
        arguments = params.get("arguments", {})
        properties = schema["properties"]
        if (not isinstance(arguments, dict) or not set(schema.get("required", ())) <= arguments.keys()
                or any(key not in properties or not isinstance(value, ARGUMENT_TYPES[properties[key]["type"]])
                       for key, value in arguments.items())):
            return _error(request_id, -32602, "Invalid tool arguments")
        try:
            with connect() as client:
                output = HANDLERS[name](client, **arguments)
            failed = name == "mindnook_call_tool" and output.get("status") not in {"ok", "empty"}
            result = _text_result(json.dumps(output, ensure_ascii=False), is_error=failed)
        except (ClientError, KeyError, ValueError, ImportError) as exc:
            result = _text_result(str(exc), is_error=True)
    else:
        return _error(request_id, -32601, "Method not found")
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def main():
    for line in sys.stdin.buffer:
        try:
            request = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            response = _error(None, -32700, "Parse error")
        else:
            response = handle_request(request)
        if response is not None:
            sys.stdout.buffer.write((json.dumps(response, ensure_ascii=False) + "\n").encode("utf-8"))
            sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
