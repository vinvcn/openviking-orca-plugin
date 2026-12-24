# 运维说明

## 原版能力与身份适配

新安装默认使用 native 构建，补丁见 `patches/identity.patch`，上游基线以 `upstream/REVISION` 为准。新建安装目录，运行 `scripts/install --native --prefix "$prefix"` 和 `scripts/doctor --prefix "$prefix"`。新安装不会自动启用聊天或切换 Orca。现有目录不传模式时沿用已有模式，显式指定不同模式会被拒绝。旧版专用的 `scripts/stage-qa` 和 `tests/qa-live.py` 保留只读语义。

| 层次 | native 的行为 |
|---|---|
| 会话 | 沿用会话白名单、禁用列表和独立配置目录。未选中时透传。 |
| 身份 | 绑定 Orca 用户、账号、1934 服务地址及用户专属 Hook 状态目录。每次访问验证身份，禁止将请求重定向至其他地址。 |
| MCP | 绑定后从服务端实时发现工具，沿用原版消息处理。保留服务端 instructions，可按原策略追加检索建议。没有本地十项限制或临时 remember 内容匹配。 |
| 新 Worker | 只要核实活动会话、派发和唯一直属父聊天，任务仍为 pending 也可按身份访问。工具清单来自服务端，不需要预热缓存。缺少绑定或身份被撤销时拒绝访问。 |
| Codex | 从上游 hooks.json 解析六类事件、七个处理命令。用临时 HOME 检查 hooks/list，生成仅当前发布目录使用的命令与信任参数，按进程注入。部署前检查宿主是否已有同名 Hook 或自定义 hooks.state，避免配置覆盖或重复执行。 |
| OMP | 使用上游扩展和内置 SDK 依赖，恢复原版工具注册与 /viking 命令。 |
| 配置 | 保留上游自动采集、自动召回、压缩提交和其他选项。绑定身份后 REST 写入不再被统一阻止。原版配置、宿主能力、服务端权限仍分别生效。旧 P17、P19 试验开关不适用。 |

**数据影响**　上游 autoCapture、autoRecall 默认值为 true。启用后可能发送对话及工具上下文并写入记忆。切换前应核对收录范围、工作区原有配置和身份映射。在独立安装目录验证后再切换 Orca 入口，保留原目录以便恢复。切回旧版本不会撤销已经写入的资料。

**回归范围**　make integration 会启动临时 Codex、OMP 与本地模拟服务。tests/native.py 验证配置保留、工具动态发现、模拟写入与撤销、自动召回及会话提交。模拟服务只验证协议和请求，不证明真实服务端允许任何特定写入或管理操作。下面的 P 系列记录描述旧版试点。


## 只让指定 Worker 加载 OMP 插件

保留 Orca 的 OMP Command 和全局 OMP 配置。在专用验收目录的 `.omp/extensions/openviking.ts` 放入下面两行，把路径换成当前用户安装的绝对路径。不要将本机绝对路径提交到项目仓库。

```ts
import setup from '/home/USER/.openviking/orca-adapter-omp/current/omp-worker.mjs'
export default setup
```

从测试工程师或全栈工程师单聊派发 `orchestration worker-start --agent omp --worktree path:<验收目录> --spec '<任务>'`。目录必须已在 Orca 注册且允许 OMP 加载项目扩展。只在专用目录使用。加载时插件查询真实派发和父聊天，只有已绑定的直属 Worker 可启动。普通 OMP、父 Bot、其他 Bot 及非结构化会话跳过。删除该项目入口即可停止后续加载。

这种方式不经过 Python 启动器，不能应用启动参数白名单或过滤 ACP 注入。宿主可能仍提供旧 MCP 工具。不能用旧工具数量或健康检查单独证明原生插件工作。核对对应身份下的 `hooks/pi`、`pi-` 服务端会话、首轮输入与回答。不要把 `mcp-store-` 主动写入当作自动采集。实际撤销可能早于末轮采集。

若首次身份已绑定且送达仍为 pending，查询 Worker 和 dispatch 期间可能正好变为 dispatched。遇到两次快照状态不一致时，插件重新读取一次完整记录，仍需校验父聊天、派发 ID 和用户。已撤销的连接不能借重查恢复。

### 真实 OMP Worker 验收记录

2026-12-23，两个 Bot 各用独立新聊天派发指定目录的 OMP Worker。未改变 Orca Command。两边在身份复核修复后各注册 28 个原生工具，健康检查成功。带工具的会话分别采集 5 条和 19 条消息，空闲阈值 1800 秒。另有旧 MCP 主动写入的合成记录，不能据此确认原生自动提取。

正式项目入口复测中，两名 Worker 收到相同的合成问题，输入不含预存答案。QA 的 recallBlock 含目标，回答正确。全栈侧 recallBlock 不含目标，回答未知。两份 OMP 转录中仅有 Orca 的 worker_done 汇报，没有主动检索。该对照仅验证此条私有事实的可见性。

单轮任务可能在首个工具调用中用 bash 执行 `orchestration send --type worker_done`，随后派发撤销。原生补丁在这条调用前通过现有采集流程同步可见分支。仍执行原有权限检查。此时 OMP 可能只提供用户消息，不能保证包含本轮助手答复。派发结束后不会补写。其他汇报方式不保证触发提前同步。复测两名 Worker 都由 0 条变为 1 条，空闲阈值均为 1800 秒。检查时提交数为 0，未据此判定长期提取或 Worker 到 Bot 的反向召回通过。

### 2026-12-24 末轮和自动提交复核

上轮 6 个 Pi 会话中，4 个非空会话都已自动提交，另 2 个为空。仅 QA 的 5 条消息会话报告一次记忆写入。全栈侧同名实体有主动写入来源，不能据实体存在认定为自动提取。

OMP 可能在 `message_end` 之前发起完成汇报。新版监听 `message_update`，按工具调用 ID 关联本轮已经生成的助手正文和汇报调用，在汇报发出前用原生采集通道同步。只保留文本和本次调用，不复制推理内容。尚无正文时保存结构化汇报。如果是参数明确、派发 ID 匹配的 Orca 完成命令，也将字面量 `--body` 作为助手文本交给原生提取。不会执行命令、展开变量或读取文件。未识别的格式仅保留原生工具记录。无法回收撤权后才生成的回复。流式和持久化版本使用同一采集游标键。运行 `python3 tests/native.py --omp-done` 用本机 OMP、模拟模型及服务验证汇报时撤权的情况。

新安装的 `workerIdleSeconds` 默认 300，适用于 Codex 和 OMP 原生直属 Worker。范围为 300 到 604800 秒，省略或 null 跟随原生配置。上游显式禁用空闲提交时仍关闭。升级保留已有 policy.json，需在各自安装目录设置此字段。Bot 继续使用上游设置。服务端空闲调度每次扫描才会发现到期会话，提取还会产生异步延迟。核对 `last_auto_commit_at`、`pending_tokens`、`memories_extracted`、实体内容与新聊天的 `recallBlock`，分别记录各环节。父聊天也可能收到 Worker 汇报，归因时需排除其他已提交的来源。

### 2026-12-24 真实双向盲测

测试和全栈分别从新聊天派发 OMP Worker，使用临时原生安装，未修改 Orca 默认命令。首轮两名 Worker 都答对了各自已有的合成事实。每个新事实的产生者只调用一次 Orca 完成汇报，原始问题不携带答案。以下结果按两种身份各一次统计。

