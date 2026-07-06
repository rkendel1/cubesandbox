---
title: Claude Code 集成指南
author: shsaihdsaiudh
date: 2026-07-06
tags:
  - integration
  - claude-code
  - coding-agent
  - agent
lang: zh-CN
---

# Claude Code 集成指南

[English](../../guide/integrations/claude-code.md)

将 [Claude Code](https://docs.anthropic.com/en/docs/claude-code) —— Anthropic 开发的终端型 AI 编码 Agent —— 接入 CubeSandbox 作为执行后端。本指南涵盖两种互补的集成模式，各自配套可运行示例。

## 两种集成模式

| 模式 | 说明 | 示例目录 |
|---|---|---|
| **A. 沙箱化 Claude** | 把 Claude Code 本身运行在 MicroVM 内 | [`examples/sandboxed-claude`](https://github.com/TencentCloud/CubeSandbox/tree/master/examples/sandboxed-claude) |
| **B. 沙箱后端** | 在宿主机运行 Claude Code，通过 PreToolUse Hook 把每条 Bash 命令透明转发到 MicroVM | [`examples/sandbox-backend`](https://github.com/TencentCloud/CubeSandbox/tree/master/examples/sandbox-backend) |

两种模式共用同一套 CubeSandbox 部署、模板和 LLM 提供商配置；区别在于 Claude Code 进程**运行在哪里**以及命令**如何到达沙箱**。

## 集成目标与版本

| 组件 | 版本 |
|---|---|
| Claude Code CLI | `@anthropic-ai/claude-code`（最新版） |
| Node.js | 20+（Dockerfile 中通过 NodeSource 安装） |
| CubeSandbox 基础镜像 | `cube-sandbox-cn.tencentcloudcr.com/cube-sandbox/sandbox-code:latest` |
| E2B SDK（模式 A） | `e2b-code-interpreter >= 2.8.0` |
| CubeSandbox 原生 SDK（模式 B） | `cubesandbox`（最新版） |
| CubeSandbox 平台 | `>= 0.3.0`（暂停/恢复）/ `>= 0.4.0`（CubeEgress 凭据注入） |

## 前提条件

- 运行中的 [CubeSandbox 部署](/zh/guide/quickstart)，CubeAPI 可通过 `http://<节点IP>:3000` 访问。
- Python 3.8+。
- `cubemastercli` 在 `$PATH` 中且已连接集群。
- LLM 提供商的 API 密钥（DeepSeek、Anthropic 或 OpenAI 兼容）。

## 模板创建

### 方案一：构建自定义镜像（推荐）

```dockerfile
# examples/sandboxed-claude/Dockerfile (节选)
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

### 方案二：使用 sandbox-code 运行时安装

:::: warning 启动延迟
在沙箱创建时安装 Node.js + Claude Code 会增加约 30-60 秒的冷启动时间。生产环境建议使用方案一。
::::

```bash
cubemastercli tpl create-from-image \
  --image cube-sandbox-cn.tencentcloudcr.com/cube-sandbox/sandbox-code:latest \
  --writable-layer-size 2G \
  --expose-port 49999 \
  --probe 49999
```

`examples/sandboxed-claude/` 中的脚本会检测 `claude` 是否存在，未安装时自动安装。

## 环境变量配置

Claude Code 在沙箱中需要以下环境变量：

| 变量 | 说明 | 示例 |
|------|------|------|
| `ANTHROPIC_AUTH_TOKEN` | LLM 提供商的 API 密钥 | `sk-a1b2c3d4...`（DeepSeek）或 `sk-ant-...`（Anthropic） |
| `ANTHROPIC_BASE_URL` | API 端点地址 | `https://api.deepseek.com/anthropic` |
| `ANTHROPIC_MODEL` | 模型名称 | `deepseek-v4-pro` |

:::: tip 使用 DeepSeek？
设置 `ANTHROPIC_BASE_URL=https://api.deepseek.com/anthropic`，模型名如 `deepseek-v4-pro`。
::::

## 模式 A：沙箱化 Claude

此模式下，Claude Code 进程运行在 MicroVM **内部**。宿主机端的 Python 脚本创建沙箱、注入凭据、运行 `claude --print`、收集输出。

### 1. 单次执行

```bash
cd examples/sandboxed-claude
python run_claude_code.py "写一个对整数列表排序的 Python 函数"
```

**工作流程：**

1. 从模板创建沙箱
2. 创建非 root 用户（`dev`）并配置环境变量
3. 如果模板未预装 Claude Code 则自动安装
4. 运行 `claude --print '<prompt>'` 无头执行
5. 输出结果并销毁沙箱

### 2. 会话持久化（暂停/恢复）

```bash
# 启动会话
python resume_claude_code.py "搭建一个 FastAPI 项目骨架"

# 输出：Sandbox paused. 稍后恢复：
#   python resume_claude_code.py --resume-from <sandbox-id>

# 恢复并继续
python resume_claude_code.py --resume-from <sandbox-id> "添加 /health 端点"
```

**工作流程：**

1. 创建沙箱，运行 Claude Code，调用 `sandbox.pause()`
2. 整个 VM 状态（内存、磁盘、进程树）被快照保存
3. 之后 `Sandbox.connect(sandbox_id)` 恢复 VM
4. Claude Code 在完整上下文中恢复，所有对话和文件修改均保留

### 3. 安全出口与密钥注入

```bash
python network_policy.py "分析这段代码的安全性"
```

**工作流程：**

1. 沙箱以 `allow_internet_access=False` 创建（默认拒止）
2. CubeEgress 规则仅放行 LLM API 地址（如 `api.deepseek.com`）
3. 沙箱内设置占位凭证 `ANTHROPIC_AUTH_TOKEN=sk-placeholder`
4. CubeEgress 拦截 TLS 流量，将占位符替换为真实密钥
5. 沙箱永远看不到真实密钥——即使被攻破也无法泄露

## 模式 B：沙箱后端（Hook）

此模式下，Claude Code 在**宿主机**上正常运行，但每条 `Bash` 工具调用都会通过 `PreToolUse` Hook 透明地转发到 CubeSandbox MicroVM 中执行。AI 完全无感——它发出 `npm test`，拿回正常输出，但命令实际跑在隔离的 VM 里。

### 快速开始

```bash
cd examples/sandbox-backend
cp .env.example .env
# 编辑 .env：填入 CUBE_API_URL 和 CUBE_TEMPLATE_ID

./install.sh
```

安装完成并重启 Claude Code 后，每条 Bash 命令都会在沙箱中执行。Hook 把 `npm test` 改写为 `cubesandbox-exec --session <id> --mount <cwd> 'npm test'`，由 `cubesandbox-exec` 管理沙箱生命周期（会话级复用、cwd/env 持久化、可选 host-mount 保证文件系统一致性）。

设计思路（灵感来自 [RTK](https://github.com/rtk-ai/rtk) 的命令改写 Hook 模式）和与 MCP 方案的对比见 [`examples/sandbox-backend/DESIGN.md`](https://github.com/TencentCloud/CubeSandbox/tree/master/examples/sandbox-backend/DESIGN.md)。

### 关键特性

| 特性 | 说明 |
|---|---|
| 透明 | AI 看到正常 Bash 输出，沙箱层不可见 |
| 100% 覆盖 | 每条 Bash 命令都被沙箱化，无法绕过 |
| 会话复用 | 一个 Claude Code 会话对应一个沙箱，无逐命令冷启动 |
| Shell 状态持久化 | `cd`/`export` 在独立 `commands.run()` 调用之间保持连续 |
| 文件系统一致性 | 宿主机项目目录以相同路径挂载进沙箱 |

## 提供商支持

| 提供商 | `ANTHROPIC_BASE_URL` | 默认模型 |
|--------|---------------------|----------|
| DeepSeek | `https://api.deepseek.com/anthropic` | `deepseek-v4-pro` |
| Anthropic | `https://api.anthropic.com` | `claude-sonnet-4-6` |
| OpenAI | *(设置 `OPENAI_BASE_URL`)* | `gpt-4o` |

## 最佳实践

### 隔离开发

```
                   ┌─────────────────────────┐
                   │  CubeSandbox MicroVM     │
                   │                         │
  宿主机            │  /workspace/            │
  git clone ──────►│  ├── src/               │
                   │  ├── tests/             │
                   │  └── ...                │
                   │                         │
                   │  Claude Code 在此编辑    │
                   │  （安全、可丢弃）         │
                   └─────────────────────────┘
```

### 利用快照实现断点续跑

1. 用 `resume_claude_code.py` 启动 Claude Code
2. 定期暂停：`sandbox.pause()` 创建时间点快照
3. 如果出错，回滚到最近的快照
4. 从快照恢复继续执行

### 代码执行与结果回收

```
编排端
    │ 1. 创建沙箱
    ▼
沙箱（Claude Code 生成代码）
    │ 2. Claude Code 写入 solution.py
    │ 3. 执行：python solution.py
    │ 4. 通过 sandbox.files 读取输出
    ▼
宿主机（回收结果，销毁沙箱）
```

## 注意事项

- **需要非 root 用户。** Claude Code 的 `--dangerously-skip-permissions` 标志在 root 下不可用。脚本创建 `dev` 用户并以该用户身份运行。
- **env 变量不传递到非 root 用户。** bash 的 `su` 不继承父 shell 环境。脚本将 export 追加到 `.bashrc`，并在 `claude` 命令前拼接显式 `export` 语句。
- **CubeEgress CA（Node）。** vault 模式下沙箱需信任 CubeEgress 根 CA。Node.js 忽略系统 CA 存储，若通过 HTTPS 连接需设置 `NODE_EXTRA_CA_CERTS`。
- **Hook 后端：host-mount 前缀。** 模式 B 的文件系统一致性依赖 `host-mount`，要求项目目录在 CubeMaster 的 `allowed_host_mount_prefixes` 白名单内。

## 常见问题

| 症状 | 可能原因 | 解决方案 |
|------|----------|----------|
| `claude: command not found` | 模板中未安装 Claude Code | 用方案一重建 Dockerfile，或运行时安装（方案二） |
| `ANTHROPIC_AUTH_TOKEN not set` | 未配置 `.env` | 运行 `cp .env.example .env` 并填入密钥 |
| SSL 证书错误 | CubeProxy HTTPS 未配置 CA | 在沙箱中设置 `SSL_CERT_FILE` 或 `NODE_EXTRA_CA_CERTS` |
| 连接 LLM API 超时 | 出口策略拦截了 API 地址 | 检查 `resolve_llm_host()` 返回的主机名；确认 CubeEgress 规则 |
| `--dangerously-skip-permissions` 在 root 下失败 | Claude Code 安全策略 | 创建非 root 用户（脚本已处理） |
| `Template not found` | 模板 ID 错误 | 运行 `cubemastercli tpl list` 确认 `STATUS: READY` |
| Hook 未触发 | settings.json 未注册或 Claude Code 未重启 | 重新运行 `./install.sh`，重启 `claude` |
| `hostPath ... is not within an allowed mount prefix` | 项目目录不在白名单内 | 添加到 CubeMaster 配置，或接受隔离文件系统（见 sandbox-backend README） |

## 参考资料

- 沙箱化 Claude 示例：[`examples/sandboxed-claude`](https://github.com/TencentCloud/CubeSandbox/tree/master/examples/sandboxed-claude)
- 沙箱后端示例：[`examples/sandbox-backend`](https://github.com/TencentCloud/CubeSandbox/tree/master/examples/sandbox-backend)
- 快照/克隆/回滚：[`docs/zh/guide/snapshot-rollback-clone.md`](../snapshot-rollback-clone.md)
- 凭据注入与出口控制：[`docs/zh/guide/security-proxy.md`](../security-proxy.md)
- Host 挂载：[`examples/host-mount`](https://github.com/TencentCloud/CubeSandbox/tree/master/examples/host-mount)
- Claude Code 文档：<https://docs.anthropic.com/en/docs/claude-code>
- Claude Code Hooks 文档：<https://code.claude.com/docs/en/hooks>
