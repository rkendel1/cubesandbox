"""
使用 CubeSandbox 快照暂停/恢复 Claude Code 会话。

演示有状态复用：启动 Claude Code 会话 → 暂停沙箱 → 稍后恢复，
对话上下文和文件更改都会被保留。
"""

import argparse
import os
import shlex
import sys

from dotenv import load_dotenv
from e2b_code_interpreter import Sandbox
from e2b.sandbox.commands.command_handle import CommandExitException

from env_utils import build_claude_env, claude_command, env_export_string

load_dotenv()

CC_USER = "dev"


def run_command(sandbox, cmd, user="root", timeout=300):
    """在沙箱中执行一条 shell 命令，返回执行结果"""
    try:
        return sandbox.commands.run(cmd, user=user, timeout=timeout)
    except CommandExitException as e:
        return e


def ensure_claude(sandbox):
    """确保沙箱中已安装 Claude Code。"""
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
    print(f"  Node: {run_command(sandbox, 'node --version', timeout=10).stdout.strip()}")
    print(f"  Claude Code: {run_command(sandbox, 'claude --version', timeout=10).stdout.strip()}")


def setup_sandbox(sandbox, claude_env, workdir):
    """初始化沙箱：创建用户、安装 Claude Code、注入环境变量。"""
    # 创建非 root 用户
    run_command(sandbox, f"id -u {CC_USER} || useradd -m -s /bin/bash {CC_USER}")
    run_command(sandbox, f"mkdir -p {workdir}")
    run_command(sandbox, f"chown -R {CC_USER}:{CC_USER} /home/{CC_USER}")

    # 安装 Claude Code
    print("正在检查 Claude Code ...")
    ensure_claude(sandbox)

    # 设置环境变量
    print("正在配置 Claude Code 环境 ...")
    run_command(sandbox, env_export_string(claude_env))
    run_command(
        sandbox,
        f"echo {shlex.quote(env_export_string(claude_env))} >> /home/{CC_USER}/.bashrc"
    )


def main():
    parser = argparse.ArgumentParser(
        description="在 CubeSandbox 中暂停/恢复 Claude Code"
    )
    parser.add_argument(
        "prompt", nargs="?", default="Create a file hello.txt with 'Hello from Claude Code!' inside.",
        help="交给 Claude Code 执行的任务提示"
    )
    parser.add_argument(
        "--resume-from", default=None,
        help="从已有的沙箱 ID 恢复会话"
    )
    parser.add_argument(
        "--template-id", default=os.getenv("CUBE_TEMPLATE_ID"),
        help="CubeSandbox 模板 ID"
    )
    parser.add_argument(
        "--timeout", type=int, default=600,
        help="沙箱执行超时时间（秒）"
    )
    parser.add_argument(
        "--no-cleanup", action="store_true",
        help="保持沙箱存活而不暂停它"
    )
    args = parser.parse_args()

    template_id = args.template_id or os.getenv("CUBE_TEMPLATE_ID")
    if not template_id:
        print("错误：未设置 CUBE_TEMPLATE_ID。")
        sys.exit(1)

    claude_env = build_claude_env()
    workdir = f"/home/{CC_USER}/workspace"

    # ── 创建新沙箱或恢复已有沙箱 ──────────────────────────────────
    if args.resume_from:
        sandbox_id = args.resume_from
        print(f"正在恢复沙箱: {sandbox_id}")
        sandbox = Sandbox.connect(sandbox_id)
    else:
        print("正在创建新沙箱 ...")
        sandbox = Sandbox.create(template_id, timeout=args.timeout)
        sandbox_id = sandbox.sandbox_id
        print(f"沙箱已创建: {sandbox_id}")

        try:
            setup_sandbox(sandbox, claude_env, workdir)
        except Exception:
            sandbox.kill()
            raise

    try:
        # ── 运行 Claude Code ───────────────────────────────────────
        cmd = claude_command(
            args.prompt, workdir,
            env_vars=claude_env, approve=True, user=CC_USER
        )
        print(f"\n正在运行 Claude Code（以 {CC_USER} 身份）...")
        result = run_command(sandbox, cmd, user=CC_USER, timeout=args.timeout - 60)

        if result.exit_code == 0:
            print("\n" + "=" * 60)
            print(result.stdout)
        else:
            raise RuntimeError(f"Claude Code 退出码 {result.exit_code}: {result.stderr}")

        # ── 暂停沙箱 ──────────────────────────────────────────────
        if not args.no_cleanup:
            print(f"\n正在暂停沙箱 {sandbox_id} ...")
            sandbox.pause()
            print(f"沙箱已暂停。以后可使用以下命令恢复:")
            print(f"  python resume_claude_code.py --resume-from {sandbox_id}")
        else:
            print(f"\n沙箱保持运行: {sandbox_id}")

    except (Exception, KeyboardInterrupt) as e:
        print(f"错误: {e}")
        if not args.no_cleanup:
            sandbox.kill()
        sys.exit(1)


if __name__ == "__main__":
    main()
