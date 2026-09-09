# T01–T10 修复与验收说明

修复基线：`99d6284f096974efd3c0066628866315a9681ace`。
本次代码在独立分支 `codex/fix-review-t01-t10` 开发。

## 行为变化

| 项目 | 实现与回归覆盖 |
|---|---|
| T01 引用支持 | 子串不能自动证明支持关系。完整引文可复述；删除条件、否定、范围限制的Claim保守降级。 |
| T02 脱敏 | 独立处理Markdown围栏、字符串内JSON和更深的嵌入JSON；保留JSON数组形状及引号。递归深度、遍历工作量和循环引用均有限制。 |
| T03 事实身份 | 不同Pod/namespace不再因缺UID而合并；同一资源合并检查值冲突，并将全部来源保留到观察与根因草稿。 |
| T04 导入恢复 | `claimed`表示尚未跨网络边界；`submitting`表示结果可能未知。引入60秒租约，提交前和完成写回均校验owner；过期的旧owner不能继续提交或覆盖新owner。未知结果只对账，不因查询异常或空结果重投。 |
| T05 恢复输入 | 分类前绑定脱敏后的原始question、raw_input、显式附件和执行参数。保存首次分类快照；恢复复用快照，并拒绝显式附件或question变化。 |
| T06 分类完整性 | 分类不能拆散结构化文档或截取半行；无法保证时保留完整原文。合法的10条附件与新增分类块合并后仍可处理，不截掉材料。 |
| T07 时限 | Fast、同步Deep、stream、resume使用入口预算；流式分类可取消，Deep继承剩余时间。后台启动前预算耗尽也产生终止事件，避免流一直等待。 |
| T08 导入范围 | CLI只检查本次计划涉及的job_ids，历史无关失败不阻止本次等待和完成判断。 |
| T09 回滚目标 | 不再将Pod名称当作Deployment名称。没有明确控制器身份时要求先核实ownerReferences；明确的受支持控制器仍可生成回滚动作。 |
| T10 数量解析 | 限制数量范围和指数，捕获Decimal异常；无效值返回未知。正数不足一字节的数量向上取整。 |

通用自然语言支持核验仍采用保守策略，并未引入新的语义模型。完整保留限定条件优先于增加supported数量。

## 应用补丁

在基于上述提交的工作分支中执行；将路径替换为下载的补丁位置：

```bash
git apply --check /path/to/kube-rca-t01-t10.patch
git apply /path/to/kube-rca-t01-t10.patch
uv sync --frozen --extra dev
```

如果本地已有后续改动，先由Agent核对diff并处理冲突；不要重置或覆盖本地改动。补丁没有修改依赖锁文件或前端。

## 数据库迁移及兼容性

新增Alembic迁移 `0004_recovery_snapshots`，在0003后增加：

- `ingestion_jobs.lease_expires_at`：导入租约截止时间。
- `agent_runs.request_snapshot`：按当前脱敏设置处理后的首次分类执行输入。

应用现有启动流程会调用迁移。也可在配置了正确的 `CLOUD_DIAG_DATABASE_URL` 的环境中，通过应用迁移入口显式升级：

```bash
uv run --frozen python - <<'PY'
import asyncio
import os
from cloud_diag.db.migrations import upgrade
asyncio.run(upgrade(os.environ["CLOUD_DIAG_DATABASE_URL"]))
PY
```

不要直接依赖alembic.ini中的占位数据库URL。

本次输入绑定采用 `redaction-policy-v4`，且旧运行没有分类快照。因此升级前的未完成诊断不能保证继续恢复，需重新提交诊断。不要清除hash验证或手工补造快照来绕过这一限制。

导入恢复策略：

1. `claimed`阶段崩溃：租约过期后，用同一输入重试可重新领取；旧worker受owner校验限制。
2. `submitting`阶段崩溃或收到不确定响应：恢复转入对账；找到全部文档对应track后继续跟踪。
3. 对账不可用或没有足够结果：保持`unknown`，CLI返回未完成。当前LightRAG接口的空查询不能证明请求从未被接收，因此不自动重投。确实需要补偿时，应先核实远端状态，或接入可验证的服务端幂等提交协议。

第3种情况是保留真实不确定性，不是宣称已实现跨数据库/HTTP的exactly-once。上游`reprocess_failed`仍是workspace范围的原生操作，实际范围未被本补丁改成单批次。

## 本次实际验证

环境：Python 3.12.14，冻结锁文件安装。

| 命令 | 实际结果 |
|---|---|
| `pytest -q -ra` | **165 passed，14 skipped，1 warning**；9.00秒 |
| `ruff check src tests scripts extensions migrations` | 通过 |
| `mypy` | 通过，89个源文件 |
| `git diff --check` | 通过 |

相比基线，新增37个通过的回归测试用例，以及3个需要真实PostgreSQL的测试门槛。完整原测试集仍通过。唯一warning来自已有spaCy/Click弃用提示。

单元测试在 `tests/unit/test_review_fixes.py`。它覆盖真实DiagnosisService/CitationValidator/IngestionService/CLI函数，外部模型、数据库或索引服务使用替身。

真实数据库测试在 `tests/integration/test_recovery_guards.py`，使用 `CLOUD_DIAG_TEST_DATABASE_URL`，并创建随机独立schema、完成后清理，不迁移应用表。覆盖0004迁移保留数据及重复执行、8个并发领取、过期接管、旧owner写回拒绝，以及快照首次写入后不可覆盖。

```bash
uv run --frozen --extra dev pytest -q tests/integration/test_recovery_guards.py
```

## 尚未执行的运行验收

当前环境没有Docker/PostgreSQL/LightRAG运行服务，14个跳过项包含上述3项新PG测试及原有11项真实服务测试。未运行的内容不能标为PASS：

- 真实0003数据库副本升级0004及重复启动。
- 真实PG并发、提交后进程终止和网络响应丢失后的对账。
- 新容器的Fast/Deep/stream/resume联调，流式超时终止事件及前端显示。
- LightRAG实际索引和workspace重处理。
- Python 3.11/3.13运行矩阵。

前端和vendor未修改，本轮未重复构建或审计上游代码。
