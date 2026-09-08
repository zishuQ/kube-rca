审查基线：f10f2e9f3cb8937b365fa0304fa694790deb0b68
本地修复起始 HEAD：f10f2e9f3cb8937b365fa0304fa694790deb0b68
修复结束 HEAD / 分支：fix/b01-b13-acceptance @ e439e54f8c44131f2cdc47c03a9cf7d8e66b9180（acceptance-results 的 HEAD 字段若再提交会后移一次，以 `git rev-parse HEAD` 为准）
工作区额外未提交改动：用户在基线上已有大量未提交架构改动（SQLite→PostgreSQL/Alembic、删除部分旧测试等）。本轮未回退、未覆盖那些改动，按当前符号重新定位缺陷。
实际部署范围：本地单机。共享多用户鉴权未实现、未验收。
Python / uv / Node / npm / OS：Python 3.12.7；uv 0.11.14；Node v24.10.0；npm 11.16.0；Linux WSL2 x86_64
应用 / LightRAG / 模型服务版本与连接方式（不含密钥）：本机已有 Compose 栈运行中（api unhealthy，web 仍为旧容器 `0.0.0.0:9091`）。本轮未重建该栈。离线测试未连接真实模型。`CLOUD_DIAG_TEST_DATABASE_URL` / `LIGHTRAG_TEST_BASE_URL` 未配置。
依赖锁文件、数据库 schema 变更：`Dockerfile` 改为 `uv sync --frozen --no-dev --no-editable`。新增 Alembic `0002_ingestion_traceability`（ingestion_jobs 批次键、citations 支持字段、claims.support_reason）。未对用户正在运行的 PostgreSQL 执行该迁移。
执行日期：2026-09-09
整体结论：离线代码修复与回归用例已完成（113 passed / 11 skipped）。真实服务联调 L01–L05、旧库迁移、Python 3.11/3.13 矩阵、以及正在运行 Compose 的端口重建未验收，不得理解为“全部完成”。

基线差异（相对审查提交 f10f2e9 的工作区，而非本轮单独制造）：
- 应用库已从 SQLite 迁移到 PostgreSQL + SQLAlchemy async + Alembic；B12 按当前连接/事务 API 验收，不再引入 SQLite close 补丁。
- 若干审查入口测试文件在用户工作区中已删除（`tests/unit/test_answer_composer.py` 等），本轮按相同仓库相对路径重建回归用例。
- 未改第三方 LightRAG vendor 源码；未启用额外知识图谱收益评测；未做完整身份体系/多副本。

任务结果表：

