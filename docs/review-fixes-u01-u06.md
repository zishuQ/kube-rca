# U01–U06 修复与本地合并验收

基准提交：`38f874501e022ac33a97289dc19a837efc95e85d`。

这份补丁直接修改实现，包含回归测试；无需本地 Agent 再按审查报告重写修复。补丁是基于上述提交的增量，不要再次应用上一轮 T01–T10 补丁。

## 已实现的修复

| 编号 | 实现 | 回归覆盖 |
|---|---|---|
| U01 | 脱敏解析前统一 LF/CRLF/CR；逐行识别反引号/波浪线围栏，支持不同缩进、更长闭合符和未闭合至 EOF | 三种换行、三种围栏情况；原文/附件入口及持久化、检索参数不含占位秘密；幂等 |
| U02 | 用户 question 保持独立；分类材料进入附件；内部快照独立于外部输入限额，并在保存前验证 | 22,006 和 2,000,000 字符原文；启发式/分类超时回退；恢复不重新分类；脱敏导致字符串变长 |
| U03 | 恢复前查真实检查点；没有检查点就从保存的首次输入启动，有检查点才续跑 | 无检查点恢复、节点中断后恢复、完成后恢复不重放；入口预算耗尽后的服务级恢复；完整 Deep 图编排 |
| U04 | 先选择当前或历史的一条终止记录，再从该记录取 reason 和 exitCode | 当前/历史 OOM 与正常终止互换；running/waiting 回退；字段缺失不交叉拼接 |
| U05 | 内部附件保留独立边界，优先原文分类块；不同附件种类交替取证；同附件故障片段优先；省略时明确报告 | 10 条附件加新原文；第 21 个文档的故障；200 文档上限；混合附件；省略数量及回答警告 |
| U06 | 首次提交与重处理共用结果分类；未知重处理不能被旧 track 对账成可重试失败；状态轮询使用事务、状态/track 条件和租约保护 | ReadError、ReadTimeout、协议错误、解析错误均不重复提交；明确连接前失败可重试；旧 track 失败/处理中仍保留 unknown |

U05 保留 20 个 incident 候选的预算，没有宣称把所有原文全部送入模型。候选 metadata 的 `incident_selection` 记录总片段数、选中数、省略数和来源；Fast、Deep 使用的正常/降级回答都会带 `INCIDENT_EVIDENCE_TRUNCATED` 警告，并标记 `degraded`。计数范围是 normalizer 产出的片段，不等于原始日志行数。

内部 `PreparedIncidentArtifacts` 可以超过公开接口每类 10 条的限制，使 10 条显式附件加分类结果无需拼成一个超大文档。公开 `DiagnosisRequest` 和 `IncidentArtifacts` 的限制不放宽。此前 T06 用例相应改为验证“公开输入 10 条、内部保留 11 条”。

## 交给本地 Agent 的执行要求

1. 检查当前分支和工作区，保留全部已有本地修改。必要时创建独立 worktree；不要使用 `reset --hard` 或覆盖目录。
2. 确认项目包含基准提交，检查本补丁是否已经合入。先读本文件，再检查和应用补丁。
3. 若补丁与本地后续修改冲突，按功能语义合并冲突处；保留本地新增功能和测试，不要用补丁整份替换最新文件。
4. 运行下面的验收命令；真实服务测试缺少环境时必须明确记为未执行。
5. 检查运行配置的 graph_version，按下一节完成升级。通过后输出变更摘要、测试结果和剩余真实环境验收项。

假设补丁放在仓库外，且工作区已整理妥当：

```bash
git switch -c fix/review-u01-u06
git apply --check /absolute/path/kube-rca-u01-u06.patch
git apply /absolute/path/kube-rca-u01-u06.patch
git diff --check
```

若需要保留补丁中的提交信息，可在干净的集成分支使用 `git am --3way /absolute/path/kube-rca-u01-u06.patch`，与 `git apply` 二选一。应用失败时先检查差异，不要强行删除本地内容。

## 升级与兼容性

- **没有新增数据库迁移。** 仍要求上一轮的 `0004_recovery_snapshots` 已完成；可用项目现有迁移方式执行 `alembic upgrade head` 并检查当前版本。
- 默认与示例配置的 `agentic_rag.graph_version` 更新为 **`deep-v4`**。实际配置若显式设置了旧版本，需要同步更新为新值；若团队使用自定义版本，采用一个不同于旧部署的新值。
- 脱敏策略更新为 **`redaction-policy-v5`**。输入哈希和证据选择语义已变化，因此旧部署的未完成诊断应重新提交。不要改旧 agent_runs 的 graph_version 或 input_hash 强行恢复，也不要跳过校验。历史已完成结果不因补丁被删除。
- LangGraph 的 `checkpoint_ns` 使用根图的空命名空间；业务 graph_version 仍由 agent_runs 校验。不要把业务版本号当成 LangGraph 子图名。
- 上线时完成旧任务或停止旧 worker 后再切换新版本，避免同一批运行由两版服务交替处理。
- **未知重处理可能需要人工对账。** LightRAG 的旧 track 本身不能证明某一次重处理请求是否被接受；网络结果未知且远端仍失败时，补丁保留 unknown，不会盲目重发。远端全部完成后轮询可转 completed。必须确认未接受/未排队后才能由运维决定再次触发，不能仅凭旧失败计数自动重试。这是避免重复执行所需的明确行为，不是“已经获得远端 exactly-once 保证”。

## 验收命令

在项目已安装开发依赖的 Python 环境中：

```bash
pytest -q -ra
ruff check src tests
mypy
git diff --check
```

重点测试文件：

- `tests/unit/test_review_u_fixes.py`：38 个新增回归用例。
- `tests/integration/test_deep_agentic_loop.py`：增加无检查点恢复参数场景，实际运行完整 Deep 图，外部检索和模型用替身。
- `tests/integration/test_recovery_guards.py`：新增两个 PostgreSQL 门槛，验证状态查询不能覆盖提交租约，以及未知重处理只在确定完成后收敛。

本次离线全量验收为 **204 passed、16 skipped、1 warning**，较基准增加 **39 个通过用例、2 个待真实 PostgreSQL 环境运行的用例**。Ruff 通过；Mypy 为 **90 个源文件无错误**。warning 是依赖的 Click 弃用提示，不是测试失败。

这些测试包含真实 LangGraph/InMemorySaver 和真实业务方法；没有将数据库替身当成 PostgreSQL 并发验收，也没有将 LightRAG 替身当成远端联调。16 个 skip 对应缺少 PostgreSQL / LightRAG 等运行变量。

本地配置专用测试环境后，至少运行：

```bash
pytest -q -ra tests/integration/test_recovery_guards.py
pytest -q -ra tests/integration/test_postgres_runtime.py
pytest -q -ra tests/integration/test_lightrag_live_runtime.py
pytest -q -ra tests/integration/test_application_live_runtime.py
```

变量沿用项目现有测试约定：`CLOUD_DIAG_TEST_DATABASE_URL`、`CLOUD_DIAG_TEST_CHECKPOINT_DATABASE_URL`、`LIGHTRAG_TEST_BASE_URL`、`LIGHTRAG_TEST_API_KEY` 等。应使用专用测试数据库与测试工作区；各 live runtime 文件可能要求额外变量，按其 skip 提示配置。

真实环境还需确认：PostgreSQL 检查点跨进程恢复；LightRAG 接收重处理后断开响应时不重复执行；持续轮询与提交 worker 并行时状态不倒退。本交付对已列反例提供代码和回归保障，不声称整个项目从此没有任何 BUG。