| 观察项 | 第一轮 | 增加纯工具汇报正文后的复测 |
|---|---|---|
| 采集用户和助手各一条 | 2/2 | 2/2 |
| 自动提交一次，待处理量归零 | 2/2 | 2/2 |
| 长期实体代号与原始汇报完全一致 | 1/2 | 2/2 |
| 新 Codex 聊天的召回块和答复均与原始代号一致 | 1/2 | 2/2 |

首轮全栈汇报仅有工具参数，归档正确，但提取实体中的代号已变化，接收方复述了错误值。未手动更正或删除该合成记录。两次交叉身份对照均答未知，召回块均未命中对方的代号。复测使用两个新项目，两个来源会话都只有完成汇报工具调用，均能从正文和工具参数核对原值。提取完成时对应父聊天尚未提交。样本不足以估计长期准确率，未验证所有访问控制场景。重要精确标识应保留可核对的原始依据。

## 代码与运维的离线预安装

运行 `scripts/stage-code-ops --prefix <新目录>`。只接受新目录。生成的原生安装只列出代码 Bot 和运维 Bot，`enabled=false`、`allMappedBotChats=false`，根聊天列表为空。该命令不配置 Orca，不创建或复制凭据。离线 doctor 仅确认文件和策略结构。

真实启用前应分别核对 Bot 显示名、专用身份、服务端权限和各自密钥文件。不要借用其他身份。先在新的合成聊天验收自动采集、反向召回与隔离，再考虑历史会话。若将映射合并至原有安装，注意已开启的 allMappedBotChats 会立即扩大新启动进程的覆盖范围。旧版只读入口不支持新增身份。回滚须同时恢复策略和版本，未启用的独立预安装可用 `scripts/uninstall --prefix <目录>` 归档。

## OMP 独立部署与回滚

本机 Orca 使用 `omp acp`，随后可传多组 `--plugin-dir` 和一个 `--model`。入口追加 Pi 扩展，保留原参数顺序。不要用入口覆盖 PATH 中的 omp。

1. 用 `prefix="$HOME/.openviking/orca-adapter-omp"` 指定独立目录，首次运行 `scripts/install --native --prefix "$prefix"`。独立安装有自己的 policy.json，停用会话时需同步维护两个安装的 disabledSessions。
2. 保持 `isolatedAgentHomes=false`，沿用 Orca 传入的 PI_CODING_AGENT_DIR 或 OMP 默认目录。登录、扩展、模型及本地历史继续由原账号管理。两个 Bot 若使用同一账号，仍共享本地目录。OpenViking 按各自身份绑定。切换账号或目录后无法保证原 ACP 会话可恢复。
3. 核对 bots、allowedRootSessions、disabledSessions 和 enabled。启用 allMappedBotChats 后会动态匹配策略中各 Bot 的未关闭单聊、群聊成员及直属 Worker。仍须保留非空的 allowedRootSessions。旧聊天恢复后可能采集历史。
4. 对支持 `--only-mcp` 的 OMP，可将 `ompAllowedMcpServers` 设为非空服务名数组。本机使用 `["context7"]`。这会限制目标进程从全局及项目配置加载的 MCP，其他需要保留的服务也要列入。Pi 扩展自行发现 OpenViking 工具，不需要将它列入。不要覆盖已有更严格的限制。ACP 新建、加载、恢复及分叉请求另行移除名为 orca_openviking、openviking-test、openviking-memory 的服务。不同名称的桥接和其他扩展需另行检查。默认 null 保留冲突透传行为。
5. 运行 `scripts/doctor --prefix "$prefix"`。离线检查不会切换路由。获准启用真实采集后，在 Orca 的 OMP Command 填入 `$prefix/current/orca-omp` 展开后的绝对路径。不要附加 acp。只对新启动的进程生效。验收时分别检查工具发现、检索、采集、提交、跨会话召回和撤销。
6. 回滚时先恢复 OMP Command 原值（本机原为空），再结束受影响的测试进程。若只做了独立安装，可用 `scripts/uninstall --prefix "$prefix"` 归档目录。升级后的版本回退使用 `scripts/rollback --prefix "$prefix"`，策略另行恢复。上述操作不撤销已写入的记忆。

## 策略

安装后编辑前缀下的 policy.json。enabled 默认为 false。将目标 Bot 主会话 UUID 写入 allowedRootSessions，再设为 true。默认只有这些主会话及其直接派发的 Worker 可接入。缺少白名单或列表为空时不接入。P9 升级会保留旧策略，需手动补充此字段。将不参与的会话 UUID 写入 disabledSessions。原生版支持全栈工程师、测试工程师、代码 Bot 和运维 Bot，分别映射到 orca 下的 fullstack-bot、qa-bot、code-bot 和 ops-bot。旧只读版只支持前两个身份。Worker 必须匹配派发关系。只有旧只读版保留等待送达确认的限制。撤销后重新检查工具列表，重启目标进程可清除宿主缓存。

正式后端固定为 http://127.0.0.1:1934/mcp 。凭据由运行时读取 ~/.openviking/orca-bridge/credentials/ 下对应的 fullstack-bot.key、qa-bot.key、code-bot.key 或 ops-bot.key，要求当前用户拥有且组和其他用户无权限。安装不创建凭据。原生版自动采集和召回默认开启，旧只读版默认关闭。doctor 只做离线检查，不验证服务、凭据或真实派发。

### 1.1.0 动态聊天范围

仅原生版支持 `allMappedBotChats`。默认值为 false。开启后，适配器在启动及访问时核对 Orca 当前聊天归属，允许已映射 Bot 的未关闭聊天和直属 Worker。群聊使用完整的 `bot-group-member-<UUID>`，不能去掉前缀。停用名单继续生效。

保留非空的 `allowedRootSessions` 作为关闭动态模式后的回退范围。需要保留原 Codex 目录的聊天 ID 必须同时列在该列表与 `preserveCodexHistorySessions` 中。已在专用目录创建的线程应继续使用专用目录。部署前备份策略，确认原目录和专用目录均能登录。执行 `scripts/doctor --prefix "$prefix"` 后再启动新进程。回退时先关闭动态模式，并恢复与目标版本兼容的策略文件，版本回滚不会自动恢复策略。

### 1.0.1 原生版 Codex 兼容开关

使用独立 Agent 目录时，`filterCodexThreadMcp=true` 可在身份核实后过滤 Bot 和直属 Worker 线程的旧 MCP 点分键。仅保留历史的 Bot 沿用原 CODEX_HOME 并在本进程屏蔽旧 MCP。直属 Worker 使用专用目录。原有 `filterQaThreadMcp` 仍仅限 QA Bot。未授权的聊天原样透传，旧全局配置不会被删除。

## P11 独立 Agent 目录

在安装前缀的 policy.json 中将 isolatedAgentHomes 设为 true，同时启用 enabled 并填写 allowedRootSessions。未设置时保留旧模式。只在身份匹配后为子进程选择目录，系统 HOME 保持原值。

| Agent | 子进程变量 | 相对于前缀的目录 |
| --- | --- | --- |
| Codex | CODEX_HOME | profiles/qa-bot/codex |
| OMP | PI_CODING_AGENT_DIR | profiles/qa-bot/omp |

