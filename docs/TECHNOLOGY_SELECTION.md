# 存储、Embedding 与 Reranker 技术选型

本文对应应用 `0.3.0`、LightRAG `v1.5.5`（Commit
`22ea2d0cbfa2b7002aa118bd0bf1780a69d489bc`），信息核对日期为 2026-07-31。

## 先明确边界

系统有两张不同的“图”：

- LightRAG Knowledge Graph 是跨文档实体/关系检索索引，由 LightRAG 的
  `GRAPH_STORAGE` 保存。
- Answer Evidence Graph 是单次答案中 `Claim -> Evidence -> Source` 的可验证关系，当前保存在
  应用 SQLite 的 `evidence_nodes`、`evidence_edges`、`claims` 和 `citations` 表。它不需要 Neo4j，
  也不保存思维链。

应用不自行实现向量索引或知识图谱检索。LightRAG 继续拥有 KV、Vector、Graph、Doc Status
四类存储接口，产品层只通过 REST API 集成。

## 系统实际需要保存什么

| 数据 | 当前实现 | 是否必须 | 生产关注点 |
|---|---|---:|---|
| 来源 URL、语言、版本、Commit SHA、许可证、内容哈希 | SQLite | 是 | 备份、不可变版本、唯一约束 |
| 规范化 Section、中英对齐、FTS5/BM25 | SQLite + FTS5 | 是 | 当前为 WAL 单写者，只部署一个写 API 实例 |
| 查询运行、检索命中、Citation、Evidence Graph、评测/A-B | SQLite | 是 | Incident 原文默认脱敏且不持久化 |
| LightRAG LLM Cache、Chunk、文档信息 | `KV_STORAGE` | 是 | 开发可用 JSON；生产建议 PostgreSQL |
| Entity/Relation/Chunk Vector | `VECTOR_STORAGE` | 是 | 维度、模型、前缀必须在建索引前固定 |
| LightRAG 实体关系图 | `GRAPH_STORAGE` | 是 | 图遍历吞吐高时优先专用图数据库 |
| LightRAG 索引任务状态 | `DOC_STATUS_STORAGE` | 是 | 多实例 Writer 必须使用共享外部存储 |
| 原始官方文档快照 | 当前由导入方保管；建议 S3/MinIO | 推荐 | Object Lock、版本化、内容哈希校验 |
| API Key | 环境变量/Secret | 是 | 不进入 YAML、浏览器、SQLite 或日志 |

LightRAG 1.5.5 的四类存储及受支持实现可在仓内固定文档
[`third_party/LightRAG/docs/ProgramingWithCore.md`](../third_party/LightRAG/docs/ProgramingWithCore.md)
核对。修改 Embedding 模型、维度、非对称模式或 query/document prefix 必须清理对应 Workspace
并全量重建；LightRAG 的固定版本文档也明确要求索引与查询使用相同设置。

## 存储组合建议

| 场景 | 应用/BM25 | LightRAG KV + Doc Status | Vector | Graph | 结论 |
|---|---|---|---|---|---|
| 本机开发/演示 | SQLite FTS5 | JSON | NanoVector | NetworkX | 零外部依赖，只允许开发 |
| POC/小规模生产，单应用 Writer | SQLite FTS5 | PostgreSQL | PGVector | PGGraph + Apache AGE | 一个外部数据库，运维最简单，作为首选起点 |
| 中等规模、图检索重要 | SQLite FTS5 | PostgreSQL | Qdrant | Neo4j | 隔离扩缩容，检索和图遍历性能更可控 |
| 超大向量规模或已有 Milvus 平台 | SQLite FTS5 | PostgreSQL | Milvus | Neo4j | 能力强但组件多，只在压测证明需要时采用 |
| 团队已有 MongoDB/OpenSearch 平台 | SQLite FTS5 | 同一现有平台 | 同一现有平台 | 同一现有平台 | LightRAG 支持，但应以现有运维能力和垂直评测结果决定 |

首选起点是“SQLite FTS5 + LightRAG 统一 PostgreSQL”。LightRAG 1.5.5 文档要求 PostgreSQL
16.6 或更高版本，并依赖 pgvector 与 Apache AGE。优点是数据库数量最少；代价是 AGE 图性能通常
不如专用图数据库，仓内 LightRAG 文档也在高性能图场景推荐 Neo4j。

