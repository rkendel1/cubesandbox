# 基础镜像：使用 CubeSandbox 官方提供的沙箱代码运行环境
FROM cube-sandbox-cn.tencentcloudcr.com/cube-sandbox/sandbox-code:latest

# 安装 Node.js 20.x（Claude Code 要求 Node >= 18）
RUN curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y nodejs \
    && rm -rf /var/lib/apt/lists/*  # 清理 apt 缓存以减小镜像体积

# 全局安装 Claude Code CLI 工具
RUN npm install -g @anthropic-ai/claude-code

# 验证 Node.js、npm 和 Claude Code 的安装版本
RUN node --version && npm --version && claude --version

# 配置 npm 全局安装路径为 /usr/local，确保 root 用户能正常使用
ENV NPM_CONFIG_PREFIX=/usr/local