| 任务 | 状态 | 实际实现、文件与提交 | 测试节点/命令和证据 | 剩余问题或限制 |
|---|---|---|---|---|
| B01 修正 OOM 降级诊断 | PASS | `src/cloud_diag/answer/oom.py`；`composer.py` `_oom_fallback` 改为数值比较、分字段判断、按容器拆分、保留 workload kind | `uv run --frozen --extra dev pytest tests/unit/test_answer_composer.py` 退出 0 | 未跑真实事故 YAML 联调 |
| B02 严格校验引文并限制 supported 状态 | PASS | 删除 500 字兜底；`support.py` 精确定位；`verified`=hash∧quote；root_cause/action/risk 的 inference 也要文档证据；未知/无关降级；Evidence Graph 仅在 supported 时画 SUPPORTS | `tests/unit/test_citations.py` 退出 0 | 无通用语义核验器；因果结论保守为 unknown，拒答/降级会增加 |
| B03 统一输入脱敏并覆盖持久化与恢复 | PASS | `ingest/redaction.py` 结构化 JSON/YAML/Secret/env/kubeconfig；`diagnosis._prepare_request` 用于 Fast/Deep/stream/resume；hash 含 `redaction-policy-v2` | `tests/unit/test_security.py`（含 Fast 路径捕获）退出 0 | Deep/stream/checkpoint 未做 HTTP 级全落点联调；历史库中已有明文不自动清理 |
| B04 修正中文评分与提前停止 | PASS | `grader.py` 空 facet 覆盖率为 0；复用分词/术语/中文诊断词；冲突→conflicted | `tests/unit/test_agentic_rag.py::test_a12_*` `test_a13_*` | Deep 循环中 LLM grader 仍可能给出不同 verdict，确定性路径已对齐 |
| B05 恢复部分失败的导入并建立可追踪幂等状态 | PASS | 每批 outbox 行；`batch_key`=source_version+file_sources+chunk_policy+index_generation+content；无 track_id 记 unknown 不造假 ID；冲突领取 | `tests/unit/test_ingestion_recovery.py` MemoryDatabase | 未对真实 LightRAG 部分失败联调；未在用户库上跑 0002 迁移 |
| B06 完善导入终态与异常状态 | PASS | `ingest/status.py` `aggregate_ingestion_status`；API `partial_failed`/`query_failed`/`unknown` | `test_a18_a19_aggregate_status`；`routes_ingest.py` | 前端无独立导入状态页，schema 已加字段 |
| B07 将版本范围应用到召回和评分之前 | PASS | `RetrievalScope`；BM25 SQL `IN :versions`；向量扩大召回后过滤；Fast/Deep finalize/grader 同源 | `tests/unit/test_rewrite_rrf.py::test_a20_a21_a22_*` | LightRAG REST 无元数据过滤，走有界扩大召回（上限 120） |
| B08 统一长问题与内部查询预算 | PASS | 公开 20000；内部 `bound_internal_query` 4000，保护术语；入口 20001→422 | `test_a23_a24_internal_query_budget_and_public_limit` | Deep 追加线索走同一 bound 函数；未压测超长真实模型改写 |
| B09 将答案生成纳入请求截止时间 | PASS | `PlannerBudget.remaining_for`；Fast compose 纳入 timeout；耗尽立即 TimeoutError；gateway `deadline` 阻止重试重置 | `tests/unit/test_deadline.py` | `timeout=null` 保留；未对真实慢模型做 L05 |
| B10 明确本地与共享部署的访问边界 | PASS | 默认 Web `127.0.0.1:9091`；API/DB 仅 expose；Makefile `--host 127.0.0.1`；README 声明非共享；Nginx 密钥仍是服务凭证 | `tests/unit/test_access_boundary.py`；`docker compose config` 显示 `host_ip=127.0.0.1` | 未重建正在运行的 Compose；当前容器仍为 `0.0.0.0:9091`。共享模式 NOT_APPLICABLE |
| B11 修正评测指标定义与输入校验 | PASS | 排名去重；nDCG∈[0,1]；speculation 不再计满覆盖；独立 speculation/abstention；extra/missing ID 分列；metrics_version=v2 | `tests/unit/test_metrics_ab.py` A30–A32 | 旧评测数字不可与 v1 混比 |
| B12 显式关闭 SQLite 连接并保持事务行为 | PASS | 当前为 SQLAlchemy async `connect()`/`begin()`/`dispose()`；保留 `transaction()` 供多语句 | `test_a33_helpers_close_owned_connections` PASS；`test_a34_*` SKIPPED | 无 `CLOUD_DIAG_TEST_DATABASE_URL`，A34 未跑真实事务 |
| B13 使类型检查与锁定构建可复现 | PASS | mypy `python_version=3.12` strict，覆盖 cloud_diag 等包；Docker `uv sync --frozen` | `uv run --frozen --extra dev mypy` 0；`docker build -t kube-rca-b13-lockcheck:local` 0 | Python 3.11/3.13 本机无解释器，矩阵未跑。镜像健康检查未对隔离栈启动 |

逐用例结果表：