全栈工程师使用 fullstack-bot 子目录。同一 Bot 和它的直接 Worker 共用对应 Agent 目录。目录按需以 0700 创建，升级和回退不覆盖，卸载时随前缀归档。若在其中登录，应把归档视作敏感数据。

原配置、登录凭据和历史不会自动复制。新目录的账号、模型和历史恢复需要单独验证。先用新会话试点。切回旧模式时将 isolatedAgentHomes 设为 false 并重新启动目标进程。普通会话继续使用原配置，包括原有插件。未匹配、目录异常或发现已知冲突时按原参数启动，不注入新插件。项目配置、运行时注入和共享进程仍需单独核对。

## 升级和退出

同一前缀串行操作。再次安装保留策略。新版本构建通过后才切换 current。rollback 交换 current 和 previous，策略不回退。先停止使用入口并退出相关进程，再卸载。卸载将整个目录改名归档到同级目录，旧版本和策略仍保留。

```sh
scripts/install --prefix "$prefix"
scripts/doctor --prefix "$prefix"
scripts/rollback --prefix "$prefix"
scripts/uninstall --prefix "$prefix"
```

## 来源和维护

upstream/REVISION 固定 volcengine/OpenViking 提交。upstream/examples 内保留两个示例的原始源码。许可证见 upstream/LICENSE、upstream/examples/LICENSE 和 vendor/licenses。安装在新版本目录应用 patches/read-only.patch，再加入 identity、launcher 和校验过的 SDK。

更新时从固定提交重新取示例、复核补丁和许可。需要联网重建 SDK 时，在仓库外用新目录运行 `scripts/rebuild-sdk "$(mktemp -d)/sdk"`。脚本使用示例锁文件、npm 和 Bun，输出供人工审查。检查依赖许可及差异后将 sdk.mjs.gz 和 sdk.sha256 一起更新到 vendor。构建工具版本和压缩实现可能影响字节结果。重新运行两组测试。

## P10 本机只读验证

单独运行 `python3 tests/qa-live.py`。它需要运行中的 Orca、测试工程师唯一的 home 会话、已有 QA 凭据和 1934 测试服务。它只在临时前缀启用该会话，通过真实 CLI 查询身份，检查第一页活动 Worker。匹配数量为零时，不能据此确认真实 Worker 继承。

脚本在目标会话的临时原配置里放置模拟旧桥接，开启独立目录，再用临时 CODEX_HOME 启动本地 app-server，分别检查普通和目标会话的 MCP 数量。随后独立启动同一安装包的代理，用合成随机字符串调用 find 并验证撤销。不会打印检索内容，不发送模型消息，不修改 Orca。此测试不覆盖 Orca Runtime 对实际 Bot 的启动参数、旧桥接注入或真实记忆正文读取。

## P12 运行时接入预检

安装后可执行入口为 current/orca-codex 和 current/orca-omp。两者分别固定 Agent 类型，原样转交参数。不要把它们改名覆盖 PATH 中的原程序。运行 `scripts/qa-preflight --prefix "$prefix"` 可查询本机测试工程师的工具来源、唯一主会话、策略和独立 Codex 登录状态。默认模式须先有权限为 0700 的 profiles/qa-bot/codex 目录。检查不替用户登录。返回非零表示有阻断或查询异常。登录状态不能证明模型有调用额度。

本机源码中 runtime-structured-agent-host.ts 从共享设置取得命令，structured-agent-command-resolution.ts 读取 agentCmdOverrides[agent]。用它替换命令会覆盖同类 Agent 的其他会话。codex-structured-launch-resolution.ts 对自定义命令禁用共享服务，并可通过 threadConfig 注入 Bot 工具。因此即使包装器透传普通会话，也不能保证 Runtime 行为保持原样。

测试工程师现有自带服务 openviking-test 和继承的 orca_openviking 来源不同。独立配置可以隔离默认配置中的旧桥接，不能保证移除 Bot 自带工具。未确认单会话启动范围、独立账号以及旧服务切换方案前，保留原配置。临时验证不代表已切换 Runtime。最终验收需在真实主会话和直属 Worker 检查工具清单、身份、撤销及普通会话对照。

## 共享 Orca 专用 Codex 登录

在 policy.json 中同时将 isolatedAgentHomes 和 sharedCodexHome 设为 true，并按前文配置主会话和 enabled。旧安装缺少 sharedCodexHome 时仍使用按 Bot 分开的目录。共享模式下，获准的 Codex 进程使用已登录的 ~/.openviking/orca-codex，目录须属于当前用户、权限 0700 且不能是符号链接。qa-preflight 也会改查该目录。无需复制凭据。卸载适配器不会删除这个外部目录。

同一目录意味着各 Bot 共享 Codex 登录、配置和本地历史存储，OpenViking 用户仍按每个会话判定。OMP 保持分目录。用 `python3 tests/qa-live.py --shared-codex-home` 验证真实 QA 身份、账号可见性和工具列表。此模式继承本机网络代理，不发送模型消息。临时进程验证不能替代 Orca 实际派发验收。

## QA 线程级 MCP 兼容开关

filterQaThreadMcp 默认关闭。仅对经 orca-codex 启动、启用 isolatedAgentHomes 且成功绑定 qa-bot 主会话的专用进程生效。该进程不能与其他会话共用。启动器转发标准输入，在 thread/start、thread/resume 和 thread/fork 的 params.config 中去掉 Orca 添加的 mcp_servers.openviking-test.* 与 mcp_servers.orca_openviking.* 点分键。其他键保留。标准输出和错误直接连接宿主。没有修改 Bot 的工具清单。

仅覆盖当前 Orca 的点分键格式。不会删除目录、项目配置中的服务，也不处理 OMP、Worker 或其他 Bot。预检仍将 Bot 自带服务列为阻断项，因为真实 Runtime 是否经过入口、是否只传入上述键尚未验证。临时 QA 测试使用模拟线程配置、真实 Codex 和真实 1934 检索。关闭开关并重启该专用进程即可恢复原转发方式。

## P14 固定入口与 Runtime 切换

仅首次创建使用 `scripts/stage-qa --prefix "$HOME/.openviking/orca-adapter"`。命令拒绝覆盖已有目录，检查专用登录和唯一 QA 主会话，然后启用该主会话与直接 Worker 的启动策略。不会注册 Orca 命令。安装后可运行 `python3 tests/qa-live.py --staged "$HOME/.openviking/orca-adapter"`。测试显式调用入口，创建临时线程，模拟线程工具注入，并经 Codex 调用测试实例的 find。不修改策略，不派发 Worker。

在 Orca 的 Agent 设置中，先只将 Codex 的 Command 指向当前用户目录下的 .openviking/orca-adapter/current/orca-codex，填写展开后的绝对路径，不追加 app-server。保留 OMP 原设置。此项作用于全体新启动的 Codex 进程。普通会话保留原参数和目录，结构化会话可能增加身份查询时间。自定义命令使新会话无法进入共享池，即使将来启用共享设置也是如此。已有进程可能被重新连接，不能据此判断新入口已经执行。

切换前保留原 Command 值。若启动异常，恢复原值，等使用入口的进程退出后再卸载。仅关闭策略无法恢复共享资格。实际 Bot 的旧 MCP 仍在配置中，须核对真实会话工具列表及 Worker 继承后再扩大范围。