当图遍历或向量检索需要独立扩缩容时，升级为“PostgreSQL（KV/Doc Status）+ Qdrant
（Vector）+ Neo4j（Graph）”。LightRAG 的 Qdrant 实现使用 payload 按 Workspace 隔离；这也
符合 [Qdrant 官方多租户建议](https://qdrant.tech/documentation/manage-data/multitenancy/)。Qdrant
支持分片和副本，但是否需要集群必须由实际容量、QPS 和可用性目标决定。Neo4j 的集群读扩展采用
Primary/Secondary 拓扑，集群能力和许可证成本需一起评估，见
[Neo4j 官方集群文档](https://neo4j.com/docs/operations-manual/current/clustering/introduction/)。

Redis 只建议作为可丢弃缓存或锁服务，不作为来源、Citation、评测或 Evidence Graph 的唯一真相源。

### LightRAG 存储变量

统一 PostgreSQL：

```dotenv
LIGHTRAG_KV_STORAGE=PGKVStorage
LIGHTRAG_DOC_STATUS_STORAGE=PGDocStatusStorage
LIGHTRAG_VECTOR_STORAGE=PGVectorStorage
LIGHTRAG_GRAPH_STORAGE=PGGraphStorage
POSTGRES_HOST=postgres
POSTGRES_PORT=5432
POSTGRES_DATABASE=rag
POSTGRES_USER=lightrag
POSTGRES_PASSWORD=use-a-secret
```

专用 Vector/Graph：

```dotenv
LIGHTRAG_KV_STORAGE=PGKVStorage
LIGHTRAG_DOC_STATUS_STORAGE=PGDocStatusStorage
LIGHTRAG_VECTOR_STORAGE=QdrantVectorDBStorage
QDRANT_URL=http://qdrant:6333
QDRANT_API_KEY=use-a-secret
LIGHTRAG_GRAPH_STORAGE=Neo4JStorage
NEO4J_URI=neo4j://neo4j:7687
NEO4J_USERNAME=neo4j
NEO4J_PASSWORD=use-a-secret
NEO4J_DATABASE=neo4j
```

不要同时启动使用不同 LightRAG 版本、却写入相同 Workspace 的 Writer。升级前应停掉旧 Writer，
执行 REST Contract 测试和垂直检索回归，再启动新版本。

## Embedding 选型

Embedding 由 LightRAG Server 调用，不由产品 Provider Gateway 生成。这样能保证索引和查询完全
使用同一模型配置，也避免复制 LightRAG 已有绑定。

| 方案 | 维度/长度 | 中英能力 | 部署与成本 | 建议 |
|---|---|---|---|---|
| `BAAI/bge-m3` | 1024 / 8192 tokens | 100+ 语言 | 可本地部署，资源适中 | 当前自托管默认首选 |
| `Qwen3-Embedding-0.6B` | 1024 / 32K | 100+ 语言 | Apache-2.0；GPU 推理更合适 | 和 BGE-M3 在垂直集上 A/B 后决定 |
| `Qwen3-Embedding-4B/8B` | 2560/4096 / 32K | 100+ 语言 | 显存、吞吐成本明显更高 | 质量优先且有 GPU 预算时评估 |
| OpenAI `text-embedding-3-small` | 1536 / 8192 | 多语言 | SaaS，接入最简单 | 快速上线与成本优先 |
| OpenAI `text-embedding-3-large` | 3072 / 8192，可降维 | 多语言 | SaaS，成本/存储更高 | 云服务质量优先；先测试 1024/1536 降维 |

`bge-m3` 官方模型卡说明其支持 100+ 语言、1024 维和最长 8192 tokens：
[BAAI/bge-m3](https://huggingface.co/BAAI/bge-m3)。Qwen 官方说明 Qwen3 Embedding/Reranker
有 0.6B、4B、8B 三档、支持 100+ 语言和自定义维度：
[Qwen3 Embedding](https://qwenlm.github.io/blog/qwen3-embedding/)。OpenAI 当前 Embedding
文档给出的默认维度为 small 1536、large 3072，并支持 `dimensions` 降维：
[OpenAI Embeddings](https://developers.openai.com/api/docs/guides/embeddings)。

截至核对日期，[DeepSeek 官方 API Reference](https://api-docs.deepseek.com/api/deepseek-api/)
未提供 Embeddings endpoint，因此 DeepSeek 适合
本系统的生成/Rewrite，不应作为当前 Embedding 方案。若后续官方增加接口，仍需建立新 Workspace
做全量重建和 A/B，而不能直接切换现有索引。

### Embedding 不可变元数据

每个索引版本至少记录：

- Provider、模型 ID、模型 revision/镜像 digest；
- 输出维度、最大输入长度、归一化方式、距离度量；
- symmetric/asymmetric、query prefix、document prefix、provider task 参数；
- Chunk policy 版本、语料 snapshot hash、LightRAG version/commit；
- 建索引时间和 Workspace。

任何一项影响向量语义或维度的配置变化，都创建新 Workspace 并全量重建，验证后再切流。

## Reranker 选型

首版保留 `BAAI/bge-reranker-v2-m3`：模型卡将其定位为易部署的多语言 Reranker，适合中英文，
参见 [BAAI 官方模型卡](https://huggingface.co/BAAI/bge-reranker-v2-m3)。若有 GPU，可加入
`Qwen3-Reranker-0.6B` 作为挑战组；Qwen 官方公布的自测中它在多项检索集上优于 BGE，但发布
决策必须以本项目 Kubernetes 中英文垂直评测为准。

Reranker 位于 BM25 + LightRAG + RRF 之后，只处理 Top-N 候选。它可以替换而不重建向量索引，
但需比较 Recall@K、MRR、nDCG、端到端 Citation 正确率、P95 延迟和单请求成本。

## 做最终选型前需要的输入

请给出以下六项，才能从“默认建议”落到容量和部署清单：

1. 预计语料文件数、Chunk 总量和月增量；
2. 峰值查询 QPS、导入并发、P95/P99 延迟目标；
3. 是否要求多可用区、RPO/RTO、在线滚动升级；
4. 租户数和隔离级别（逻辑 Workspace、独立库或物理集群）；
5. 是否可出公网、数据驻留要求、可用 GPU 型号与数量；
6. 团队现有 PostgreSQL/Qdrant/Milvus/Neo4j/OpenSearch 运维能力及云厂商。

在这些信息缺失时，项目默认采用：开发环境本地存储；第一阶段生产采用单应用 Writer 的
SQLite FTS5 + LightRAG 统一 PostgreSQL；Embedding 先用 `bge-m3` 与
`text-embedding-3-small` 做 A/B；Reranker 使用 `bge-reranker-v2-m3`。
