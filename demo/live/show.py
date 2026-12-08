"""Print a headless Claude Code session (stream-json on stdin) the way the terminal UI shows it:
tool calls, what the plugin said back, and Claude's reply. Used by demo/live-demo.sh."""
import json
import sys
import textwrap

DIM, BOLD, RED, GREEN, CYAN, END = "\033[2m", "\033[1m", "\033[31m", "\033[32m", "\033[36m", "\033[0m"


def short(s, n=220):
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[: n - 1] + "…"


def tool_line(name, inp):
    if name == "Bash":
        return "%s(%s)" % (name, short(inp.get("command", ""), 160))
    if name in ("Edit", "Write", "Read", "MultiEdit"):
        return "%s(%s)" % (name, inp.get("file_path", "").split("/shop-live/")[-1])
    return name


for raw in sys.stdin:
    try:
        ev = json.loads(raw)
    except ValueError:
        continue
    t = ev.get("type")
    if t == "assistant":
        for c in ev.get("message", {}).get("content", []):
            if c.get("type") == "tool_use":
                print("%s●%s %s" % (GREEN, END, tool_line(c["name"], c.get("input", {}))), flush=True)
            elif c.get("type") == "text" and c.get("text", "").strip():
                print()
                for para in c["text"].strip().splitlines():
                    print(textwrap.fill(para, 100) if para.strip() else "")
                print(flush=True)
    elif t == "user":
        for c in ev.get("message", {}).get("content", []) if isinstance(ev.get("message", {}).get("content"), list) else []:
            if c.get("type") == "tool_result":
                body = c.get("content")
                if isinstance(body, list):
                    body = " ".join(x.get("text", "") for x in body if isinstance(x, dict))
                body = str(body or "")
                colour = RED if (c.get("is_error") or "Blocked" in body) else DIM
                print("  %s⎿ %s%s" % (colour, short(body), END), flush=True)
    elif t == "system" and ev.get("subtype") == "hook_response" and "never-say-it-twice" in str(ev.get("output", "")):
        print("  %s[plugin] %s%s" % (CYAN, short(ev.get("output", ""), 160), END), flush=True)