## 恢复已有的 QA 聊天

Codex 按当前配置目录查找 threadId。把已有聊天切换到新目录会导致找不到旧对话。将需保留原目录的 QA 会话 ID 同时列入 allowedRootSessions 和 preserveCodexHistorySessions，并启用 filterQaThreadMcp。适配器保留 Orca 传来的 CODEX_HOME 和原登录状态，仅对该进程停用原配置中已存在的 orca_openviking、openviking-test，并过滤线程注入。已停用的条目仍可能显示在服务状态列表中，检查是否实际提供工具。此模式不会复制历史或凭据。

直属 Worker 继续使用独立目录。新聊天有自己的 ID，不会自动继承同一 Bot 其他聊天的白名单。切换策略后应使用新启动的进程验证。运行中的线程不会热切换。回退到不支持该策略的版本前应先停用试点，否则原聊天可能再次无法恢复。

## P16 只读工具范围

工具定义固定在 identity/catalog.mjs，来自 1934 测试服务的 tools/list。Codex 和 OMP 共享同一份清单，工具发现不需要在派发确认前访问上游。每次调用仍需验证会话与派发关系。工具能否访问具体内容取决于服务端权限。

| 类别 | 工具 |
| --- | --- |
| 检索与规则 | find、rule_search |
| 目录与文件定位 | list、tree、glob、grep |
| 内容读取 | read、session_history、download |
| 服务检查 | health |

download 返回有时效的下载链接，按敏感信息处理，不要公开转发。session_history 可能包含过去的对话，仅在明确需要时读取。search 在此版本服务端声明 readOnlyHint=false，因此未开放。权限、用户、隐私、监控管理、其他 MCP 的发现和转调均不在清单内。自动捕获、自动召回和写入仍关闭。

升级时复核上游定义和只读标注。重跑 make test、make integration 以及指定前缀的 tests/qa-live.py --staged 检查。最后一项会在临时线程执行合成检索和健康检查。进程在启动时加载版本，旧进程需退出后重新启动才会采用新清单。

2026-12-23 本机验收中，测试工程师聊天直接派发了一个 Codex Worker。启动时观察到 pending，随后进入 dispatched 和 ready。父会话、派发 ID、qa-bot 映射和共享 Codex 目录均匹配。Worker 报告仅一个 OpenViking 命名空间、10 个工具，调用一次 health 成功。本次没有用真实 Worker 读取记忆，也未验证跨 Bot 内容隔离、写入或真实 OMP 派发。

## P17 合成记忆验收

正常策略不含 rememberPilot。临时验收只面向一个已入选的 QA 父会话和它的直属 Worker。策略中的 root 指定该父会话，expiresAt 使用毫秒时间戳，配置时有效期不超过 30 分钟。botTag 和 workerTag 各为四个大写字母和五个数字。identity/remember.mjs 按角色生成唯一许可的文本。仅允许一条 user 消息，拒绝额外字段及其他正文。直接 Worker 在派发确认前不能调用。

每个代理进程至多尝试提交一次，失败也不自动重放。这不是跨进程去重。验收后移除 rememberPilot。已有宿主可能缓存工具名称，调用时会重新检查权限。关闭试点不会清除服务器上已经生成的合成记忆。日常自由写入、write、edit 和自动捕获仍关闭。

2026-12-23 在 1934 上由 QA 主聊天与 Worker A 各提交一条合成项目事实。A 第三次查询命中主聊天的事实，主聊天第二次查询命中 A 的事实，Worker B 首次查询均命中。两个 Worker 的直接派发和身份均经过进程核对。按项目名 find 和按标记 grep 均命中两条。对这两个 QA 记录执行内容读取，qa-bot 均为 HTTP 200 且内容匹配，fullstack-bot 均为 HTTP 403。此结果限于这两个文件和此方向的测试，不代表所有权限或索引通道。已撤销临时授权，两个已选会话的新工具清单均恢复为 10 个。

## P18 生命周期回归

运行 `make hooks`。需要本机 Codex、OMP、Node.js、Python 3.11+、GNU patch 和回环连接。测试使用临时安装、合成会话、模拟模型和模拟 OpenViking。不会调用实际的 1934 服务或发送 Orca 消息。测试结束后清理临时目录。不要在日常配置目录里直接运行 tests/hooks.py。

- Codex app-server 在临时 CODEX_HOME 中读取插件模板的五条主命令。测试先用 hooks/list 检查命令集，只在临时目录通过 config/batchWrite 信任这五条命令，再验证执行结果。覆盖启动、提示提交、轮次停止、压缩前、线程卸载和恢复后首轮。不启用独立的使用统计脚本。
- OMP ACP 加载官方扩展适配版，记录回调开始及完成。用两轮合成上下文和扩展的 compact 接口触发压缩，检查 session_start、before_agent_start、context、turn_end、agent_end、session_before_compact、session_compact 和 session_shutdown。
- 第一轮保持自动功能关闭，不应产生任何 OpenViking 请求。第二轮只修改测试副本，开启模拟召回和捕获。模型请求必须出现来自检索响应的专用标记。记录捕获请求进入权限检查之前的路径，并确认没有会话写入或提交到达模拟服务。

这些结果覆盖本机宿主的事件传递和模拟召回，不证明 Orca 在真实 Worker 中传递全部事件，也不证明服务器已保存消息或执行提交。模拟召回走过 /api/v1/search/search。真实环境启用前应先核实接口是否修改会话状态、哪些提示内容会被发送，以及如何限定在选定的聊天中。历史兼容模式使用原 CODEX_HOME，不要把测试 hooks.json 或信任记录拷到那里。

## P19 定向自动召回实验（默认关闭）

仅覆盖两个 P17 合成项目。recallPilotRoots 必须是 allowedRootSessions 的子集，空列表关闭。仅对指定 QA 聊天及其直接 Codex Worker 生效。不会开启官方插件的全量 autoRecall、autoCapture 或提交，也不会发送原始问题。检索目标固定为本机 1934 上 QA 私有记忆目录，调用只读 find。返回内容只保留与项目、用途及代号格式匹配的唯一结果。调用前后重新验证身份，失败或结果冲突时不注入。已传给 Codex 的片段可能保留在该聊天的历史中，关闭开关不会清除历史。

- 聊天入口在 turn/start 上使用 additionalContext，标注为不可信参考资料，保留本进程已观察到的其他来源。下一轮无关问题会清除本次添加的来源。跨进程恢复时无法还原未随请求提供的其他来源，尚不适合扩展到日常对话。
- Worker 的首轮提交可能早于派发确认。实验使用 UserPromptSubmit 回调，单次检查绑定，尚未授权时直接放行原始问题，不检索。scripts/prepare-recall 只对当前安装版本在临时目录中核对 Codex 返回的命令标识和信任状态，生成该版本的进程参数。不得在已有自定义 Hook 配置的目录里直接推广。当前安装的参数文件需要显式启用试点才会使用。
- make integration 包含模拟 Worker 首轮授权延迟测试。python3 tests/recall-live.py 使用已安装试点的第二个 QA 会话 ID、真实 1934 服务、临时 Codex 和回环模型，验证无关问题、两个合成项目和撤销三种情况。两种测试均不派发真实 Worker。

