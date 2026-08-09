# Cloud Native LightRAG Diagnoser

面向 Kubernetes 中英文官方文档的可解释双语 Agentic RAG。输入中文问题、日志、YAML 和 Events，系统通过 SQLite FTS5 BM25 与 LightRAG 图/向量检索生成中文诊断、可溯源引用及答案级 Evidence Graph。

![WebUI 风格故障诊断首页](docs/ui-preview.png)

这是源码级二次开发工程：仓库内包含完整 LightRAG 上游源码、可审计补丁、原生 Server
扩展和独立产品层，不再以一个不可见的 PyPI wheel 代替 LightRAG。详见
[`docs/SECONDARY_DEVELOPMENT.md`](docs/SECONDARY_DEVELOPMENT.md)。

## 版本与边界

- LightRAG 完整源码位于 `third_party/LightRAG`，固定为 `v1.5.5`。
- 对应 Commit：`22ea2d0cbfa2b7002aa118bd0bf1780a69d489bc`。
- 固定信息、Git tree、全源码摘要和补丁摘要记录在 `versions.lock.json`；容器构建会全部校验。
- `patches/lightrag` 只给 Server 增加受控 API entry-point 扩展缝，不修改核心索引和检索逻辑。
- `extensions/cloud_native_lightrag` 是安装到 LightRAG Server 内的原生扩展；容器从仓内源码构建 LightRAG。
- 产品应用仍通过稳定 REST 边界调用 LightRAG，避免把垂直业务逻辑耦合进核心。
- 复用 LightRAG 的 F/R/V/P Chunking、图/向量检索、原生 Rerank 接口、References 和 RAGAS 能力。
- 独立新增云原生规范化、中英对齐、FTS5、RRF、LangGraph Agentic RAG、逐 Claim Citation Validator、Evidence Graph 和垂直评测集。
- 应用层 Provider Gateway 原生支持 OpenAI Responses、DeepSeek/OpenAI-compatible、角色级模型路由和有界故障转移。

模型接入见 [`docs/PROVIDERS.md`](docs/PROVIDERS.md)；数据库、向量库、图数据库、Embedding
和 Reranker 的生产选型见 [`docs/TECHNOLOGY_SELECTION.md`](docs/TECHNOLOGY_SELECTION.md)。

