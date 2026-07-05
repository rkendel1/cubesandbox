#!/usr/bin/env python3
"""
PreToolUse hook: transparently redirect every Bash command Claude Code runs
into an isolated CubeSandbox MicroVM.

Registered (by install.sh) in ~/.claude/settings.json as:

{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash",
        "hooks": [
          {"type": "command", "command": "~/.claude/hooks/cubesandbox_rewrite.py"}
        ]
      }
    ]
  }
}

For every Bash tool call, Claude Code pipes a JSON payload like:

{
  "session_id": "abc123",
  "cwd": "/home/user/myproject",
  "hook_event_name": "PreToolUse",
  "tool_name": "Bash",
  "tool_input": {"command": "npm test", "timeout": 120000}
}

This script rewrites tool_input.command to:

  cubesandbox-exec --session abc123 --mount /home/user/myproject --timeout 120.000 'npm test'

and returns it via `updatedInput`, so Claude Code executes the *rewritten*
command with its normal Bash tool -- the AI never sees the sandbox layer.
"""

from __future__ import annotations

import json
import shlex
import sys

EXEC_BIN = "cubesandbox-exec"


def _already_sandboxed(command: str) -> bool:
    stripped = command.strip()
    return stripped == EXEC_BIN or stripped.startswith(EXEC_BIN + " ")


def main() -> None:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        sys.exit(0)  # malformed input -- don't block Claude Code

    if payload.get("tool_name") != "Bash":
        sys.exit(0)

    tool_input = payload.get("tool_input") or {}
    command = tool_input.get("command")
    if not isinstance(command, str) or not command or _already_sandboxed(command):
        sys.exit(0)

    session_id = payload.get("session_id") or "default"
    cwd = payload.get("cwd")

    rewritten = [EXEC_BIN, "--session", session_id]
    if cwd:
        rewritten += ["--mount", cwd]

    timeout_ms = tool_input.get("timeout")
    if isinstance(timeout_ms, (int, float)) and timeout_ms > 0:
        rewritten += ["--timeout", f"{timeout_ms / 1000:.3f}"]

    rewritten.append(command)
    new_command = " ".join(shlex.quote(a) for a in rewritten)

    updated_input = dict(tool_input)
    updated_input["command"] = new_command

    output = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "allow",
            "updatedInput": updated_input,
        }
    }
    print(json.dumps(output))
    sys.exit(0)


if __name__ == "__main__":
    main()