2026-12-23 本机回环模型观测到 0、2、0 个代号，原有对照上下文保留。真实 Orca 第一次盲测中 QA 聊天两个代号均命中，Worker 两个均未知。第二次改用 Worker Hook 后，派发关系、身份和进程参数匹配，但双方均未报告本轮召回。未确认是派发时序、查询失败、上下文去重还是其他宿主行为。验收未通过，已清空试点开关。下一次验证应先增加仅包含阶段、耗时、状态码和命中数的诊断，不记录原始输入、返回文本或凭据。

### P19.1 单次诊断

仅在 enabled、recallDiagnostics 均为 true，且 recallPilotRoots 只含一个与启动时匹配的根聊天时记录。默认关闭。安装前缀下 recall-trace.jsonl 只追加进程号、是否为 Hook、阶段、数值和相对毫秒，权限 0600，达到 256 KiB 后停止追加。撤销不会删除已有记录。emit 表示召回助手已组装结果，不能证明模型收到。

P19-C 使用一条 QA 指令和一个新 Worker。Bot 在 133 ms 确认绑定，两次 find 均返回 200，各提取一个唯一代号，710 ms 再次确认绑定并组装两项结果。Bot 回报两项未知。Worker Hook 匹配两个项目，从 191 到 3544 ms 连续十次观察到 pending，未发起检索。另行观察到 Worker 最终 ready、派发 dispatched、身份匹配。Worker 回报两项未知。试点及诊断已关闭，验收未通过。

下一步用同一线程重复上下文的回环测试检查 Bot 转发与去重。Worker 先核对 Orca 的就绪条件是否依赖首轮 Hook 返回，保留绑定前禁止检索的约束。

### P19.2 同一聊天的重复召回

运行 python3 tests/recall-live.py --mock-bot。使用临时 HOME、模拟检索和本地模型端点，按上一条助手消息分隔历史与本轮。改动前，相同的两条资料第二次仅出现在历史中。适配器现在为每次命中的不可信资料添加 UTC 检索时间。连续六轮（两项、重复两项、无关、一项、两项、关闭）新增代号数为 2、2、0、1、2、0。固定不变的对照资料只新增一次。

关闭只阻止新增，先前资料仍可随聊天历史发给模型。需要隔离历史时请关闭召回并新建聊天。反复命中会增加上下文用量。此测试只证明请求中的位置，不能证明真实模型如何采用资料，也不能单独解释 P19-C。未部署本次变更。

### P19.3 Worker 首轮时序

Orca 的 dispatchCodexTurn 收到 turn/start 回复后返回 admitted，resolveHandover 对 admitted 不结算，实时 userMessage 事件用于关联回显。原模拟测试在 RPC 回复后固定延时就设置 ready，早于实际回显。

使用临时 Codex 和本地模拟模型复现。旧实现先收到 turn/started、hook/started，约 3.45 秒后依次收到 hook/completed、item/started（userMessage）。在 UserPromptSubmit 内等待依赖回显的确认会阻塞该回显。试验中 PreModelRequest 的 additionalContext 没有进入首个请求，未采用。

现用 python3 tests/recall-live.py --mock-worker 以实际 userMessage 事件触发模拟确认。首轮 pending 只检查一次，不读记忆，不自动重发任务。同一线程绑定后的下一轮命中两项。另测已绑定的新线程首轮可召回，撤销后不新增。保留检索前后身份核对。

限制：尚未确认派发的新 Worker 首轮无法通过当前 Hook 自动获得资料。若任务必须首轮使用记忆且允许工具调用，可在派发确认后由 Worker 显式调用只读 find。禁止调用工具的盲测不能采用该方式。未部署或派发真实任务。

### P19.4 首轮显式只读检索

只在任务允许检索时使用 [合成任务示例](worker-find-task.md)。不要附加到所有 Worker 的默认提示，也不要用于禁止调用工具的盲测。无需开启自动召回。查询范围和次数是任务约定，适配器仍按现有身份及工具权限控制访问。

make integration 增加两种场景，均使用临时 Codex app-server、本地模拟模型及模拟 MCP 后端。模拟模型按脚本经 functions.exec 请求两次 find。一次 turn/start 包括首次模型请求、工具执行和携带结果的后续模型请求。

- --mock-find 在 userMessage 回显后模拟确认派发，校验两次查询的参数以及结果在本轮返回。没有调用自动召回检索。
- --mock-find-pending 始终不确认，脚本同样尝试调用工具，后端请求为零，模型没有收到代号。
- --mock-worker 的首轮任务禁止工具，脚本不调用，未产生 MCP 检索。此用例不证明模型一定遵循自然语言约束。

这些结果验证传递与权限，尚未验证真实模型的工具选择或真实派发延迟。调用过早可能被拒绝。拒绝时报告未知，禁止放宽绑定条件。

### P19.5 真实 Worker 首轮只读验收

QA 非主聊天收到一条指令，直接派发一个全新本机 Codex 结构化 Worker。使用 P19.4 合成任务，额外明确 read_content=true 并要求报告次数。未提供代号，未重试。自动召回、诊断及记忆写入试点关闭。未重启进程或更改部署。

观察到 starting/pending 转为 ready/dispatched，直属派发、qa-bot 身份、适配器和独立 Codex 目录均匹配，启动参数未加载召回 Hook。Worker 报告蓝杉、赤松各调用一次 find。检查该 Worker 本轮记录，工具返回的两个代号分别与最终回答一致，未见记忆写入调用。QA 聊天回报两项成功。未在此记录代号。

本轮验证的是明确要求使用 find 时的真实首轮检索能力。未验证无提示时模型会主动查询，也未验证待绑定首轮自动注入。查询范围、次数仍为任务约定。

## P20 按需检索说明

Codex 的 MCP 服务初始化时可返回静态 instructions，提醒模型在缺少已有项目事实时考虑 find，普通计算、已有充分材料或明确禁止检索时跳过。说明不含任何记忆，不主动访问 OpenViking，不会赋予额外权限。实际调用继续检查派发、身份和现有工具权限。仅覆盖 QA Codex 入口。OMP、其他身份和未选中的会话保持原行为。

### P21 范围与关闭

- 安装前缀的 policy.json 新增 memoryGuidanceRoots，默认空数组。使用已在 allowedRootSessions 中且未停用的 QA 根聊天 UUID。保持 recallPilotRoots 为空即可单独测试此功能。
- memoryGuidanceWorkersOnly 默认 false，允许选中聊天的 Bot 和直属 Worker 接收说明。设为 true 可只对这些聊天的新直属 Worker 提供说明。不可用于全局启用。
- 修改前备份原配置，运行 scripts/doctor --prefix 指定目录检查配置，新建的 MCP 连接才会读取说明。清空 memoryGuidanceRoots 停止向新连接提供说明。已进入模型上下文的内容可能留在历史里。
- 要完全停用适配器访问，将聊天加入 disabledSessions 并从 memoryGuidanceRoots 等试点列表移除。只清空说明不会禁用工具。工具选择、次数、查询范围属于模型使用建议，不能代替授权或硬性配额。

### P22 真实验收与 P23 回滚

临时安装后仅在非主 QA 聊天启用 Worker 说明，关闭自动召回、诊断和写入试点。一次指令派发一个真实新 Worker，未给工具名及答案，明确允许两项合成资料各最多一次只读检索。启动版本、独立配置目录、QA 身份和直属派发均已核对。Worker 直接计算 37 × 19 得 703，另用 find 查询两个项目，报告各一次。逐项核对返回资料与答案，两项匹配，未发现记忆写入。

