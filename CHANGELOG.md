# Orca × OpenViking 1.1.0

2026-12-23 · 原生版会话范围

新增默认关闭的 `allMappedBotChats`，支持按 Bot 动态匹配现有及新建聊天。支持群聊成员 ID，保留身份核验、停用名单和直属 Worker 派发校验。升级前请阅读[历史目录兼容说明](docs/operations.md)。

# Orca × OpenViking 1.0.1

2026-12-23 · Linux · Codex 兼容修复

新增默认关闭的 `filterCodexThreadMcp`。仅对原生版已获准且使用隔离配置的 Codex Bot 和直属 Worker 生效。过滤 Orca 在线程配置中注入的两个旧 MCP 入口，支持通过 preserveCodexHistorySessions 为两种 Bot 保留已有 Codex 历史目录。旧版和未选中的会话不变。新增两种 Bot 和两种 Worker 的回环测试。

# Orca × OpenViking 1.0.0

2026-12-23 · Linux · 首个正式版本

## 原生版

- 保留 OpenViking 原生 MCP 工具发现、Codex 七个 Hook 处理命令和 OMP 扩展。QA 实测清单为 28 项，具体能力由服务端和身份权限决定。
- 独立核对 Orca 会话、活动终端、直属父聊天、派发记录和用户映射。身份已核实的 Worker 在 pending 阶段即可自动召回。访问时复核，撤销或归属冲突后拒绝。
- Codex Worker 使用同步 Stop，降低任务结束时最后一轮丢失的风险，可能增加每轮结束等待时间。身份撤销后不会补发。已采集消息的空闲提交需要服务端开启调度。
- 不再依赖旧的本地工具清单缓存。合成项目专用的召回逻辑仅随旧只读版安装。

## 安装与升级

安装要求及入口见 [README](README.md)，上游版本见 [REVISION](upstream/REVISION)。安装目录的 current/VERSION 记录适配器版本。源码包包含上游源码、补丁、SDK、许可证及测试。Codex Hook 命令与信任参数按本机路径生成，安装后不要移动目录。

新装策略默认关闭。启用后原生自动采集可能包含既有聊天历史；建议先用独立测试聊天验证。升级保留安装目录内的 policy.json。旧只读版继续使用 --legacy-read-only，切换模式必须使用新目录。不要把包含自定义路由的入口目录直接覆盖为单一版本。安装不会替你更新 Orca 的启动命令或重启进程。

同目录安装过两个版本后，可使用 scripts/rollback --prefix "$prefix" 切回上一个版本，再运行 scripts/doctor --prefix "$prefix"。回滚只切换版本指针，不恢复策略或删除已经保存的记忆。

## 验收边界

真实 Codex 灰度分别验证过 Bot 到 Worker 和 Worker 到 Bot 的自动召回。最终清理后的发布包使用隔离回归，未在常驻入口切换。OMP 完整原生链路只做了隔离验证。旧试点过程和限制见 [运维记录](docs/operations.md)。