| 用例ID | 所属任务 | 状态 | 实际观测结果 | 证据：pytest节点/日志位置/退出码 |
|---|---|---|---|---|
| A01 | B01 | PASS | Xmx256m vs 1Gi 不报堆超过 limit；可提 OOMKilled；堆外列为待验证 | `tests/unit/test_answer_composer.py::test_a01_xmx_below_limit_does_not_claim_heap_exceeds_limit` 退出 0 |
| A02 | B01 | PASS | 相等/大于/跨单位/无效值关系正确；大于仅配置风险 | `test_a02_numeric_heap_limit_relations` 退出 0 |
| A03 | B01 | PASS | reason=Error exitCode=137 restartCount=0 不断言 OOMKilled/已反复重启 | `test_a03_error_exit_137_is_not_oomkilled_or_crashloop` 退出 0 |
| A04 | B01 | PASS | 不跨容器拼接；文档/问题中的 OOM 不构成本次终止事实；StatefulSet 命令种类正确 | `test_a04_does_not_join_containers_or_use_doc_oom_or_wrong_kind` 退出 0 |
| A05 | B02 | PASS | 原文不在 Section 时 verified≠true，不替换为另一段原文，结论降级 | `tests/unit/test_citations.py::test_a05_missing_quote_is_not_replaced_or_verified` 退出 0 |
| A06 | B02 | PASS | 中英/换行/Unicode 可定位；缺 Section/错 hash 拒绝 | `test_a06_exact_quotes_including_unicode_and_newlines` 退出 0 |
| A07 | B02 | PASS | 内存引文不能 supported DNS/防火墙结论；无 SUPPORTS 边 | `test_a07_unrelated_memory_quote_does_not_support_dns_claim` 退出 0 |
| A08 | B02 | PASS | 仅 incident 的 root_cause inference → speculation+DOCUMENT_EVIDENCE_REQUIRED；observation 正例仍 supported | `test_a08_inference_without_docs_is_degraded_observation_can_stay` 退出 0 |
| A09 | B03 | PASS | Fast 路径 mock 检索/DB/响应无 `REVIEW_SENTINEL_QUESTION`；Deep/stream 共用 `_prepare_request` | `test_a09_fast_path_does_not_persist_or_retrieve_sentinel`；`test_a09_and_a11_request_redaction_and_resume_hash` 退出 0。Deep/stream HTTP 全落点未跑 |
| A10 | B03 | PASS | JSON/YAML env/Secret/kubeconfig/日志中占位敏感值被替换；LOG_LEVEL/错误码保留 | `test_a10_structured_json_yaml_secret_and_kubeconfig_are_redacted` 退出 0 |
| A11 | B03 | PASS | 仅敏感值变化 hash 相同；非敏感附件变化 hash 不同；策略版本 `redaction-policy-v2` | 同上 A09 hash 测试。历史明文数据未清理 |
| A12 | B04 | PASS | 中文 DNS 问题 + 调度/镜像文档 → 非 sufficient、score&lt;1、不 stop | `tests/unit/test_agentic_rag.py::test_a12_chinese_unrelated_docs_are_not_sufficient` 退出 0 |
| A13 | B04 | PASS | 中文 DNS 正例覆盖&gt;0；零证据 insufficient coverage=0；MemoryPressure 矛盾→conflicted | `test_a13_chinese_dns_positive_zero_and_conflict` 退出 0 |
| A14 | B05 | PASS | logs 成功后 markdown 失败再试，只重提失败批 | `tests/unit/test_ingestion_recovery.py::test_a14_retry_submits_only_unconfirmed_batch` 退出 0（MemoryDatabase，非真实 LightRAG） |
| A15 | B05 | PASS | 重复提交同一逻辑批不二次 insert_texts；策略变化产生新 key | `test_a15_duplicate_and_concurrent_same_batch_key` 退出 0 |
| A16 | B05 | PASS | 无 track_id → remote_state=unknown，不造假 ID、不报成功 | `test_a16_unknown_after_missing_receipt_is_not_fake_success` 退出 0 |
| A17 | B05 | PASS | 无假 track_id；index_generation 变化产生新任务。旧库升级 | 单元 PASS；对已有 PostgreSQL 执行 `0002` **NOT_RUN**（避免动用户库） |
| A18 | B06 | PASS | 2/1/1→partial_failed；全成功 completed；全失败 failed | `test_a18_a19_aggregate_status` 退出 0 |
| A19 | B06 | PASS | 未完成 processing；远端不可用 query_failed；非法计数 unknown | 同上 |
| A20 | B07 | PASS | limit=1 时范围内 1.31 胜出；空范围返回空 | `test_a20_a21_a22_scope_applied_before_limit` 退出 0 |
| A21 | B07 | PASS | 无目标版本资料时过滤结果为空，不跨版本补答 | 同上（空 scope 用例） |
| A22 | B07 | PASS | 无范围保持原序；有范围过滤 | 同上。BM25 SQL 过滤与向量扩大召回见实现，未接真实 pg_search |
| A23 | B08 | PASS | 3999/4000/4001/20000 内部 query≤4000，CrashLoopBackOff 保留 | `test_a23_a24_internal_query_budget_and_public_limit` 退出 0 |
| A24 | B08 | PASS | 追加线索有预算；20001 入口 ValidationError 且 FastAPI 422 | 同上，含 TestClient POST /api/v1/diagnoses |
| A25 | B09 | PASS | 500ms 预算 vs 800ms 生成 → TimeoutError + GENERATION_TIMEOUT 降级，未等到成功 | `tests/unit/test_deadline.py::test_a25_generation_timeout_degrades_instead_of_late_success` 退出 0 |
| A26 | B09 | PASS | 部分耗时后 remaining 变小；gateway deadline 过期不再调模型 | `test_a26_retries_cannot_reset_deadline` 退出 0 |
| A27 | B09 | PASS | timeout=null remaining None；快速生成成功 | `test_a27_null_timeout_and_fast_success` 退出 0 |
| A28 | B10 | BLOCKED | 配置已改为 loopback，API 密钥单测通过。未隔离启动 Compose 以免打断现有 `0.0.0.0:9091` 容器 | 配置：`test_a28_default_compose_binds_web_to_loopback`；密钥：`test_a28_backend_rejects_missing_and_wrong_api_key`。`docker compose config` → web `host_ip=127.0.0.1`。运行中 web 仍 `0.0.0.0:9091` |
| A29 | B10 | NOT_APPLICABLE | 本轮只交付本地单机，共享鉴权不受支持 | `test_a29_shared_mode_is_not_supported`；README 声明 |
| A30 | B11 | PASS | 重复 ID 去重后 nDCG 不虚高；空集有定义 | `test_a30_duplicate_ranks_do_not_inflate_ndcg` 退出 0 |
| A31 | B11 | PASS | 全 speculation 无引用覆盖率 0；未验证引用不计；正例 1 | `test_a31_speculation_without_citations_is_zero_grounded_coverage` 退出 0 |
| A32 | B11 | PASS | 缺预测仍发现；未知/重复 ID 单独报告 | `test_a32_missing_and_unknown_prediction_ids_are_reported` 退出 0 |
| A33 | B12 | PASS | fetch/execute/transaction 源码使用 async with close/begin；close() dispose | `test_a33_helpers_close_owned_connections` 退出 0 |
| A34 | B12 | NOT_RUN | 无测试库 URL，跳过真实事务 | `tests/unit/test_db_connections.py::test_a34_transaction_commit_and_rollback` SKIPPED |
| A35 | B13 | PASS | `uv run --frozen --extra dev mypy`：89 个包 Success，无 NumPy stub 失败 | `/tmp/kube-rca-mypy3.log` 退出 0 |
| A36 | B13 | PASS | 3.12 锁定测试 113 passed；镜像 `uv sync --frozen` 构建成功并能 import。3.11/3.13 未安装 | docker build 日志 `/tmp/kube-rca-docker-build.log`；`docker run kube-rca-b13-lockcheck:local python -c 'from cloud_diag.main import create_app'` 成功。3.11/3.13 NOT_RUN |
| L01 | 真实服务联调 | BLOCKED | 无 `LIGHTRAG_TEST_*` / 测试库 URL；未对运行中索引做故障注入 | skip：`test_lightrag_live_runtime.py` |
| L02 | 真实服务联调 | BLOCKED | 同上；现有 api 容器 unhealthy | skip：`test_application_live_runtime.py` |
| L03 | 真实服务联调 | BLOCKED | 未重启测试进程做导入/诊断恢复 | 建议用隔离 Compose + 测试库 |
| L04 | 真实服务联调 | BLOCKED | 未重建默认 Compose；当前 web 仍绑定 0.0.0.0 | 重建后应看到 `127.0.0.1:9091` |
| L05 | 真实服务联调 | BLOCKED | 无授权真实模型，未发含占位符的线上诊断 | 离线脱敏已测 |