已恢复原 policy.json 字节内容和 current、previous 两个版本指针，原版 doctor 通过。未重启聊天或修改 Orca。临时版本留在 releases，未作为当前版本。真实结果限此次混合任务，不能证明模型在完全没有检索提示时的行为，或说明本身带来的增益。

后续先验证新 Bot 的普通任务、明确禁止检索和无检索提示三种情形，再决定是否常驻启用。写入、自动采集、跨身份扩展单独评估。

## P24–P25 Bot 验收与启用条件

memoryGuidanceBotsOnly 为 true 时，仅对入选 QA Bot 的 MCP 初始化返回说明，不向直属 Worker 发送说明。它与 memoryGuidanceWorkersOnly 互斥，二者默认均为 false。该开关只控制说明，原来的工具授权仍独立生效。

make integration 中的 --mock-bot-policy 在临时 HOME 运行三轮。关闭自动召回，模拟模型在计算题与禁止工具题不调用工具，第三题执行两次 find 并收到两个结果。该脚本只检验工具及说明传递。真实验收应使用没有代号历史的全新 QA 聊天，核对每轮实际工具记录。计算正确且无查询、禁止检索时无调用且回答未知、自然提问时主动检索且两项均与返回资料一致，三项通过后才可为该聊天保留说明。

## P26 单条 QA 合成记录

scripts/qa-memory-probe.mjs 为独立运维脚本，不随适配器安装。每次显式执行都会在 1934 QA 私有目录留下一个新的随机命名文件，不应自动重跑。只接受固定合成内容。运行时先确认文件不存在，创建后读取 timestamp_version 并核对内容，再带版本条件替换同一条并读回。一次真实验证已创建一条记录并更新一次。此路径直接测试内容 API，未向 Agent 开放通用写入，也未验证语义索引刷新。

## P27–P28 隔离采集与共享

lab/synthetic-memory.mjs 仅在内存中演练策略，未安装到客户端。身份由测试夹具提供。只有已启用根聊天的绑定身份能采集完整匹配合成格式的用户消息。多余字段、自由文本和助手输出跳过，重复跳过，冲突拒绝覆盖。记录默认按 Bot 隔离，所有者 Bot 可以对指定另一 Bot 及其绑定 Worker 共享单条记录并撤销。测试不改变真实 ACL。make hooks 在模拟配置打开采集时观察到上游提交尝试，实际写请求被适配器拦截。真实自动采集和跨 Bot 共享保持关闭。

## P29 OMP 隔离回归

make integration 使用本机 OMP、临时配置和模拟身份及后端，并发探测 openviking_read 和 openviking_find。待确认及状态不一致时均拒绝，绑定后两项成功，更换父身份后均拒绝，恢复原身份也不会让已撤销的连接重新获得权限。make hooks 验证 OMP 会话、上下文、压缩和关闭事件。结果仅覆盖隔离环境，未修改日常 OMP 配置。

### P24 真实 Bot 盲测与回滚

P24-QA 在发送前无问答记录，使用独立 Codex 目录，收到 MCP 使用说明。计算题答 731，禁止检索题答未知，均未调用工具。第三题回答两项代号，同样没有工具调用。核对首轮模型输入，Orca 为同一 Bot 附加了过去 48 小时其他活跃聊天的摘要，其中含两项完全匹配的代号。可对照 Orca 的 src/main/bots/bot-recent-chats.ts。空白聊天和独立 Codex 目录无法保证没有宿主提供的上下文。

第三项无法证明自主检索，P25 未启用。已恢复原策略、current 和 previous，doctor 通过。未重启或删除聊天。下次应选择从未出现在该 Bot 其他聊天里的新合成事实，在已授权的受控环境中单独写入。确认问题前的输入不含答案，并要求检索回包和回答逐项匹配。不要通过修改 Orca 或清除用户历史来实现盲测。

### P24.1 新事实盲测与 P25 常驻

通过 1934 内容接口在 QA 私有目录新建一条随机合成事实，未更新或删除。读回确认，按项目名检索排名第一。对 P24-QA 只发送一次问题，不指定工具或资料来源。检查该聊天的 Codex 记录，提问及此前的输入均未出现此代号。Bot 选择 openviking_memory 的 find，代号首次出现在工具返回中，最终答复与原文匹配。结合 P24 计算与禁止检索两项，验收通过。该事实已进入历史，不能用于下一次盲测。

本机常驻版本 v-q0k7ik9d，仅将 P24-QA 加入原允许列表，memoryGuidanceRoots 只选中该聊天，memoryGuidanceBotsOnly 为 true。其他原有试点保留。此开关只限制使用说明，原身份规则允许直属 Worker 按权限发现工具。自动召回、诊断和写入试点仍关闭。运行进程变化后已复核新版入口、QA 身份和独立 Codex 目录，doctor 通过。

原策略与版本信息保存在安装前缀下权限 0600 的 before-p25-v-q0k7ik9d.json。回滚前核对当前策略与备份 pilot，检查 current 和 previous 是否仍为本次新旧版本。若没有后续变更，可用 original 字段中的原始文本原子恢复 policy.json，再执行 scripts/rollback 和 scripts/doctor。只回滚版本不会还原策略。切换独立目录前注意历史聊天恢复问题。

## Native 真实 QA 验收（基线 ca566fc）

使用独立安装、临时 CODEX_HOME、P24-QA 已授权的真实身份和 1934 QA 库。临时副本仅将 Hook 状态与待重放目录迁到本次临时目录，避免重放既有会话。模型端点为本地模拟服务。没有向 Orca 聊天发消息，没有启动 Worker，没有切换常驻版本。

| 验收项 | 实测结果 |
|---|---|
| 工具发现 | 代理和 Codex 清单一致，28 项。七个 Hook 处理命令均显示 trusted。 |
| 主动调用 | health 成功。write 创建一个随机路径下的合成记录，read 读回，edit 精确替换一次，read 再次核对。限定记忆目录的 find 命中新值且未返回旧值。 |
| 自动采集与提交 | 一次合成对话，服务端 total_message_count 为 2，commit_count 为 1，pending_tokens 为 0。上下文中确认合成问题和模拟答复均存在。未据此认定已提取长期事实。 |
| 自动召回 | Hook 生成了资料块，并确认进入 Codex 的 developer 上下文。目标合成记录未出现在该块中，模型请求也未包含新值。目标命中验收未通过。 |

对照检查用同一问题调用 find 时目标排第一。使用原版 buildContextSearchBody 对应的 search，mode=context、purpose=coding，携带本次会话或无会话均未返回该条。缩短查询、降低阈值、增大候选配额仍未命中，附加 target_uri 的 context 请求返回 400。以上仅证明该合成文件在两种检索路径下有差异，具体筛选原因待查。没有修改上游召回策略。

本次留下一个合成文件及一个合成会话。没有执行遗忘、ACL 更改、凭据管理、MCP 挂载等操作。能发现工具不代表已经实测或获准执行。线上仍为只读版本。

### Native 召回范围对照（OpenViking 0.5.9）

