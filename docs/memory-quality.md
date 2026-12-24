# 本机记忆质量观测

## 使用

在代码 Bot 或运维 Bot 新建聊天。Codex 沿用已有 Orca 原生启动入口。既有聊天及其直属 Worker 已按部署时的会话 ID 排除，清空聊天可能沿用原 ID。不会主动回填历史。

需要 OMP 时，在对应的新聊天里明确指定直属 Worker 和路径。可直接使用下列话术，将 <HOME> 替换为用户主目录绝对路径，并填写实际任务。

- 代码 Bot — 请派发一个直属 OMP Worker，使用 `--agent omp --worktree path:<HOME>/.openviking/orca-workers/code-bot`，任务是……
- 运维 Bot — 请派发一个直属 OMP Worker，使用 `--agent omp --worktree path:<HOME>/.openviking/orca-workers/ops-bot`，任务是……

这两个文件夹只提供项目级扩展入口，实际代码库路径要在任务中说明。权限来自 Orca 直属派发记录。普通 OMP 终端或其他项目不会自动加载此入口。不要将密钥或敏感生产日志发到会话中。

## 安装及运维

从仓库执行 `python3 monitoring/install.py`，需要已配置的本机 OpenViking、同级 .openviking-venv、Codex、OMP、Node、patch 和 systemd 用户服务。该命令启用每日模型调用，会产生费用。程序复制到独立的私有目录，旧副本保留。运行仍依赖已有虚拟环境和模型配置。

- 浏览器打开 `~/.openviking/orca-monitoring/index.html`。页面每五分钟刷新，不依赖 Web 服务。检查最近采样时间。
- 文本入口为 `~/.openviking/orca-monitoring/latest.md`。
- 用 `python3 ~/.openviking/orca-monitoring/current/monitoring/monitor.py report` 重新生成报告，并检查采样是否过期。
- 用 `systemctl --user list-timers 'orca-memory-*'` 查询下次运行时间。每日 13 点 15 分执行，用户服务离线时下次启动补跑一次。同一天先登记再执行，失败或中断也不会重跑。不要直接重复执行底层测试。
- 用 `journalctl --user -u orca-memory-scan -u orca-memory-evaluate --since today` 查看本地告警。没有向外部平台推送。
- 停止后续任务可运行 `systemctl --user disable --now orca-memory-scan.timer orca-memory-evaluate.timer`。此操作保留历史数据，已经开始的验收会继续运行。
- 恢复时使用 `systemctl --user enable --now orca-memory-scan.timer orca-memory-evaluate.timer`。

## 口径

1. 每五分钟读取 1934 健康状态和四个身份下 cx-、pi- 会话的 .meta.json。数据库记录分组计数，快照保留 90 天。待提交采用 pending_tokens 或 message_count 大于零。超过最后消息时间加会话 idle_timeout_seconds 再加 180 秒标记为超时，需要复核是否存在保留尾轮。近七天峰值按采样点计算。已有会话的存量包含历史测试，无法察觉从未成功创建的会话。
2. 每天使用一次性 OpenViking 实例、独立存储、模拟身份和真实 Codex Hook。生成随机项目和唯一发布编号，等待 300 秒空闲提交，检查实体文件中项目和编号同时出现且没有冲突编号，再检查不含答案的新线程请求是否注入正确编号。向量及提取调用使用已配置的模型，Codex 回复由本地模拟产生。每轮结束后清理临时目录。另跑不调用真实模型的 OMP 末轮回归，覆盖测试、代码和运维身份。
3. captured、committed、exact、recalled 依次表示采集、自动提交、实体精确匹配、新线程注入。缺失证据按未通过计入完整率。编号精确率只对可识别 QA- 格式的去重编号计算。最近 30 天滚动展示，长期保留每日汇总。每 90 个同场景样本单独评估，假定独立且配置稳定。变更模型、评分规则或场景后应更新 monitoring/monitor.py 的 SCENARIO 再安装，避免合并不可比样本。
4. 该指标只衡量合成编号任务。无法推断真实用户偏好提取、真实 OMP 召回、跨身份隔离或最终自然语言答案的准确率。数据库不保存聊天正文或凭据。

## Bot 回滚

上线时在独立备份目录保留两份原始策略和对应的 current 链接目标。若需撤回，先确认现有 previous 仍对应备份的 .link 目标。分别还原两个前缀的 policy.json，再使用 scripts/rollback --prefix 指向对应前缀并执行 scripts/doctor。后续升级过的环境应重新核对版本。保留既有用户及记忆，停用新项目扩展前先让相关 Worker 结束。观测定时器独立管理。