质量检查结果表：

| 检查 | 状态 | 实际命令与环境 | 退出码/摘要 | 日志文件 |
|---|---|---|---|---|
| 全量pytest | PASS | `uv run --frozen --extra dev pytest -q` Python 3.12.7 | 0；113 passed, 11 skipped, 1 warning | `/tmp/kube-rca-pytest-final.log` 及后续同等命令 |
| 新增回归用例 | PASS | 上列 A01–A36 对应 tests/unit | 0 | 同上 |
| Ruff | PASS | `uv run --frozen --extra dev ruff check src tests scripts extensions` | 0 All checks passed | 终端 |
| mypy | PASS | `uv run --frozen --extra dev mypy`（python_version=3.12, strict, packages=cloud_diag 等） | 0 Success: no issues found in 89 source files | `/tmp/kube-rca-mypy3.log` |
| Web构建 | PASS | `npm --prefix web ci --no-audit --no-fund`；`npm --prefix web run build` | 0；tsc+vite 成功 | `/tmp/kube-rca-web-build.log` |
| Python支持矩阵 | NOT_RUN | 3.12.7 已测。本机无 python3.11 / python3.13 | 3.12 PASS；3.11/3.13 NOT_RUN | — |
| 旧库迁移与重复迁移 | NOT_RUN | 新增 `migrations/versions/0002_ingestion_traceability.py`。未对用户 Postgres 执行 upgrade/重复 upgrade | 未执行 | 建议在隔离库副本：`alembic upgrade head` 两次 |
| Docker构建与启动 | PASS | `docker build -t kube-rca-b13-lockcheck:local -f Dockerfile .`；容器内 import create_app | 构建 0；pydantic 2.11.7 / sqlalchemy 2.0.51 / fastapi 0.116.1 与锁一致。未用新镜像替换正在运行的栈做 /ready | `/tmp/kube-rca-docker-build.log` |
| git diff --check | PASS | `git diff --check` | 无空白错误输出 | — |

