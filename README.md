# Orca × OpenViking 身份适配器

[1.1.0 发布说明与升级注意事项](CHANGELOG.md)
[依赖清单与部署边界](docs/dependencies.md) · [运维说明](docs/operations.md)

新目录执行 `scripts/install --prefix <目录>` 默认安装 native 版。它以仓库内 `upstream/REVISION` 固定的插件为基线，保留其工具发现、会话同步和 Hook 行为。适配器负责选择会话、核对 Orca 身份、绑定对应服务地址与凭据。服务端决定实际工具清单和权限，插件本身未提供的服务端接口不会自动变成 MCP 工具。

新安装的策略默认关闭。**启用前检查原版配置**。此版所用上游默认开启自动召回和自动采集，接入的对话可能写入 OpenViking。现有只读安装升级时保留原模式。两种安装请使用不同目录，详见[安装及升级说明](docs/operations.md#原版能力与身份适配)。

## 离线试装

在 Linux 上准备 Python 3.11+、Node.js 22+ 和 GNU patch。doctor 还检查 PATH 中的 codex、omp 和 orca-ide。

```sh
prefix="$(mktemp -d)/orca-openviking"
scripts/install --prefix "$prefix"
scripts/doctor --prefix "$prefix"
make test
make integration
make hooks
```

单元和安装测试使用合成身份。集成测试会在临时 HOME 启动本机 Codex 和 OMP，用本地模拟服务验证工具可见性。需要允许本机回环连接。测试替身仅在临时安装副本中使用。

安装 native 版时会在临时 HOME 中调用本机 Codex 核对上游 Hook 清单。安装不写入用户 Codex 配置，不改变 Orca 的启动命令。参数 `--native` 可显式指定原版能力。仅复现旧试点时使用 `--legacy-read-only`。

## 接入边界

OMP 已配置旧桥接时，参见[OMP 独立部署与回滚](docs/operations.md#omp-独立部署与回滚)。原生版可用 `ompAllowedMcpServers` 限制目标进程加载的 MCP，并过滤 ACP 中重复的旧桥接。

只有显式经过以下入口的进程才会执行本适配器。入口要求 PATH 中能找到原始程序。

```sh
"$prefix/current/orca-codex" app-server
"$prefix/current/orca-omp" acp
```

入口保留系统 HOME。默认沿用原 Agent 配置。设置 isolatedAgentHomes 为 true 后，目标进程使用独立 Agent 目录，需单独确认登录和模型设置。它检查 Orca 提供的 ORCA_STRUCTURED_SESSION=1 和 ORCA_AGENT_SESSION_ID，通过 Orca CLI 查询身份。策略还必须显式列出获准的父会话 UUID。不要手工伪造会话变量。未命中、查询失败或发现已知 MCP 冲突时透传原启动参数。适配器不移除已有的全局插件。

独立目录只影响经入口新启动的进程，无法移除 Orca 运行时另行注入的服务。上线前应确认目标进程没有旧桥接或运行时重复注入，且不会跨身份复用同一 app-server。详见[运维说明](docs/operations.md)。

## 会话覆盖与历史兼容

默认关闭。先按[部署指南](docs/operations.md)配置身份映射、服务凭据和启动入口，再启用目标会话。默认映射全栈工程师和测试工程师，原生版另支持显式加入代码 Bot 与运维 Bot。四种身份均需独立核验直属 Worker。用 `scripts/stage-code-ops --prefix <新目录>` 可生成[关闭状态的预安装](docs/operations.md#代码与运维的离线预安装)。

| 场景 | 配置 |
| --- | --- |
| 仅指定聊天 | 在 `allowedRootSessions` 列出完整的 Orca 会话 ID |
| 已映射 Bot 的所有未关闭聊天 | 原生版设置 `allMappedBotChats` 为 `true`，保留非空的根会话列表 |
| 临时排除某个聊天及其直属 Worker | 将该聊天 ID 加入 `disabledSessions` |

切换 Codex 配置目录前，先确认原线程存储位置。使用隔离目录时，按部署指南设置 `preserveCodexHistorySessions` 保留原目录。插件不会自动迁移历史。恢复旧聊天后，原生 Hook 可能采集历史内容。

## 旧版试点记录

以下记录属于旧版只读适配器，使用十项工具清单，写入仅限 P17 的临时授权。

P19 合成项目自动召回仍为实验功能。真实 Worker 首轮未通过验收，试点开关已关闭。详见[验收记录](docs/operations.md#p19-定向自动召回实验默认关闭)。

[P20–P23 按需检索与验收](docs/operations.md#p20-按需检索说明)通过 MCP 提供可选的使用建议，默认关闭。真实 QA Worker 已通过一次按需检索验收，验收后已回滚。此功能独立于 P19 自动召回。

## 本地发布

在干净的 Git 工作区运行 `scripts/package`。脚本将 HEAD 的已跟踪文件打包到 dist，生成 SHA-256 校验文件，解包后在临时目录验证安装、升级和回滚。校验命令为 `cd dist && sha256sum -c orca-openviking-1.1.0.tar.gz.sha256`。不切换常驻入口。

## 记忆质量观测

[本机看板、隔离验收与新 Bot 使用说明](docs/memory-quality.md)
