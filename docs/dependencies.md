# 依赖清单与部署边界

适用于 1.1.0 原生适配器。安装和策略配置见[运维说明](operations.md)。以下版本是本地核对值，除明确声明的下限外，未验证其他版本的兼容范围。

## 启动与访问路径

```mermaid
flowchart TD
  A[Orca Runtime] --> B[orca-codex 或 orca-omp]
  B --> C[Python 启动器]
  C --> D[Node.js 身份解析]
  D --> E[Orca CLI 查询聊天和派发关系]
  C --> F[Codex app-server + Hooks + MCP 代理]
  C --> G[OMP acp + Pi 扩展 + 内置 SDK]
  F --> H[身份复核与用户凭据]
  G --> H
  H --> D
  H --> I[OpenViking REST 与 MCP]
  I --> J[服务端存储、向量和提取模型]
```

Orca Runtime 经配置的入口启动 Agent。适配器调用 Orca CLI 查询身份，不通过它启动 Agent。普通终端直接运行 codex 或 omp 不经过这条路径。

## 按阶段准备环境

| 阶段 | 依赖 | 用途与限制 |
| --- | --- | --- |
| 原生安装 | Linux、POSIX sh、Python 3.11+、GNU patch、Node.js、Codex CLI | Python 启动器使用 tomllib。安装器复制上游源码、应用补丁、校验 SDK，并在临时 HOME 调用 Codex app-server 检查 hooks/list。即使只部署 OMP 也会执行此检查 |
| 离线检查 | Python、Node.js、codex、omp、orca-ide | 当前 doctor 对三个 CLI 都做 PATH 检查。通过检查不代表已登录或服务端可用 |
| 共同运行环境 | sh、Python、Node.js、Orca Runtime、匹配的 Orca CLI、可访问的 OpenViking 服务 | CLI 默认使用 orca-ide，开发环境可用 orca-dev 或 ORCA_CLI_COMMAND。需要 bot chats、orchestration worker-list 和 dispatch-show 的 JSON 接口 |
| Codex 路径 | codex app-server、可用的登录与模型配置 | Hook 和 MCP 代理由 Node.js 执行。保留旧线程时需继续使用其原配置目录 |
| OMP 路径 | omp acp、可用的模型配置、Pi 扩展加载能力 | 入口传入 --extension。SDK 已打包，正常运行无需重建 |
| 服务端 | OpenViking REST、MCP、用户凭据与相应权限 | 语义检索、自动提取分别依赖服务端的向量与提取模型配置。适配器不安装服务、模型或 Studio |

上游 Pi 扩展声明 Node.js >=22.19.0，部署两个宿主时建议统一满足该下限。本机核对值为 Python 3.13.14、Node.js 24.24.0、Codex CLI 0.178.0、OMP 19.4.3、Bun 1.4.4。

## 当前环境绑定

- [身份后端](../identity/backend.mjs)固定连接 `http://127.0.0.1:1934` 和 `/mcp`，账户为 `orca`。异机或容器部署时要核对回环地址。不能只改 ovcli.conf 切换后端。
- 安装前缀下的 `policy.json` 控制启用范围。默认映射为全栈工程师 → `fullstack-bot`、测试工程师 → `qa-bot`。原生版另支持代码 Bot → `code-bot`、运维 Bot → `ops-bot`，需在策略中显式选择。新增 Bot 需同步调整[身份解析](../identity/orca-identity.mjs)、[启动器](../launcher/overlay-wrapper.py)、身份后端、默认策略与测试。仅改部署策略不足以接入。
- 用户密钥从 `~/.openviking/orca-bridge/credentials/<用户>.key` 读取。文件须归运行用户所有，组和其他用户无权限，建议 0600。此目录名沿用旧版，原生路径不要求启动旧 Bridge 进程。
- Hook 状态和待处理数据保存在 `~/.openviking/orca-plugin/<用户>/`。共享隔离模式使用 `~/.openviking/orca-codex`，需提前准备目录和登录。历史兼容名单只选择目录，不迁移对话。
- 身份解析依赖 Orca 提供的结构化会话信息。CLI 查询失败时，Agent 可能仍能启动，但无法获得适配器绑定的记忆能力。

## 仓库内交付的依赖

| 内容 | 来源和版本 | 维护方式 |
| --- | --- | --- |
| Agent Hook 插件及 Pi 扩展 | [上游快照](../upstream/REVISION) dd2861d7299e3608c6e409d75e71a74dda301035 | 许可证见 [upstream/LICENSE](../upstream/LICENSE)。原生安装应用 [identity.patch](../patches/identity.patch)，旧只读版另用 read-only.patch |
| MCP 客户端 | [Pi 扩展清单](../upstream/examples/pi-coding-agent-extension/package.json) 直接依赖 @modelcontextprotocol/client 2.0.0 | [锁文件](../upstream/examples/pi-coding-agent-extension/package-lock.json) 含 13 个依赖条目，包括 core 2.0.0 和 zod 4.6.5。锁文件根版本为 0.4.45，清单版本为 0.4.46，升级上游时复核 |
| OMP SDK | [入口](../scripts/sdk-entry.ts)、vendor/sdk.mjs.gz、[校验值](../vendor/sdk.sha256) | 安装时校验压缩包 SHA-256，再解压为 pi/sdk.mjs。[第三方许可证](../vendor/licenses/) |

## 开发和验证

常规安装使用仓库快照和 Python 标准库，无需执行 npm install 或 pip install。以下命令从仓库根目录执行。

| 命令 | 额外条件 |
| --- | --- |
| make test | GNU Make 和安装、检查所需的 CLI。包括 Node 测试与 Python 生命周期、透传等测试 |
| make integration、make hooks | 真实宿主程序、临时目录和本地回环监听权限。使用模拟服务 |
| scripts/package | 干净的 Git 工作区、tar、gzip、sha256sum 和安装检查环境。仅打包 HEAD |
| scripts/rebuild-sdk 新目录 | npm、Bun、gzip、sha256sum、cut 和可用的 npm 缓存或网络。先对比产物与许可证，再决定是否更新 vendor |
| scripts/idle-impact.py、tests/idle-commit.py | 额外需要可导入 openviking 的 Python 环境，独立于常规安装 |

快速检查本地 SDK 完整性：

```sh
printf '%s  %s\n' "$(cat vendor/sdk.sha256)" vendor/sdk.mjs.gz | sha256sum -c -
```
