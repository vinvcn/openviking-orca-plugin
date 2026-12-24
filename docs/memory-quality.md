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
2. 每个本机自然日最多登记一轮，仍为每天 13 点 15 分。当天已有旧版本记录也不重跑。按已登记轮次轮换 Codex 写入 → OMP 读取、OMP 写入 → Codex 读取。每两轮切换场景，8 轮覆盖发布代号、架构决策编号、首选模板编号、单轮更正声明。使用临时 QA 身份和模拟派发，真实 Codex Hook、OMP ACP、独立 OpenViking 及已配置的向量与提取模型。另有无模型费用的 OMP 末轮回归。
3. 每轮验证两条消息采集、300 秒空闲自动提交、长期记忆内容、另一宿主新会话的完整编号注入及盲答。客户端交互使用本机模拟回复。盲答由独立推理请求读取新会话实际注入的编号附近片段，只传问题和片段，要求答案与标准编号完全相同。不能代表真实 Bot 最终答复。更正场景只验证同一条消息内的新旧说明，不代表跨会话更新旧记忆。
4. 第一层检查完整编号、项目共现、否定与冲突。第二层请求语义评审，检查归属、属性、否定、时效与矛盾。只有规则通过且评审返回 PASS 才算提取成功。FAIL、UNSURE、ERROR、MISSING 分别表示不支持、无法确定、评审异常和无记忆。编号精确率的分母为提取到的不同 QA- 编号总数。中断与缺失证据按未通过计入完整率。全链路要求全部阶段通过且执行成功。
5. 评审默认复用现有 vlm 的 OpenAI 兼容端点，使用独立请求。若需不同模型，可在私有目录 ~/.openviking/orca-monitoring/judge.json 提供 provider、api_base、model、api_key，provider 为 openai，使用 HTTPS 或本机回环，文件权限 0600。评审和盲答每轮各至多增加一次推理请求。调用失败不会自动重试。
6. 看板统计近 30 天趋势和固定 90 轮的合成提取结果。版本 cross-v2 单独累计，旧记录保留。统计推断要求样本独立、分布和配置稳定，混合场景结果无法证明单个 Bot 或真实业务达到 95%。变更模型或测试分布时更新 SCENARIO 后重新安装。

## 人工抽检

仅在私有目录 ~/.openviking/orca-monitoring/samples 保留最近 90 天合成标准和候选记忆摘录，每轮最多 6 份、每份前 4000 字符。建议每周随机复核通过的样本，并检查所有评审存疑或失败的样本。材料不足时选 UNSURE。按下列命令替换日期和结论，人工复核列独立显示，不覆盖自动分数。

```sh
python3 ~/.openviking/orca-monitoring/current/monitoring/monitor.py audit --day YYYY-MM-DD --verdict PASS
```

## Bot 回滚

上线时在独立备份目录保留两份原始策略和对应的 current 链接目标。若需撤回，先确认现有 previous 仍对应备份的 .link 目标。分别还原两个前缀的 policy.json，再使用 scripts/rollback --prefix 指向对应前缀并执行 scripts/doctor。后续升级过的环境应重新核对版本。保留既有用户及记忆，停用新项目扩展前先让相关 Worker 结束。观测定时器独立管理。