每个 BUG 的最短说明：

- **B01** 原：字符串/字段存在即断言 Xmx&gt;limit、OOMKilled、反复重启、一律 Deployment。新：Quantity/JVM 转字节比较；reason/exit/restart 分判；文档 OOM 不是本次事实。正例 A01 仍可报告 OOMKilled。未验证：真实多容器 describe 全文。
- **B02** 原：匹配失败截 Section 前 500 字且 verified=true；inference 可绕过文档证据。新：无定位则无 quote 替换；supported 仅确定性重合事实。正例 A06/A08 observation 仍 verified。拒答/降级率会上升。未验证：通用 NLI。
- **B03** 原：正则且多在出口替换。新：入口统一结构化脱敏，恢复 hash 用脱敏后内容。正例保留错误码/资源名。未验证：Deep/stream checkpoint 字节级扫描。
- **B04** 原：中文空 ASCII facet → coverage=1。新：空需求=未知 0；需相关性。正例 CrashLoopBackOff 英文题仍可 sufficient。
- **B05** 原：任一非失败 job 即整次返回；无 track_id 造假 ID。新：逐批 pending/submit/unknown。正例全成功仍一次提交。未验证：真实 409/超时对账。
- **B06** 原：processed==total 才完成，混合会永久 processing。新：终态 partial_failed。
- **B07** 原：融合截断后再滤版本。新：召回阶段过滤。无范围行为保持。
- **B08** 原：内部 QueryVariant 4000 使合法 20000 题失败。新：内部有界摘要。入口 20001 仍 422。
- **B09** 原：生成不计入 Fast 预算。新：绝对 deadline 包 generate。null 语义保留。
- **B10** 原：Web 发布 0.0.0.0 且 Nginx 注入服务密钥。新：默认 loopback + 文档非共享。未重建运行栈。
- **B11** 原：重复 ID 虚高 nDCG；speculation 当覆盖。新：去重；grounded coverage 分离。Section 命中≠语义正确率。
- **B12** 原：SQLite 不 close。现实现已是 SQLAlchemy async with。A34 缺测试库。
- **B13** 原：镜像 pip 重新解析；mypy 目标冲突。新：锁文件安装 + 3.12 mypy 通过。

旧断言修改：
- `citation_metrics.major_claim_coverage`：旧=有 citation_ids 或 status==speculation 即覆盖；新=仅 supported 且 verified 且 support_status=supported。理由：B11/A31。新增 speculation_rate/abstention_rate/metrics_version。
- nDCG 空 gold 且非空排名：现为 0 而非 1（避免空标准被非空排名打满分）。空 gold 且空排名仍为 1。
- Evidence Graph：非 incident 不再无条件 SUPPORTS。

建议后续：
1. 隔离 Compose 重建以验收 A28 运行时绑定与 L04。
2. 配置测试库后跑 A34、0002 双次 upgrade、L01–L03。
3. 用测试模型跑 L05。
4. 安装 3.11/3.13 跑矩阵。
5. 历史 query_runs 若含脱敏前明文，需单独清理策略，本轮未删用户数据。