本机服务使用 .openviking-venv 中的 0.5.9。用现有合成数据只读复测，可从仓库根目录执行 `node tests/qa-context-live.mjs --existing-native-fixture`。该脚本直连本机 1934 的 QA 身份，要求原有验收文件仍存在，不创建会话、不回放消息、不输出代号。它使用上游 recallDetailsForPrompt（无会话、无 peer），只验证服务检索和插件生成的资料块，不覆盖真实聊天的跨轮去重。

| 既有记录 | 检索方式 | 结果 |
|---|---|---|
| 云栎九号，write 创建于 memories/ 根目录 | find | 第 1 名，含新代号 |
| 同一文件，同一问题 | search context，purpose=coding 或 chat | 均未进入候选结果 |
| 同一文件，同一问题 | search context，省略 purpose 和 quotas | 第 1 名，渲染摘要含新代号 |
| 蓝杉、赤松，P17 remember 后位于 memories/entities/ | 原版 coding 召回 | 两条各自的 URI 和代号均命中，代号进入插件生成的资料块 |

原因见上游 `lib/recall-core.mjs` 的 buildContextSearchBody 及本机服务 `retrieve/context_assembler/params.py` 的 normalize_quotas 和 gather.py 的 category_targets。coding 和 chat 都按类别选取候选，记忆目录为 events、entities、preferences、experiences。另有资源和技能类别。直接放在 memories/ 根目录的文件不在这四个记忆子目录中。扩大每类配额不能改变目录范围。无 purpose 且无 quotas 时才使用平铺检索。

验收时区分两件事。write/edit 的结果用 read/find 验证。长期事实优先走原生 remember 或会话提取，再检查实际分类与召回。不要依赖任意文件写入后必然自动出现，也不要在适配器里增加隐式补查。现有根目录记录未移动，常驻版本未切换。

### Native 跨会话记忆闭环验收

在 1934 QA 服务上运行两个独立的真实 Codex 客户端进程，每次使用新线程、独立 CODEX_HOME、临时安装和独立 Hook 状态。使用原版自动采集与召回、本地模拟模型。没有通过 write、remember 或 edit 补写，也没有向真实 Orca 聊天发送消息。

第一轮明确要求记住随机项目的长期发布代号。输入带有代号，召回块中没有它。服务端记录两条消息、一次提交。提交初期提取数为零，稍后变为一条，限定 QA 私有目录的只读检索确认代号归入 entities。第二轮只提项目名和问题。随机代号未出现在用户消息中，同时出现在 Hook 召回块和本地模型收到的请求里。第二轮也有两条消息和一次提交。

结论限于一条明确陈述的合成项目事实，验证到模型输入为止。模拟模型固定回复，未测试真实模型采纳率。第二轮没有等待新事实提取。测试后修正了延迟到达的任务回执读取逻辑，使用离线模拟验证，未再创建会话。

复测命令为 `python3 tests/qa-roundtrip-live.py --two-live-qa-sessions`。每次会在 QA 库留下两个新会话及可能提取的长期记忆，仅在获准时单独运行。默认测试不调用本脚本。常驻只读版本不受影响。

### Codex 首次关闭与提交

运行 `python3 tests/native.py --end-only` 可在临时目录用本地模拟模型和服务检查首次关闭。完整的 `python3 tests/native.py` 也包含此项。测试只启动一个新线程，校验同一线程一次批量采集、一次提交，无压缩、恢复或第二轮输入。

在 Codex 0.178.0 的隔离测试中，收到 `thread/unsubscribe` 成功响应后保持 app-server 运行 15 秒仍未观察到提交。正常关闭该测试进程的标准输入后观察到 SessionEnd。Stop 和 SessionEnd 可在后台执行。独占测试进程应先确认采集状态已落盘，再正常退出并保持临时目录可用，直到收到提交结果。跨会话盲问还需等待提取和索引完成。

不要为触发提交而结束共享的 Orca 进程。常驻 Bot 的提交时间需结合服务端自动提交配置和实际会话生命周期验证。

### 常驻 Bot 的空闲提交

2026-12-23 核对本机 1934 进程使用的 `~/.openviking/orca-test/ov.conf`，未配置 `memory.session_auto_commit`。该安装版本默认关闭空闲调度。会话即使携带 1800 秒空闲策略也不会因此触发提交。启用后本地扫描默认间隔 600 秒，实际提交可能晚于空闲阈值。该开关作用于整个服务，启用前需评估其他身份和积压会话。

使用安装了对应版本 OpenViking 的解释器运行 `../.openviking-venv/bin/python tests/idle-commit.py`。测试使用合成会话和模拟时间戳，覆盖本地扫描、空闲开关、无待提交内容、写入阈值及并发去重。已设定原生策略的会话在写入时，待处理 token 数严格大于 100000 可独立触发调度。测试替代了存储和最终 commit_async 调用，不验证真实提取和索引。

### 独立实例验收

运行前需在仓库相邻目录准备 `.openviking-venv/bin/openviking-server`，并确保 PATH 可找到 Codex 和 Node。两个模式都使用临时存储、随机回环端口、临时服务密钥、模拟 Orca 身份、真实 Codex app-server 与本地模拟 Codex 模型。测试不通过 Orca 发送消息，不修改常驻配置。

- `python3 tests/idle-instance.py` 只检查启动、采集和 300 秒策略下发。此模式没有可用的提取或向量模型，不能据此判断记忆召回。
- `python3 tests/idle-instance.py --live-models` 仅在获准后运行。复用本机 `~/.openviking/orca-test/ov.conf` 中的 embedding 和 vlm 配置，会产生模型调用。临时服务开启空闲调度，每 3 秒扫描，插件在测试副本中指定最短空闲时间 300 秒。只读轮询源会话，不主动提交、不压缩、不取消订阅。观察到一次提交和非零提取数后，检查原线程仍加载，再在同一进程的新线程中盲问。验收要求随机代号出现在第二次模型请求中，且不在第二次用户输入中。此检查不判断真实语言模型能否答对。

2026-12-23 独立实例实测通过。首轮完成后第 1 秒观察到 2 条消息和 300 秒策略，第 300 秒提交数仍为 0，第 305 秒观察到 1 次提交，第 340 秒观察到 1 条提取记忆。首线程仍在已加载列表中。第二个独立线程的模型输入包含随机代号，用户输入中没有代号。以上为轮询观测时间，不能推断常驻服务的提交时延。

### 1934 调度影响评估

在仓库目录运行 `../.openviking-venv/bin/python scripts/idle-impact.py`。脚本读取本地存储的会话元数据，按身份、空闲阈值、待提交状态、是否达到空闲条件汇总，不输出会话标识或聊天内容。结果是扫描时的快照。调度器仍会在提交前复核会话状态及并发任务。

`unset` 表示没有持久化策略，开启调度不会追溯赋予这些旧会话默认策略。若启用服务级开关，未指定策略的新会话在当前版本默认获得 86400 秒空闲阈值、150000 个待处理 token 和 100 条消息的写入阈值。原生插件成功下发会话策略后，以该策略为准。扫描频率与空闲阈值独立。

2026-12-23 11:19（上海时间）已在 1934 的 `ov.conf` 中开启 `memory.session_auto_commit.enabled`，设置 `check_interval_seconds` 为 60，重启用户服务 `openviking-orca-2560.service`。调度器启动日志确认 60 秒，健康检查 HTTP 200。前后均为 QA 5 个 1800 秒策略、QA 6 个和全栈 4 个未设置策略，全部无积压。未改插件。该用户服务是 transient 单元，配置文件持久化，主机重启后的服务自启动未验证。

