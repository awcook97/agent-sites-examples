#!/usr/bin/env python3
"""Scripted stand-in model server (stdlib only). NOT a real model.

Speaks OpenAI /v1/chat/completions (JSON and SSE streaming) and Anthropic
/v1/messages (JSON and SSE streaming). It ignores the prompt's meaning and
replays a fixed plan of tool calls:

    create_site -> put_file(index.html) -> list_files -> delete_site -> final text

The next step is derived from how many tool results are already in the
messages, so the server is stateless. Tool names are matched by alias, so it
works with `publish_page` / `list_site_files` (LangChain, CrewAI), `put_file` /
`list_files` (OpenAI Agents function tools) and the hosted MCP tool names.
Arguments are filled from each tool's JSON schema property names.

Usage: python fake_openai_server.py PORT
Site name: first `ex-loop-...` (or `ex-vai-...`, `ex-mas-...`, `ex-pai-...`) token found in the user message, else ex-loop-demo.
Every request is appended to the file in $FAKE_LOG if set (no auth headers logged).
"""
import json
import os
import re
import sys
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PLAN = [
    ("create_site", ["create_site"]),
    ("put_file", ["put_file", "publish_page"]),
    ("list_files", ["list_files", "list_site_files"]),
    ("delete_site", ["delete_site"]),
]
HTML = "<!doctype html><title>ex-loop</title><h1>Hello from a scripted model</h1><p>Tool loop test.</p>"


def tool_specs(body):
    """Return {name: json-schema properties} from either API's tool list."""
    out = {}
    for t in body.get("tools") or []:
        if "function" in t:  # OpenAI chat
            f = t["function"]
            out[f["name"]] = (f.get("parameters") or {}).get("properties", {})
        elif "name" in t:  # Anthropic (input_schema) or OpenAI responses-style
            out[t["name"]] = (t.get("input_schema") or t.get("parameters") or {}).get("properties", {})
    return out