固定上游参考：[v1.5.5 Release](https://github.com/HKUDS/LightRAG/releases/tag/v1.5.5)、[Server REST 文档](https://github.com/HKUDS/LightRAG/blob/22ea2d0cbfa2b7002aa118bd0bf1780a69d489bc/docs/LightRAG-API-Server.md)、[Query 路由](https://github.com/HKUDS/LightRAG/blob/22ea2d0cbfa2b7002aa118bd0bf1780a69d489bc/lightrag/api/routers/query_routes.py)、[Document 路由](https://github.com/HKUDS/LightRAG/blob/22ea2d0cbfa2b7002aa118bd0bf1780a69d489bc/lightrag/api/routers/document_routes.py)。

## 架构

```mermaid
flowchart TD
    A["官方文档与故障材料"] --> B["云原生规范化与双语对齐"]
    B --> C["SQLite FTS5 + LightRAG 图/向量索引"]
    C --> D["Fast 路由或 LangGraph Deep Agent"]
    D --> E["Evidence Grader 与有界检索循环"]
    E --> F["RRF、Rerank、Citation 与 Evidence Graph"]
```

LightRAG 知识图谱是语料检索结构，Evidence Graph 是本次答案中 Claim、Evidence、Source 的可验证关系；两者不会混用，也不会展示模型思维链。

## 功能

- Kubernetes Markdown/YAML、Events 和日志规范化；Helm/Docker normalizer 仅作为旧 API 输入的兼容代码保留，不进入默认知识库。
- 规范化 Section 与 LightRAG Chunk 分层：垂直结构切分在应用层，Token Chunking 仍交给 LightRAG。
- 所有官方语料必须提供 URL、语言、产品版本、完整 Commit SHA、许可证和内容 SHA-256。
- `official` Kubernetes 来源必须命中 `kubernetes.io` 和 Kubernetes GitHub 组织白名单；其他来源必须标为 `curated`。
- 中文问题始终生成中文及英文官方术语查询。
- `CrashLoopBackOff`、`OOMKilled`、`ReadinessProbe` 等术语被保护，Rewrite 不能改写。
- FTS5 使用代码感知 ASCII Token 与 CJK 双字串预分词。
- BM25 和 LightRAG 候选按稳定 `section_id` 聚合，再用 Weighted RRF 融合。
- 可选 `BAAI/bge-reranker-v2-m3` 或 Qwen3-Reranker Cohere-compatible 服务。
- Deep Agent 使用 LangGraph `StateGraph`、条件边和 `Send` 并行检索；只允许固定检索动作，不存在 Shell、MCP、任意 HTTP 或代码执行器。
- 证据先经确定性规则评分，边界情况才调用独立 `grader` 模型；主要 Claim 缺少引用时最多回检索一次。
- Deep Graph 使用独立 SQLite checkpoint，支持节点事件流和中断恢复；checkpoint 不保存 Incident 附件正文。
- 主要 Claim 没有有效证据时自动标记为 `speculation`。
- 常见密码、Token、Authorization 和私钥在处理用户材料前脱敏；默认不持久化原始 Incident 输入。

## 快速启动

### Docker Compose

1. 复制环境变量文件：

   ```bash
   cp .env.example .env
   ```

2. 设置独立的 `CLOUD_DIAG_API_KEY`、`LIGHTRAG_API_KEY`。默认配置使用宿主机 Ollama：
   `qwen3-embedding:0.6b` 负责向量化；当前 `LIGHTRAG_SKIP_KG=true`，不会调用 LightRAG
   的实体抽取模型，也不会在向量检索时调用 `qwen3.5:4b` 关键词模型。应用自身使用
   规则 + spaCy 术语匹配建立低成本实体侧索引，不需要 LLM Token。
   向量优先导入不需要 OpenAI 或 DeepSeek Key；如果同时运行独立总结任务，再设置
   `ARK_API_KEY`（方舟接入点 ID 在 `configs/app.example.yaml` 的 `summary` role 中配置）。

   Linux 上启动 Ollama 时要让 Compose 容器可以访问它（仅监听 `127.0.0.1` 会导致容器
   连接失败）：

   ```bash
   OLLAMA_HOST=0.0.0.0:11434 ollama serve
   ollama pull qwen3-embedding:0.6b
   # 只有未来开启 KG 重建或明确使用本地 LLM 时才需要：
   # ollama pull qwen3.5:4b
   curl http://127.0.0.1:11434/api/tags
   ```

   若 Ollama 已作为系统服务运行，请在其服务环境中设置同样的 `OLLAMA_HOST` 后重启服务。
   Compose 使用 `host.docker.internal:11434` 访问宿主机，并已配置 Linux `host-gateway` 映射。

   WSL2 中如果 Ollama 是 Windows 应用，Windows 的 localhost 转发不会出现在 Docker
   bridge 网络中。此时在 `.env` 中改为：

   ```dotenv
   LIGHTRAG_NETWORK_MODE=host
   LIGHTRAG_BASE_URL=http://host.docker.internal:9621
   LIGHTRAG_LLM_BASE_URL=http://127.0.0.1:11434
   LIGHTRAG_EMBEDDING_BASE_URL=http://127.0.0.1:11434
   ```

   这会让 LightRAG 使用宿主网络访问 Windows Ollama；LightRAG 的 `9621` 端口也会绑定到
   Docker 宿主机，API 通过 `host.docker.internal` 访问它。

3. 启动：

   ```bash
   docker compose up --build
   ```

4. 打开 `http://localhost:8080`。

LightRAG 只暴露在 Compose 内网；浏览器仅访问 Web 服务。生产部署应继续通过网关限制来源、请求大小和速率。

切换 Embedding 模型或维度后不要复用旧的向量索引。当前默认维度为 1024；如果命名卷中已有
其他 Embedding 的 LightRAG 索引，请为新模型使用新的 `WORKSPACE`，或在确认数据可重建后清理
对应命名卷再重新导入语料。应用层 SQLite BM25 索引不受该维度约束。

默认向量后端是 `FaissVectorDBStorage`：chunk、entity 和 relationship 向量分别写入二进制
`faiss_index_*.index` 文件，配套的 `.meta.json` 只保存 ID 和可检索元数据。实体/关系描述、
原始 chunk、文档状态和图结构仍使用 JSON/GraphML，因为这些是 provenance 和恢复所需的结构化
内容，不是向量本身。`NanoVectorDBStorage` 仍可通过环境变量显式启用。

当前默认配置 `LIGHTRAG_SKIP_KG=true` 是向量优先导入模式：LightRAG 仍会切块并写入
chunk embedding，但不会调用实体/关系抽取模型，也不会构建知识图谱。扩展在所有入队路径
上自动追加 LightRAG 的 `!` 选项；独立调用方舟 32B Flash 做摘要后，再将该开关改为
`false` 并使用新索引执行 KG 重建。默认 Compose 卷名为
`cloud-native-lightrag_vector-data`，会与之前中断的旧 KG 卷隔离；旧卷不会被删除。
API 容器同步读取该开关：向量优先模式下所有图检索请求自动降级为 `naive` chunk-vector
检索，不会在查询时额外调用关键词/实体 LLM；启用 KG 后才恢复 `mix` 等图检索模式。

应用层的混合实体索引独立于 LightRAG KG：规则提取 Kubernetes 资源、namespace、探针和故障
信号，spaCy `EntityRuler` 补充中英文术语和别名，关系只写入高置信的结构化关系。已有语料
可用下面的命令建立或续传索引；中断后直接重复命令即可，向量索引不会被修改：

```bash
docker compose run --rm --no-deps \
  -v "$PWD/scripts:/app/scripts:ro" \
  -v "$PWD/src:/app/src:ro" \
  api python -u /app/scripts/index_entities.py \
  --database /app/data/cloud_diag.sqlite3 --progress-every 100
```

实体索引保存在 SQLite 的独立表中，保留 section 来源、抽取器和置信度。Deep Agent 可以
沿高置信实体关系补充相关 section；Evidence Graph 会把关系和原始证据一起展示。该索引不
生成逐 chunk 的自然语言总结，只有最终回答需要可读解释时才按需调用回答模型。

Compose 的 `lightrag` 镜像从 `third_party/LightRAG` 构建并安装仓内扩展，不会重新下载
`lightrag-hku` wheel。启动后可通过受鉴权的 `/cloud-native/v1/capabilities` 查看实际版本、
Commit、扩展版本和 REST 契约；应用 `/ready` 会强制完成兼容性握手。

### 本地开发

要求 Python 3.11–3.13、Node.js 20+、支持 FTS5 的 SQLite。

```bash
python -m venv .venv
source .venv/bin/activate
uv pip install -e '.[dev]'
cp configs/app.example.yaml configs/app.local.yaml
export CLOUD_DIAG_CONFIG=configs/app.local.yaml
uv run uvicorn cloud_diag.main:create_app --factory --reload
```

前端：

```bash
cd web
npm install
npm run dev
```

Swagger UI 位于 `http://localhost:8000/docs`。

前端“系统设置”展示脱敏 Provider 状态、答案/Rewrite 路由，并可主动测试连接。模型密钥不会
保存到浏览器或 SQLite。

校验 LightRAG 基线及补丁可以执行：

```bash
make verify-lightrag
```

## 语料导入

语料应从固定 Git Commit 读取，而不是从会变化的网页正文直接抓取。聚合哈希按请求中 `documents` 的顺序，以 `\x1e` 分隔 UTF-8 正文计算：

```bash
uv run python scripts/hash_source.py docs/pod-lifecycle.md
```

本项目的活动语料是已校验的 Kubernetes 英文/中文官方文档，位于 `corpus/`，共 4,053
篇文档；`raw/helm`、`raw/docker` 等旧目录若存在，仅作为本地 provenance 归档，不会进入
活动 manifest、SQLite 或 LightRAG 索引。先运行 `python verify_corpus.py`，再将规范化文档
导入应用层 SQLite FTS5，并按目标 LightRAG 的 Chunk Policy 分批提交：

```bash
uv run python scripts/import_official_corpus.py --product kubernetes --skip-lightrag --database data/cloud_diag.sqlite3
uv run python scripts/import_official_corpus.py --product kubernetes --database data/cloud_diag.sqlite3 \
  --lightrag-url http://localhost:9621
```

默认导入只选择 Kubernetes；需要保留历史兼容能力时，才显式传入 `--product helm`、
`--product docker` 或 `--all-products`。诊断实验还可以只导入 Kubernetes 故障排查材料，
不需要删除 `raw/` 或 `normalized/` 文件：

```bash
uv run python scripts/import_official_corpus.py \
  --product kubernetes \
  --troubleshooting-only \
  --database data/cloud_diag.sqlite3 \
  --lightrag-url http://localhost:9621
```

`--troubleshooting-only` 只保留 manifest 标记的 Kubernetes 故障排查文档。导入器会校验
raw/normalized SHA-256、保留中英文配对，并按
`retriever + query_variant_id` 使用严格 RRF 去重。导入器会核对当前 LightRAG 卷中的
`track_id`；旧卷的成功记录在新卷中没有对应文档时会自动重新提交。网络状态无法确认时保持
跳过行为，需要重提交时使用 `--force-lightrag`。`source_documents` 会保存每条 manifest `document_id` 到去重
source version 的映射，用于引用和审计。下载器当前只抓取 Kubernetes，并支持 `--clean`
和 `--no-archive`，不会把 `workspace/repos/` 或 `.git` 内容放入最终 ZIP。

如果 normalizer 版本升级，先用 `--refresh-sections --skip-lightrag` 重建 SQLite section/FTS；
该刷新会保留 `source_documents` alias，不会触发模型调用。随后再运行不带
`--skip-lightrag` 的导入器提交 LightRAG。

首次启动带有新 migration 的 API 会清理 SQLite 中旧的 Helm/Docker 记录；LightRAG 的旧图/向量
卷不会自动重写，必须使用新的 workspace 或清空对应索引后重新导入 Kubernetes manifest。
本次向量优先模式已经通过 `LIGHTRAG_DATA_VOLUME` 使用独立卷，避免旧的 0.8B 抽取结果混入新索引。

Compose 使用 `app-data` 命名卷作为 API 的唯一运行数据库；宿主机的
`data/cloud_diag.sqlite3` 不会自动映射到容器。使用 Compose 时，最稳妥的做法是用一次性
`api` 容器执行任务。任务容器只是运行环境，不是数据存储；任务退出后，数据仍留在下面的命名卷中：

持久化边界如下：`cloud-native-lightrag_app-data` 保存 Compose 使用的 SQLite、FTS、来源元数据、
摘要 sidecar 和导入记录；`cloud-native-lightrag_vector-data` 保存 LightRAG 的 chunk 向量和图/文档
索引。普通 `docker compose down` 只删除容器和网络，不删除这两个命名卷；只有显式执行
`docker compose down -v`、`docker volume rm` 或卷清理操作才会删除它们。宿主机 `data/` 是另一份
独立数据库，不能和 `/app/data` 混用。

```bash
docker compose run --rm \
  -v "$PWD/corpus:/app/corpus:ro" \
  -v "$PWD/scripts:/app/scripts:ro" \
  api python /app/scripts/import_official_corpus.py \
  --database /app/data/cloud_diag.sqlite3 --skip-lightrag
docker compose run --rm \
  --no-deps \
  -v "$PWD/corpus:/app/corpus:ro" \
  -v "$PWD/scripts:/app/scripts:ro" \
  -v "$PWD/src:/app/src:ro" \
  api python /app/scripts/import_official_corpus.py \
  --database /app/data/cloud_diag.sqlite3 --lightrag-url http://lightrag:9621 \
  --lightrag-timeout 120 --lightrag-retries 3
```

导入器会在启动、每 25 个 manifest 文档和每个 LightRAG 批次提交时输出进度。可通过
`--progress-every 1` 调成逐文档输出。注意“已提交”不等于“向量已完成”：LightRAG 会在服务端
异步切块和生成 Embedding。`--lightrag-timeout` 控制提交请求等待时间，`--lightrag-retries`
只重试超时、连接错误和 429/5xx；批次只有拿到 track 后才从待处理队列移除。请求在服务端
已接受但响应丢失时，导入器会按 `file_source` 找回 track，避免重试造成重复提交。失败后直接
重新运行同一条命令即可续传，不要使用 `--force-lightrag`。另开一个终端查看真实状态（包括
Ark 摘要状态）：

```bash
docker compose run --rm \
  --no-deps \
  -v "$PWD/scripts:/app/scripts:ro" \
  -v "$PWD/src:/app/src:ro" \
  api python /app/scripts/show_progress.py \
  --database /app/data/cloud_diag.sqlite3 \
  --lightrag-url http://lightrag:9621 --watch --interval 5
```

WSL2 的 `LIGHTRAG_NETWORK_MODE=host` 配置下，把上面地址改为
`http://host.docker.internal:9621`。停止监控只需按 `Ctrl-C`，不会停止 LightRAG 或删除数据。

WSL2 的 `LIGHTRAG_NETWORK_MODE=host` 配置下，LightRAG 不加入 Compose bridge 网络；上面命令
中的地址要改为 `http://host.docker.internal:9621`：

```bash
docker compose run --rm \
  --no-deps \
  -v "$PWD/corpus:/app/corpus:ro" \
  -v "$PWD/scripts:/app/scripts:ro" \
  -v "$PWD/src:/app/src:ro" \
  api python /app/scripts/import_official_corpus.py \
  --database /app/data/cloud_diag.sqlite3 --lightrag-url http://host.docker.internal:9621 \
  --lightrag-timeout 120 --lightrag-retries 3
```

导入器会自动读取 `.env`；Compose 场景下 API 容器已经注入 `LIGHTRAG_API_KEY`，不需要
`source .env`。`source .venv/bin/activate` 只负责激活 Python 虚拟环境，也可以用
`uv run` 直接运行而不激活环境。

### 宿主机执行与挂载

总结脚本和语料预处理不依赖 Docker，本机可以直接执行；但必须指定**与 API 相同的 SQLite
文件**，并且 LightRAG 索引不能被宿主机和容器同时写。当前命名卷没有自动映射到项目的
`data/`，所以不能直接用默认路径混跑。推荐继续使用上面的 `docker compose run`，它天然打开
了正确的 `app-data` 卷。

如果确实需要本机执行，可使用一个显式的 bind mount 覆盖文件，之后宿主机和容器共享同一份
目录（不要与命名卷同时写）：

```bash
mkdir -p runtime/app-data runtime/vector-data
# The current .env uses host networking. Bind mounts publish LightRAG on the
# host, so switch this optional profile to bridge networking and point Ollama
# back to the host explicitly.
CLOUD_DIAG_CONTAINER_UID="$(id -u)" \
CLOUD_DIAG_CONTAINER_GID="$(id -g)" \
LIGHTRAG_NETWORK_MODE=cloud-native-lightrag_default \
LIGHTRAG_BASE_URL=http://lightrag:9621 \
LIGHTRAG_LLM_BASE_URL=http://host.docker.internal:11434 \
LIGHTRAG_EMBEDDING_BASE_URL=http://host.docker.internal:11434 \
docker compose -f docker-compose.yml -f docker-compose.bind-data.yml up -d --build

# 宿主机调用 Ark 的可选总结；默认诊断不需要这一步
uv run python scripts/summarize_sections.py \
  --database runtime/app-data/cloud_diag.sqlite3 --workers 1

# 宿主机导入器调用已映射到 localhost:9621 的 LightRAG
uv run python scripts/import_official_corpus.py \
  --database runtime/app-data/cloud_diag.sqlite3 \
  --lightrag-url http://127.0.0.1:9621
```

`docker-compose.bind-data.yml` 是可选开发覆盖文件；它不会自动搬运当前命名卷中的旧数据。
需要迁移时必须先停止写入、完整复制 SQLite 的 `-wal/-shm` 相关文件并校验索引模型维度，不能
在服务运行中直接 `cp` 数据库。生产环境建议继续使用命名卷或外部数据库。

确认服务确实处于向量优先模式：

```bash
curl -s -H "X-API-Key: $LIGHTRAG_API_KEY" \
  http://localhost:9621/cloud-native/v1/capabilities | jq '.vector_only_ingestion'
```

结果应为 `true`。在 Compose 内网执行时把地址替换为 `http://lightrag:9621`；该模式下导入
过程不需要 `EXTRACT_LLM_MODEL`，只需要可用的 Embedding 服务。

导入示例：

```bash
curl -X POST http://localhost:8000/api/v1/ingest \
  -H 'Content-Type: application/json' \
  -H "X-API-Key: $CLOUD_DIAG_API_KEY" \
  -d '{
    "source": {
      "canonical_url": "https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/",
      "repository_url": "https://github.com/kubernetes/website",
      "product": "kubernetes",
      "source_tier": "official",
      "language": "en",
      "product_version": "1.31",
      "commit_sha": "REPLACE_WITH_FULL_40_CHARACTER_COMMIT_SHA",
      "license_id": "CC-BY-4.0",
      "license_url": "https://github.com/kubernetes/website/blob/main/LICENSE",
      "content_sha256": "REPLACE_WITH_HASH",
      "metadata": {
        "alignment_key": "concepts/workloads/pods/pod-lifecycle"
      }
    },
    "documents": [{
      "path": "content/en/docs/concepts/workloads/pods/pod-lifecycle.md",
      "kind": "markdown",
      "content": "# Pod lifecycle\n..."
    }]
  }'
```

Kubernetes manifest 的 `paired_document_id` 会自动生成语言无关的 `alignment_key`。section
数量相同的中英文页面按结构位置对齐，并记录 0.65–0.78 的置信度（相同 anchor 为 1.0）；
section 数量不同的页面只对齐完全相同的 anchor，避免错配证据。手工 API 导入仍可使用相同 `alignment_key`，并在
`metadata.section_alignment` 中显式配置 `anchor -> canonical section key`。

## 查询 API

```bash
curl -X POST http://localhost:8000/api/v1/diagnoses \
  -H 'Content-Type: application/json' \
  -H "X-API-Key: $CLOUD_DIAG_API_KEY" \
  -d '{
    "question": "Pod 一直 CrashLoopBackOff，如何确认根因？",
    "artifacts": {
      "logs": ["2026-01-01T00:00:00Z ERROR process exited with code 1"],
      "yaml": [],
      "events": ["reason: BackOff\nmessage: Back-off restarting failed container"]
    }
  }'
```

`force_depth` 可设为 `fast` 或 `deep`，默认由路由器决定。当前基线配置将 Fast/Deep 的墙钟预算设为 `null`，但 Deep Graph 仍限制为 3 个检索轮次、3 次 Planner/Grader 控制调用、1 次引用纠错和 12K 检索 Token。`fast_timeout_ms`、`deep_timeout_ms`、LightRAG 及 Provider 的 `timeout_seconds` 均可恢复为正数，以启用生产环境截止时间。

节点级流式诊断使用 `POST /api/v1/diagnoses/stream`。响应是 SSE，`X-Agent-Run-ID`
提供运行 ID；`GET /api/v1/diagnosis-runs/{run_id}/events` 按 `Last-Event-ID` 重放事件，
`POST /api/v1/diagnosis-runs/{run_id}/resume` 在重新校验脱敏附件哈希后恢复 checkpoint，最终
结果从 `GET /api/v1/diagnosis-runs/{run_id}/result` 读取。进度事件只包含节点、动作、数量、
评分和 reason code，不包含候选正文或模型思维链。

请求还可设置 `products` 和 `product_versions`。这些字段会进入检索 Query，并在生成答案前对映射回来源注册表的候选进行严格过滤，防止不同产品版本的证据混入答案。

如果未配置答案 LLM，系统使用保守的抽取式降级答案，仍执行 Citation 校验。LightRAG 或 Reranker 失败会被标记为 degraded，而不会伪造证据。

## Agentic RAG 安全模型

允许动作只有：

```text
SEARCH_BM25
SEARCH_LIGHTRAG_MIX
SEARCH_LIGHTRAG_NAIVE
SEARCH_LIGHTRAG_LOCAL
EXPAND_BILINGUAL
FOLLOW_ALIGNED_SECTION
FOLLOW_ENTITY_RELATIONS
STOP
```

当前向量优先模式只开放 BM25 和 LightRAG `naive`；当 `LIGHTRAG_SKIP_KG=false` 且生产启动能力探测确认图索引可用后，才开放 `mix/local` 和实体关系动作。每步只记录动作和枚举原因码，动作签名和规范化查询共同用于循环检测。Planner/Grader 不接受 URL、命令、工具名称或动态函数。

LangGraph checkpoint 默认写入 `data/langgraph_checkpoints.sqlite3`，与业务 SQLite 分离；
`LANGGRAPH_STRICT_MSGPACK=true`，LangSmith tracing 默认关闭。当前 SQLite saver 面向单 API
实例，多副本部署应切换为 Postgres checkpointer。

## Citation 与 Evidence Graph

模型只能返回 `E1`、`E2` 等本次证据编号。后端会重新解析：

1. Evidence 是否属于本次候选集。
2. Section 是否存在，内容哈希是否一致。
3. Quote 是否能在原始 Section 中定位。
4. 根因、动作和风险结论是否包含文档证据。
5. 无证据的主要结论是否已降级为推测。

Citation 保存来源 URL、Anchor、版本、Commit、许可证、内容哈希及 Quote Offset。Evidence Graph 仅从校验后的记录构建。

## 评测

数据格式定义在 `eval/datasets/schema.json`，示例 JSONL 是用于替换真实 `section_id/commit_sha` 的启动模板，不应直接计入发布指标。

离线预测文件格式：

```json
{"id":"case-id","ranked_section_ids":["sec_..."],"answer":"...","claims":[],"citations":[],"elapsed_ms":1200}
```

运行：

```bash
python scripts/run_evaluation.py eval/datasets/production.jsonl eval/predictions.jsonl \
  --api-key "$CLOUD_DIAG_API_KEY"
cloud-diag-eval eval/datasets/production.jsonl eval/predictions.jsonl --output metrics.json
```

内置指标：Recall@5/10/20、MRR@10、nDCG@10、主要 Claim 引用覆盖率、Citation 可解析率、引用正确率、推测标注准确率和术语保留率。安装 `.[eval]` 后可通过 `ragas_adapter.py` 运行 Faithfulness、Context Precision 和 Context Recall。

A/B 分桶使用实验 Salt 与 Subject ID 的 SHA-256，SQLite 只保存再次哈希后的 Subject Key，确保稳定分组而不保存调用方原始标识。推荐离线消融顺序：

1. LightRAG mix 基线。
2. 加双语 Rewrite。
3. 加 BM25、RRF、融合后 Rerank。
4. 加深度路由和 LangGraph Agentic RAG。
5. 加 Citation Validator 与 Evidence Graph。

`POST /api/v1/baselines/lightrag` 提供 LightRAG-only 对照组，直接启用其内置 Reranker、生成与 References；完整链路则使用 `/query/data`，在 BM25/RRF 之后只做一次最终 Rerank。

## 测试和质量检查

```bash
pytest -q
ruff check src tests scripts extensions
mypy
cd web && npm run typecheck && npm run build
```

测试包括上游源码摘要、补丁零 fuzz 应用、原生扩展握手、规范化、FTS5、双语 Rewrite、RRF、LangGraph 循环与事件脱敏、Citation 追踪、LightRAG REST Contract、端到端入库/查询和评测指标。

## 已知运维边界

- SQLite 采用 WAL 和单写者模型。首版只运行一个写入实例；只读查询可后续拆分。
- 修改 Embedding 模型、维度或前缀必须创建新索引并重建，不能与旧索引混用。
- Chunk 策略修改仅影响新文档；旧文档需要按不可变来源版本重新索引。
- LightRAG REST 升级前必须运行 `test_lightrag_contract.py` 和垂直评测，不直接跟随 `main`。
- RAGAS 或 LLM Judge 不能代替人工 Citation 审核；发布门槛应同时包含抽样复核。

## 许可证

项目代码采用 Apache-2.0。导入语料保持其原许可证，每个 Source Version 独立记录许可证标识和链接。
