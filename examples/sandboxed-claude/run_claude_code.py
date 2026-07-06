"""
在 CubeSandbox 沙箱中无头运行 Claude Code。

创建沙箱、配置 Claude Code 环境、执行提示任务并输出结果。
支持开放出口（直连）和 vault（CubeEgress 密钥注入）两种模式。
"""

import argparse  # 命令行参数解析
import os
import shlex
import sys

from dotenv import load_dotenv
from e2b_code_interpreter import Sandbox  # CubeSandbox 沙箱 SDK
from e2b.sandbox.commands.command_handle import CommandExitException

from env_utils import build_claude_env, claude_command, get_provider, env_export_string

load_dotenv()  # 加载 .env 文件中的环境变量

CC_USER = "dev"  # 沙箱内运行 Claude Code 的非 root 用户名


def run_command(sandbox, cmd, user="root", timeout=300):
    """在沙箱中执行一条 shell 命令并返回结果。"""
    try:
        return sandbox.commands.run(cmd, user=user, timeout=timeout)
    except CommandExitException as e:
        # 超时等异常终止也算一种结果，直接返回异常对象
        return e


def main():
    # ── 解析命令行参数 ────────────────────────────────────────────
    parser = argparse.ArgumentParser(
        description="在 CubeSandbox 沙箱中运行 Claude Code"
    )
    parser.add_argument(
        "prompt", nargs="?", default="Say hello and report the current date.",
        help="交给 Claude Code 执行的任务提示"
    )
    parser.add_argument(
        "--workdir", default=f"/home/{CC_USER}/workspace",
        help="沙箱内的工作目录"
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
        "--no-approve", action="store_true",
        help="不要自动批准文件编辑和命令执行"
    )
    args = parser.parse_args()

    # 检查模板 ID 是否已设置
    template_id = args.template_id or os.getenv("CUBE_TEMPLATE_ID")
    if not template_id:
        print("错误：未设置 CUBE_TEMPLATE_ID。请通过 --template-id 参数或环境变量设置。")
        sys.exit(1)

    # 获取 LLM 提供商信息并构建环境变量
    provider = get_provider()
    claude_env = build_claude_env()

    print(f"提供商: {provider}")
    print(f"模板: {template_id}")
    print(f"提示: {args.prompt[:80]}{'...' if len(args.prompt) > 80 else ''}")

    # ── 创建沙箱 ───────────────────────────────────────────────────
    print("\n正在创建沙箱 ...")
    sandbox = None
    sandbox_id = None
    sandbox = Sandbox.create(
        template_id,
        timeout=args.timeout,
    )
    sandbox_id = sandbox.sandbox_id
    print(f"沙箱已创建: {sandbox_id}")

    try:
        # ── 创建非 root 用户（提升安全性）──────────────────────────
        print(f"正在创建用户 '{CC_USER}' ...")
        run_command(sandbox, f"id -u {CC_USER} || useradd -m -s /bin/bash {CC_USER}")
        run_command(sandbox, f"mkdir -p {args.workdir}")
        run_command(sandbox, f"chown -R {CC_USER}:{CC_USER} /home/{CC_USER}")

        # ── 如果模板未预装 Claude Code，则进行安装 ────────────────
        print("正在安装 Claude Code ...")
        result = run_command(sandbox, "which claude", timeout=10)
        if result.exit_code != 0:
            # 沙箱中没有 claude，需要手动安装
            print("  正在安装 Node.js ...")
            result = run_command(
                sandbox,
                "curl -fsSL https://deb.nodesource.com/setup_22.x | bash - "
                "&& apt-get install -y nodejs",
                timeout=180,
            )
            if result.exit_code != 0:
                print(f"Node.js 安装失败: {result.stderr}")
                sys.exit(1)
            print("  正在安装 Claude Code CLI ...")
            result = run_command(
                sandbox,
                "npm install -g @anthropic-ai/claude-code",
                timeout=300,
            )
            if result.exit_code != 0:
                print(f"Claude Code 安装失败: {result.stderr}")
                sys.exit(1)
        # 验证安装版本
        print(f"  Node: {run_command(sandbox, 'node --version', timeout=10).stdout.strip()}")
        print(f"  Claude Code: {run_command(sandbox, 'claude --version', timeout=10).stdout.strip()}")

        # ── 设置 Claude Code 环境变量 ─────────────────────────────
        print("正在配置 Claude Code 环境 ...")
        env_exports = env_export_string(claude_env)
        # 为 root 和 dev 用户同时设置环境变量
        run_command(sandbox, env_exports)
        run_command(
            sandbox,
            f"echo {shlex.quote(env_exports)} >> /home/{CC_USER}/.bashrc"
        )

        # ── 以非 root 用户身份运行 Claude Code ────────────────────
        cmd = claude_command(
            args.prompt, args.workdir,
            approve=not args.no_approve,
            user=CC_USER,
            env_vars=claude_env,
        )
        print(f"\n正在运行: claude --print '...' (以 {CC_USER} 身份)")
        result = run_command(sandbox, cmd, user=CC_USER, timeout=args.timeout - 60)

        if result.exit_code == 0:
            print("\n" + "=" * 60)
            print(result.stdout)  # 标准输出
            if result.stderr:
                print("\n[stderr]")
                print(result.stderr)
        else:
            print(f"\nClaude Code 退出，返回码 {result.exit_code}")
            print("STDOUT:", result.stdout)
            print("STDERR:", result.stderr)
            sys.exit(1)

    finally:
        # ── 清理：销毁沙箱 ─────────────────────────────────────────
        if sandbox is not None:
            print(f"\n正在销毁沙箱 {sandbox_id} ...")
            sandbox.kill()
            print("完成。")


if __name__ == "__main__":
    main()