若需恢复原配置，仅移除本次新增的 `memory.session_auto_commit` 配置块，保留其他配置并重启同一服务。已提交记忆及已写入的会话策略不会随开关关闭而撤销。

### Bot 与 Worker 双向验收

- `python3 tests/idle-instance.py --worker-roundtrip` 使用临时实例检查 Bot 和直接派发的 Worker 各自绑定 QA 身份、加载钩子并采集一轮消息，不验证提取。
- 经授权后加 `--live-models` 运行双向验收，使用两个随机合成项目和四个独立 Codex 进程。每个进程有独立的 HOME、CODEX_HOME、钩子状态及派发快照。源进程正常结束后等待一次原生提交和非零提取数，再用另一角色盲问。必须同时在接收方 recallBlock 和模型输入中看到代号，且用户输入不含代号。

模拟派发状态为 dispatched 和 ready，保留到后台 SessionEnd 处理完成。该测试不覆盖真实 Orca 派发就绪前的首轮、退出时派发记录失效或真实模型的回答。独立实例的测试不会改变常驻 Worker 的启动路由。

2026-12-23 隔离验收通过。Bot → Worker、Worker → Bot 两个方向均确认源端提交和提取，接收端钩子及模拟模型请求命中对应的随机代号，盲问未携带代号。共四个不同的 Codex 线程。

### P24-QA 真实 Worker 单次灰度

2026-12-23 在旧版临时副本的启动计划通过身份解析后调用 `scripts/worker_trial.py` 中的 route。仅临时副本接入，普通安装不启用。外层限定结构化 Codex Worker，内层限制 QA 父聊天、角色、身份、派发状态、有效期和一次性占用。新版启动器独立复核身份。匹配首个派发后恢复旧入口。

一次真实派发由 pending 进入 dispatched/ready，核对到直接父聊天、派发、qa-bot、共享 Codex 目录和新版进程参数匹配。Worker 报告 mcp__openviking_memory 有 28 个工具，包含 remember、forget、write 和 edit，health 成功。未要求调用记忆读写。离开活动列表后，使用相同身份上下文重新运行绑定检查返回 off；此时进程仍在，不能由此推断进程已退出或末轮已成功提交。后续应区分 Worker 生命周期结束和派发授权撤销，避免为补交而延长访问权限。

### Worker 结束与撤销

新版 Codex Worker 在启动时单独设置 `OPENVIKING_WRITE_PATH_ASYNC=false`，使原生 Stop 在本轮完成前等待采集及必要的会话策略更新。Bot、OMP 和旧版入口未改变。该设置会增加 Worker 结束一轮时的等待时间。SessionEnd 仍按上游规则独立执行并重新校验身份。若派发已撤销，插件拒绝访问，服务端按已保存的空闲策略处理已收到的消息。此路径要求服务器开启空闲调度。若撤销早于 Stop 或网络请求失败，不能保证最后一轮入库。

- `python3 tests/native.py --worker-end` 在真实 Codex 客户端的 turn/completed 时撤销模拟派发，检查此时已有一次批量采集和一次 1800 秒策略更新，并确认 SessionEnd 已返回且没有额外提交。
- `python3 tests/idle-instance.py --worker-roundtrip` 不带付费模型参数时，Worker 在本轮完成时立即失去派发身份。检查临时实例在 Worker 关闭后仍保留两条消息及 300 秒测试策略。此项不验证提取，付费双向模式仍测试派发有效时正常关闭的路径。

本次只验证源码和临时安装，未切换常驻版本。

### 真实 Worker 修复版双向灰度

2026-12-23 仅对 P24-QA 的一个直接派发使用临时修复版，匹配后恢复原入口。进程确认同步 Stop 生效，Worker 空闲阈值 300 秒。源 Bot 使用同身份独立 Codex 会话，2 条消息、1 次提交、1 条实体记忆，检索可命中对应随机代号。新 Worker 启动时为 pending，首轮未获得召回块，答案为未知。Worker 全程未调用工具，独立生成另一合成代号，服务端收到 3 条消息。父聊天会话元数据累计 66 条，不能将其视为只有本轮合成指令的新会话。后续宜优先使用全新且无历史的测试聊天，并检查 Orca 注入的上下文范围。

`python3 tests/native.py --worker-pending --worker-end` 对照两种启动状态。模拟 Orca 收到 userMessage 后才切换为 ready，验证未就绪时没有后端访问、首轮缺少召回，确认就绪后 Stop 完成采集并设置策略，随后撤销派发不允许晚到的提交。已就绪场景仍可首轮召回。不要在 UserPromptSubmit 中阻塞等待依赖该事件完成的回显。

反向验收通过。Worker 会话 last_auto_commit_at 已设置，3 条消息、1 次自动提交、1 条实体记忆，合成项目索引命中。第二个独立 P24-QA 身份 Bot 会话未在用户输入中携带代号，原生 recallBlock 命中、回答正确、没有主动工具调用。Worker 在验收结束时仍由 Orca 标记为 active/ready，故本次证明在线空闲提交，不证明真实撤销后的提取。临时安装已禁用，按该进程身份复核为 off。常驻入口已恢复，1934 保留 60 秒扫描，Bot 保留 1800 秒策略。未将临时 Worker 版本设为常驻。

### 原生版身份与任务送达分离（源码变更）

本节取代前面灰度记录中关于 pending 必然禁止访问的结论。原生版直接 Worker 的身份由当前活动终端、唯一会话、任务和派发记录、受派人、唯一且未关闭的直属父聊天、允许列表和禁用列表共同确认。身份核实后返回 bound，delivery 单独记录 pending 或 dispatched。只有 pending/starting 与 dispatched/ready 两种有效组合可以通过；身份不全、状态冲突、已撤销或查询失败均拒绝访问。旧只读试点保留确认送达后才访问的兼容策略。

启动器把父聊天 ID 传给钩子和 MCP 进程，逐次核对它与派发 ID、用户映射是否一致。此变更对原生工具统一生效，包括服务端授权的写操作。pending 本身从不授予权限。正式切换时应整套更新启动器及插件，避免混用旧启动器和新绑定检查。

运行 `python3 tests/native.py --worker-pending --worker-end` 可复测两种时序。模拟派发在真实 Codex 的 userMessage 回显后才确认。已核实身份的首轮须在回显前完成检索并将结果送入模拟模型。撤销后不允许新提交。此测试不触及实际 1934 数据库或派发真实任务。

### 身份与送达分离后的真实首轮验收

2026-12-23 在 P24-QA 临时路由下，仅派发一个新的真实 Codex Worker，使用之前已提取的合成实体记忆。派发时为 pending，SessionStart 和 UserPromptSubmit 的身份检查均返回 bound、delivery 为 pending；Stop 时为 bound、dispatched。Worker 用户输入不含代号，插件 recallBlock 和 developer 上下文均命中，首轮回答正确，未调用工具。父聊天确认完成。未重试。

服务端观察到 Worker 采集 3 条消息，空闲策略 1800 秒，检查时提交数为 0，本次不验证后续提取。匹配后恢复原路由，结束后禁用临时策略。Orca 仍显示 Worker active/ready，按该进程身份重新检查返回 off。1934 健康检查 HTTP 200。常驻 Worker 尚未切换新版。
