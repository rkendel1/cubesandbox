"""Shared helpers for Claude Code + CubeSandbox integration scripts."""

import shlex
from e2b.sandbox.commands.command_handle import CommandExitException

CC_USER = "dev"


def run_command(sandbox, cmd, user="root", timeout=300):
    """Execute a shell command in the sandbox and return the result.

    Non-zero exit codes are captured rather than raised, so callers
    must check result.exit_code.
    """
    try:
        return sandbox.commands.run(cmd, user=user, timeout=timeout)
    except CommandExitException as e:
        return e


def ensure_claude(sandbox):
    """Install Node.js and Claude Code if not already present in the sandbox."""
    result = run_command(sandbox, "which claude", timeout=10)
    if result.exit_code != 0:
        print("  正在安装 Node.js ...")
        result = run_command(
            sandbox,
            "curl -fsSL https://deb.nodesource.com/setup_22.x | bash - "
            "&& apt-get install -y nodejs",
            timeout=180,
        )
        if result.exit_code != 0:
            raise RuntimeError(f"Node.js 安装失败: {result.stderr}")
        print("  正在安装 Claude Code CLI ...")
        result = run_command(
            sandbox,
            "npm install -g @anthropic-ai/claude-code",
            timeout=300,
        )
        if result.exit_code != 0:
            raise RuntimeError(f"Claude Code 安装失败: {result.stderr}")
    ver = run_command(sandbox, "node --version", timeout=10)
    print(f"  Node: {ver.stdout.strip()}")
    ver = run_command(sandbox, "claude --version", timeout=10)
    print(f"  Claude Code: {ver.stdout.strip()}")


def setup_sandbox(sandbox, claude_env, workdir):
    """Initialize a fresh sandbox: create non-root user, install Claude Code,
    inject environment variables."""
    run_command(sandbox, f"id -u {CC_USER} || useradd -m -s /bin/bash {CC_USER}")
    run_command(sandbox, f"mkdir -p {workdir}")
    run_command(sandbox, f"chown -R {CC_USER}:{CC_USER} /home/{CC_USER}")

    print("正在检查 Claude Code ...")
    ensure_claude(sandbox)

    print("正在配置 Claude Code 环境 ...")
    env_exports = "\n".join(
        f"export {k}={shlex.quote(str(v))}"
        for k, v in claude_env.items()
        if v
    )
    run_command(sandbox, env_exports)
    run_command(
        sandbox,
        f"echo {shlex.quote(env_exports)} >> /home/{CC_USER}/.bashrc",
    )
