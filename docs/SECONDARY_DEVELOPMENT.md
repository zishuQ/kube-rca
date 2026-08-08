# LightRAG 二次开发说明

## 源码在哪里

本工程不是只依赖远端 LightRAG 服务或 PyPI wheel。完整上游源码位于：

```text
third_party/LightRAG/
```

它固定在 `v1.5.5`、Commit
`22ea2d0cbfa2b7002aa118bd0bf1780a69d489bc`，原始 Git tree 为
`6965eff8e5b461b38920ae107d871375e10e625e`。`versions.lock.json` 还记录了
去除 `.git` 后全部交付文件的稳定 SHA-256，容器构建时会重新计算并拒绝不一致源码。

## 二开边界

| 路径 | 归属 | 用途 |
|---|---|---|
| `third_party/LightRAG` | 上游基线 | 完整 LightRAG 源码，可直接阅读和调试 |
| `patches/lightrag` | 最小上游补丁 | 只增加 API 扩展入口，不修改索引或检索算法 |
| `extensions/cloud_native_lightrag` | LightRAG 原生扩展 | 注册能力握手与版本就绪接口 |
| `src/cloud_diag` | 产品二开层 | 预处理、双语融合、RRF、Planner、Citation、Evidence Graph、评测 |
| `web` | 产品前端 | 中文诊断与证据关系图 |

容器构建顺序如下：

1. 校验仓内 LightRAG 源码摘要；
2. 校验并按 `patches/lightrag/series` 应用补丁；
3. 从修改后的本地源码安装 `lightrag-hku[api]`；
4. 安装 `cloud-native-lightrag-extension` entry point；
5. 启动标准 `lightrag-server`。

运行中的 LightRAG 新增两个受原生 API Key/JWT 保护的接口：

- `GET /cloud-native/v1/capabilities`
- `GET /cloud-native/v1/ready`

应用层 `/ready` 会校验 LightRAG 版本、Commit 和扩展版本，防止误连到普通或不兼容的
LightRAG Server。

## 为什么业务能力仍在独立层

LightRAG 的图构建、向量索引、Chunker、Query modes、Reranker 和 References 均直接复用。
云原生结构解析、SQLite FTS5、中英文 Query Rewrite、RRF、受限 Planner 和答案级证据图
不是通用 LightRAG 核心职责，因此作为独立、可测试的二开模块实现。这既是二次开发，
也避免把垂直逻辑硬编码进上游 `operate.py` 或 `lightrag.py`。

## 升级上游

1. 在临时分支检出目标 tag/Commit 到 `third_party/LightRAG`；
2. 更新 `versions.lock.json` 中的版本、Commit、Git tree 和 vendor digest；
3. 逐个重放 `patches/lightrag/series`，出现 fuzz 或冲突即停止；
4. 核对 `/documents/texts`、`/query/data`、`/query` 的 Pydantic 契约；
5. 运行根工程测试、LightRAG 相关测试、垂直检索评测和 Citation 抽样；
6. 只有指标及兼容性门槛全部通过后才更新 Compose 构建参数。

若必须修改 LightRAG 本体，新增一个独立补丁并加入 `series`，不要直接覆盖上游文件且不留
差异记录。核心索引或检索算法变更还必须增加与 LightRAG-only 基线的消融实验。