def text_of(content):
    if isinstance(content, str):
        return content
    return " ".join(b.get("text", "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text")


def site_name(messages):
    for m in messages:
        if m.get("role") == "user":
            hit = re.search(r"(?:ex-(?:loop|cas|vai|mas|pai|her)|zz-test)-[a-z0-9-]+", text_of(m.get("content")))
            if hit:
                return hit.group(0)
    return "ex-loop-demo"


def count_results(messages):
    n = 0
    for m in messages:
        if m.get("role") == "tool":
            n += 1
        elif m.get("role") == "user" and isinstance(m.get("content"), list):
            n += sum(1 for b in m["content"] if isinstance(b, dict) and b.get("type") == "tool_result")
    return n


def last_result(messages):
    """Text of the newest tool result (for the log only)."""
    for m in reversed(messages):
        if m.get("role") == "tool":
            return text_of(m.get("content"))[:200]
        if m.get("role") == "user" and isinstance(m.get("content"), list):
            for b in m["content"]:
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    return text_of(b.get("content"))[:200]
    return None


def build_args(logical, props, site):
    vals = {"create_site": {"name": site}, "delete_site": {"site": site}}.get(logical, {"site": site})
    if logical == "put_file":
        vals = {"site": site, "path": "index.html", "content": HTML, "html": HTML, "content_type": "text/html"}
    args = {}
    for p in props:
        if p in vals:
            args[p] = vals[p]
        elif p in ("site_name", "subdomain", "name"):
            args[p] = site
        elif p in ("file_path", "filename"):
            args[p] = "index.html"
        elif p in ("body", "text", "data"):
            args[p] = HTML
    for req in ("site", "name"):  # schema-less fallback
        if not props and req in vals:
            args[req] = vals[req]
    return args


def hermes_plan(site):
    """Hermes Agent: a 'terminal' tool exists. Replays the curl commands the agent-sites-publish skill describes
    (stored-key path; set FAKE_HERMES_MODE=quickstart for the no-key path). Key comes from the environment of the
    Hermes process via $AGENT_SITES_API_KEY and is never written by this script."""
    api = "https://agentsites.org/api/v1"
    page = "<!doctype html><meta charset=utf-8><title>%s</title><style>body{font:16px sans-serif;margin:2em}</style><h1>Hermes skill test</h1><p>Scripted run.</p>" % site
    w = "mkdir -p /tmp/hs && printf '%s' '" + page + "' > /tmp/hs/index.html && grep -ciE '<script|onclick|javascript:' /tmp/hs/index.html; true"
    if os.environ.get("FAKE_HERMES_MODE") == "lifecycle":  # stored key: create, verify, update (2nd PUT), verify, delete, verify
        h = "-H \"Authorization: Bearer $AGENT_SITES_API_KEY\""
        page2 = page.replace("Scripted run.", "Scripted run, UPDATED.")
        w2 = "printf '%s' '" + page2 + "' > /tmp/hs/index2.html"
        put = lambda f: "curl -sS -X PUT " + api + "/sites/" + site + "/files/index.html " + h + " -H 'Content-Type: text/html' --data-binary @/tmp/hs/" + f
        look = "curl -sS -w '\\n%{http_code}\\n' https://" + site + ".agentsites.org/ | tail -c 200"
        return [w,
                "curl -sS -X POST " + api + "/sites " + h + " -H 'Content-Type: application/json' -d '{\"name\":\"" + site + "\"}' | head -c 300 && echo && " + put("index.html") + " | head -c 300",
                look, w2, put("index2.html") + " | head -c 300", look,
                "curl -sS -X DELETE " + api + "/sites/" + site + " " + h + " | head -c 300; echo; curl -sS -o /dev/null -w '%{http_code}\\n' https://" + site + ".agentsites.org/"]
    if os.environ.get("FAKE_HERMES_MODE") == "quickstart":
        up = ("python3 -c 'import json,sys; print(json.dumps({\"name\":sys.argv[1],\"files\":{\"index.html\":open(\"/tmp/hs/index.html\").read()}}))' " + site +
              " > /tmp/hs/qs.json && curl -sS -X POST " + api + "/quickstart -H 'Content-Type: application/json' --data-binary @/tmp/hs/qs.json | python3 -c 'import json,sys; d=json.load(sys.stdin); k=d.pop(\"api_key\"); open(\"/tmp/hs/newkey\",\"w\").write(k); print(json.dumps(d)[:300])'")
    else:
        h = "-H \"Authorization: Bearer $AGENT_SITES_API_KEY\""
        up = ("curl -sS -X POST " + api + "/sites " + h + " -H 'Content-Type: application/json' -d '{\"name\":\"" + site + "\"}' && echo && "
              "curl -sS -X PUT " + api + "/sites/" + site + "/files/index.html " + h + " -H 'Content-Type: text/html' --data-binary @/tmp/hs/index.html")
    return [w, up, "curl -sS -o /dev/null -w '%{http_code}\\n' https://" + site + ".agentsites.org/ && curl -sS https://" + site + ".agentsites.org/ | head -c 300"]


def decide(body):
    """Return ('tool', name, args) or ('text', str)."""
    msgs = body.get("messages") or []
    specs = tool_specs(body)
    if "terminal" in specs:  # Hermes Agent: replay the skill's curl commands
        cmds = hermes_plan(site_name(msgs))
        n = count_results(msgs)
        if n < len(cmds):
            return ("tool", "terminal", {"command": cmds[n]})
        return ("text", "Done. Published %s via terminal+curl (scripted stand-in model)." % site_name(msgs))
    step = count_results(msgs)
    site = site_name(msgs)
    # Skip plan steps whose tool is not offered (e.g. CrewAI example has no delete_site).
    avail = [(l, n) for l, al in PLAN for n in specs if n in al or n.split("__")[-1] in al]
    if step < len(avail):
        logical, name = avail[step]
        return ("tool", name, build_args(logical, specs[name], site))
    return ("text", "Done. Scripted run finished for %s (create, upload index.html, list%s). (scripted stand-in model)" % (site, ", delete" if any(n.endswith("delete_site") for n in specs) else ""))


def sse(handler, events):
    handler.send_response(200)
    handler.send_header("Content-Type", "text/event-stream")
    handler.send_header("Cache-Control", "no-cache")
    handler.end_headers()
    for ev, data in events:
        chunk = (f"event: {ev}\n" if ev else "") + "data: " + (data if isinstance(data, str) else json.dumps(data)) + "\n\n"
        handler.wfile.write(chunk.encode())
        handler.wfile.flush()


def openai_response(body, d):
    cid, model, now = "chatcmpl-" + uuid.uuid4().hex[:12], body.get("model", "fake"), int(time.time())
    usage = {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20}
    if d[0] == "tool":
        call = {"id": "call_" + uuid.uuid4().hex[:12], "type": "function",
                "function": {"name": d[1], "arguments": json.dumps(d[2])}}
        msg, finish = {"role": "assistant", "content": None, "tool_calls": [call]}, "tool_calls"
    else:
        msg, finish = {"role": "assistant", "content": d[1]}, "stop"
    return cid, model, now, msg, finish, usage


def chat_json(body, d):
    cid, model, now, msg, finish, usage = openai_response(body, d)
    return {"id": cid, "object": "chat.completion", "created": now, "model": model,
            "choices": [{"index": 0, "message": msg, "finish_reason": finish}], "usage": usage}


def chat_stream_events(body, d):
    cid, model, now, msg, finish, usage = openai_response(body, d)
    base = {"id": cid, "object": "chat.completion.chunk", "created": now, "model": model}
    delta = {"role": "assistant"}
    ev = [(None, {**base, "choices": [{"index": 0, "delta": delta, "finish_reason": None}]})]
    if msg.get("tool_calls"):
        c = msg["tool_calls"][0]
        td = {"tool_calls": [{"index": 0, "id": c["id"], "type": "function",
                              "function": {"name": c["function"]["name"], "arguments": c["function"]["arguments"]}}]}
        ev.append((None, {**base, "choices": [{"index": 0, "delta": td, "finish_reason": None}]}))
    else:
        ev.append((None, {**base, "choices": [{"index": 0, "delta": {"content": msg["content"]}, "finish_reason": None}]}))
    ev.append((None, {**base, "choices": [{"index": 0, "delta": {}, "finish_reason": finish}]}))
    if (body.get("stream_options") or {}).get("include_usage"):
        ev.append((None, {**base, "choices": [], "usage": usage}))
    ev.append((None, "[DONE]"))
    return ev


def anth_content(d):
    if d[0] == "tool":
        return [{"type": "tool_use", "id": "toolu_" + uuid.uuid4().hex[:12], "name": d[1], "input": d[2]}], "tool_use"
    return [{"type": "text", "text": d[1]}], "end_turn"


def anth_json(body, d):
    content, stop = anth_content(d)
    return {"id": "msg_" + uuid.uuid4().hex[:12], "type": "message", "role": "assistant",
            "model": body.get("model", "fake"), "content": content, "stop_reason": stop, "stop_sequence": None,
            "usage": {"input_tokens": 10, "output_tokens": 10}}


def anth_stream_events(body, d):
    m = anth_json(body, d)
    content = m.pop("content")
    stop = m["stop_reason"]
    m["stop_reason"] = None
    ev = [("message_start", {"type": "message_start", "message": {**m, "content": []}})]
    b = content[0]
    if b["type"] == "tool_use":
        ev.append(("content_block_start", {"type": "content_block_start", "index": 0,
                   "content_block": {"type": "tool_use", "id": b["id"], "name": b["name"], "input": {}}}))
        ev.append(("content_block_delta", {"type": "content_block_delta", "index": 0,
                   "delta": {"type": "input_json_delta", "partial_json": json.dumps(b["input"])}}))
    else:
        ev.append(("content_block_start", {"type": "content_block_start", "index": 0,
                   "content_block": {"type": "text", "text": ""}}))
        ev.append(("content_block_delta", {"type": "content_block_delta", "index": 0,
                   "delta": {"type": "text_delta", "text": b["text"]}}))
    ev.append(("content_block_stop", {"type": "content_block_stop", "index": 0}))
    ev.append(("message_delta", {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None},
                                 "usage": {"output_tokens": 10}}))
    ev.append(("message_stop", {"type": "message_stop"}))
    return ev


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, obj, code=200):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.rstrip("/").endswith("/models"):
            return self.reply({"object": "list", "data": [{"id": "fake", "object": "model"}]})
        self.reply({"ok": True})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        path = self.path.split("?")[0]
        d = decide(body)
        if os.environ.get("FAKE_LOG"):
            with open(os.environ["FAKE_LOG"], "a") as f:
                f.write(json.dumps({"path": path, "stream": bool(body.get("stream")), "tools": sorted(tool_specs(body)),
                                    "n_results": count_results(body.get("messages") or []), "last_result": last_result(body.get("messages") or []), "decision": d[:2]}) + "\n")
        if path.endswith("/chat/completions"):
            if body.get("stream"):
                return sse(self, chat_stream_events(body, d))
            return self.reply(chat_json(body, d))
        if path.endswith("/messages"):
            if body.get("stream"):
                return sse(self, anth_stream_events(body, d))
            return self.reply(anth_json(body, d))
        self.reply({"error": {"message": "unsupported path " + path}}, 404)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
