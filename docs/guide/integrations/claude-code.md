---
title: Claude Code Integration Guide
author: shsaihdsaiudh
date: 2026-07-06
tags:
  - integration
  - claude-code
  - coding-agent
  - agent
lang: en-US
---

# Claude Code Integration Guide

[中文文档](../../zh/guide/integrations/claude-code.md)

Run [Claude Code](https://docs.anthropic.com/en/docs/claude-code) — Anthropic's
terminal-based AI coding agent — with CubeSandbox as the execution backend.
This guide covers two complementary integration patterns, each with its own
runnable example project.

## Two Integration Patterns

| Pattern | Description | Example directory |
|---|---|---|
| **A. Sandboxed Claude** | Run Claude Code *itself* inside a MicroVM | [`examples/sandboxed-claude`](https://github.com/TencentCloud/CubeSandbox/tree/master/examples/sandboxed-claude) |
| **B. Sandbox backend** | Run Claude Code on the host; transparently redirect every Bash command into a MicroVM via a PreToolUse hook | [`examples/sandbox-backend`](https://github.com/TencentCloud/CubeSandbox/tree/master/examples/sandbox-backend) |

Both patterns share the same CubeSandbox deployment, template, and LLM
provider configuration; they differ in *where* the Claude Code process lives
and *how* commands reach the sandbox.

## Integration Target and Version

| Component | Version |
|---|---|
| Claude Code CLI | `@anthropic-ai/claude-code` (latest) |
| Node.js | 20+ (installed via NodeSource in the Dockerfile) |
| CubeSandbox base image | `cube-sandbox-cn.tencentcloudcr.com/cube-sandbox/sandbox-code:latest` |
| E2B SDK (pattern A) | `e2b-code-interpreter >= 2.8.0` |
| CubeSandbox native SDK (pattern B) | `cubesandbox` (latest) |
| CubeSandbox platform | `>= 0.3.0` (pause/resume) / `>= 0.4.0` (CubeEgress credential vault) |

## Prerequisites

- A running [CubeSandbox deployment](/guide/quickstart); CubeAPI reachable at `http://<node>:3000`.
- Python 3.8+.
- `cubemastercli` on `$PATH`, connected to the cluster.
- An LLM provider API key (DeepSeek, Anthropic, or OpenAI-compatible).

## Template Creation

### Option 1: Build a custom image (recommended)

```dockerfile
# examples/sandboxed-claude/Dockerfile (excerpt)
FROM cube-sandbox-cn.tencentcloudcr.com/cube-sandbox/sandbox-code:latest

RUN curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y nodejs \
    && npm install -g @anthropic-ai/claude-code
```

```bash
docker build -t claude-code-sandbox:v1 .
docker push <your-registry>/claude-code-sandbox:v1

cubemastercli tpl create-from-image \
  --image <your-registry>/claude-code-sandbox:v1 \
  --writable-layer-size 2G \
  --expose-port 49999 \
  --probe 49999
```

### Option 2: Use sandbox-code with runtime install

:::: warning Startup overhead
Installing Node.js + Claude Code at sandbox creation adds ~30-60 seconds to cold start. Prefer Option 1 for production.
::::

```bash
cubemastercli tpl create-from-image \
  --image cube-sandbox-cn.tencentcloudcr.com/cube-sandbox/sandbox-code:latest \
  --writable-layer-size 2G \
  --expose-port 49999 \
  --probe 49999
```

The scripts in `examples/sandboxed-claude/` detect a missing `claude` binary and install it automatically.

## Environment Configuration

Claude Code requires these environment variables inside the sandbox:

| Variable | Description | Example |
|----------|-------------|---------|
| `ANTHROPIC_AUTH_TOKEN` | API key for the LLM provider | `sk-a1b2c3d4...` (DeepSeek) or `sk-ant-...` (Anthropic) |
| `ANTHROPIC_BASE_URL` | Base URL of the API endpoint | `https://api.deepseek.com/anthropic` |
| `ANTHROPIC_MODEL` | Model name | `deepseek-v4-pro` |

:::: tip Using DeepSeek?
Set `ANTHROPIC_BASE_URL=https://api.deepseek.com/anthropic` and use DeepSeek model names like `deepseek-v4-pro`.
::::

## Pattern A: Sandboxed Claude

In this pattern, the Claude Code process runs **inside** the MicroVM. A host-side
Python script creates the sandbox, injects credentials, runs `claude --print`,
and collects the output.

### 1. One-shot Execution

```bash
cd examples/sandboxed-claude
python run_claude_code.py "Write a Python function to sort a list of integers"
```

**How it works:**

1. Creates a sandbox from the template
2. Creates a non-root user (`dev`) and configures environment variables
3. Installs Claude Code if not pre-built into the template
4. Runs `claude --print '<prompt>'` headlessly
5. Streams stdout back and destroys the sandbox

### 2. Session Persistence (Pause/Resume)

```bash
# Start a session
python resume_claude_code.py "Set up a FastAPI project skeleton"

# Output: Sandbox paused. Resume with:
#   python resume_claude_code.py --resume-from <sandbox-id>

# Later: resume and continue
python resume_claude_code.py --resume-from <sandbox-id> "Add a /health endpoint"
```

**How it works:**

1. Creates a sandbox, runs Claude Code, then calls `sandbox.pause()`
2. The entire VM state (memory, disk, process tree) is snapshotted
3. Later, `Sandbox.connect(sandbox_id)` restores the VM
4. Claude Code resumes with all conversation context and file changes intact

### 3. Secure Egress with API Key Injection

```bash
python network_policy.py "Analyze this code for security vulnerabilities"
```

**How it works:**

1. Sandbox created with `allow_internet_access=False` (default-deny egress)
2. CubeEgress rules allow only the LLM API host (e.g., `api.deepseek.com`)
3. Placeholder `ANTHROPIC_AUTH_TOKEN=sk-placeholder` is set in the sandbox
4. CubeEgress intercepts TLS traffic and replaces the auth header with the real key
5. The sandbox never sees the real API key — it can't exfiltrate it even if compromised

## Pattern B: Sandbox Backend (Hook)

In this pattern, Claude Code runs on your **host** as usual, but every `Bash`
tool call is transparently redirected into a CubeSandbox MicroVM via a
`PreToolUse` hook. The AI never sees the sandbox layer — it issues `npm test`
and gets back normal output, but the command ran inside an isolated VM.

### Quick Start

```bash
cd examples/sandbox-backend
cp .env.example .env
# edit .env: set CUBE_API_URL and CUBE_TEMPLATE_ID

./install.sh
```

After installation and a Claude Code restart, every Bash command runs inside a
sandbox. The hook rewrites `npm test` into `cubesandbox-exec --session <id>
--mount <cwd> 'npm test'`, and `cubesandbox-exec` manages the sandbox lifecycle
(session-level reuse, cwd/env persistence, optional host-mount for filesystem
consistency).

See [`examples/sandbox-backend/DESIGN.md`](https://github.com/TencentCloud/CubeSandbox/tree/master/examples/sandbox-backend/DESIGN.md)
for the design rationale (inspired by [RTK](https://github.com/rtk-ai/rtk)'s
command-rewrite hook pattern) and a comparison with the MCP approach.

### Key Features

| Feature | Description |
|---|---|
| Transparent | AI sees normal Bash output; sandbox layer is invisible |
| 100% coverage | Every Bash command is sandboxed; cannot be bypassed |
| Session reuse | One sandbox per Claude Code session; no cold start per command |
| Shell state persistence | `cd`/`export` survive across independent `commands.run()` calls |
| Filesystem consistency | Host project dir bind-mounted into sandbox at same path |

## Provider Support

| Provider | `ANTHROPIC_BASE_URL` | Default Model |
|----------|---------------------|---------------|
| DeepSeek | `https://api.deepseek.com/anthropic` | `deepseek-v4-pro` |
| Anthropic | `https://api.anthropic.com` | `claude-sonnet-4-6` |
| OpenAI | *(set `OPENAI_BASE_URL`)* | `gpt-4o` |

## Best Practices

### Isolated Development

```
                   ┌─────────────────────────┐
                   │  CubeSandbox MicroVM     │
                   │                         │
  Host             │  /workspace/            │
  git clone ──────►│  ├── src/               │
                   │  ├── tests/             │
                   │  └── ...                │
                   │                         │
                   │  Claude Code edits here │
                   │  (safe, disposable)     │
                   └─────────────────────────┘
```

### Long-running Tasks with Snapshots

1. Start Claude Code with `resume_claude_code.py`
2. Periodically pause: `sandbox.pause()` creates a point-in-time snapshot
3. If something goes wrong, rollback to the last snapshot
4. Resume from the snapshot to continue

### Code Execution and Result Collection

```
Orchestrator
    │ 1. Create sandbox
    ▼
Sandbox (Claude Code generates code)
    │ 2. Claude Code writes solution.py
    │ 3. Execute: python solution.py
    │ 4. Read output via sandbox.files
    ▼
Host (collect results, destroy sandbox)
```

## Caveats

- **Non-root user required.** Claude Code's `--dangerously-skip-permissions` flag does not work as root. The scripts create a `dev` user and run Claude Code as that user.
- **Env vars not inherited by `su`.** Bash's `su` does not forward the parent shell's environment. The scripts append exports to `.bashrc` and prefix the `claude` command with explicit `export` statements.
- **CubeEgress CA (Node).** For the vault flavor the sandbox must trust the CubeEgress root CA. Node.js ignores the system CA store, so set `NODE_EXTRA_CA_CERTS` if connecting over HTTPS.
- **Hook backend: host-mount prefix.** Pattern B's filesystem consistency relies on `host-mount`, which requires the project dir to be under CubeMaster's `allowed_host_mount_prefixes`.

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `claude: command not found` | Template not rebuilt after CLI change | Rebuild the Dockerfile, or install at runtime (Option 2) |
| `ANTHROPIC_AUTH_TOKEN not set` | Missing `.env` config | Run `cp .env.example .env` and fill in your key |
| SSL certificate error | CubeProxy HTTPS without CA cert | Set `SSL_CERT_FILE` or `NODE_EXTRA_CA_CERTS` in the sandbox |
| Connection timeout to LLM API | Egress policy blocks API host | Verify `resolve_llm_host()` returns the correct hostname; check CubeEgress rules |
| `--dangerously-skip-permissions` fails on root | Claude Code security policy | Create a non-root user (the scripts do this) |
| `Template not found` | Wrong template ID | Run `cubemastercli tpl list` and verify `STATUS: READY` |
| Hook not triggering | settings.json not registered or Claude Code not restarted | Run `./install.sh` again, restart `claude` |
| `hostPath ... is not within an allowed mount prefix` | Project dir not under allowed prefixes | Add it to CubeMaster config, or accept isolated FS (see sandbox-backend README) |

## References

- Sandboxed Claude example: [`examples/sandboxed-claude`](https://github.com/TencentCloud/CubeSandbox/tree/master/examples/sandboxed-claude)
- Sandbox backend example: [`examples/sandbox-backend`](https://github.com/TencentCloud/CubeSandbox/tree/master/examples/sandbox-backend)
- Snapshot / Clone / Rollback: [`docs/guide/snapshot-rollback-clone.md`](../snapshot-rollback-clone.md)
- Credential vault + egress control: [`docs/guide/security-proxy.md`](../security-proxy.md)
- Host mount: [`examples/host-mount`](https://github.com/TencentCloud/CubeSandbox/tree/master/examples/host-mount)
- Claude Code docs: <https://docs.anthropic.com/en/docs/claude-code>
- Claude Code Hooks reference: <https://code.claude.com/docs/en/hooks>
