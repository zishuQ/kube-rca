# 模型 Provider Gateway

应用 `0.3.0` 新增独立 Provider Gateway，不把模型选择耦合进 LightRAG 核心。

## 已实现适配

| Adapter | 适用 Provider | 接口 |
|---|---|---|
| `openai_responses` | OpenAI | `/v1/responses`，请求强制 `store: false` |
| `openai_compatible` | DeepSeek、Volcengine Ark、LiteLLM、vLLM、以及提供兼容 API 的国内服务 | `/chat/completions` |

OpenAI 当前建议新项目使用 Responses API，Chat Completions 仍受支持：
[OpenAI 官方迁移指南](https://developers.openai.com/api/docs/guides/migrate-to-responses)。DeepSeek
官方给出的 OpenAI-compatible base URL 是 `https://api.deepseek.com`，当前模型为
`deepseek-v4-flash`、`deepseek-v4-pro`：
[DeepSeek Quick Start](https://api-docs.deepseek.com/)。本项目使用 Chat Completions 适配
DeepSeek，因此两种模型均可配置；旧的 `deepseek-chat`、`deepseek-reasoner` 不写入示例配置。

LiteLLM 可作为可选的外部统一代理，本应用无需安装其 Python 包，只需把
`openai_compatible.base_url` 指向 LiteLLM Proxy。这样能在需要大量 Provider、预算路由或统一
审计时扩展，同时避免把 LiteLLM 变成应用运行时硬依赖。

## 角色与故障转移

当前角色包括：

- `answer`：基于已检索证据生成结构化中文诊断；
- `rewrite`：生成中英文检索变体，不回答问题。
- `planner`：只在 Deep 路由中返回一个白名单检索动作；
- `summary`：可选的离线 section 总结，不参与 LightRAG 本地 Embedding 请求。

每个角色最多三个 Target；每个 Provider 最多重试两次。只有网络错误、超时、429 和 5xx 等
临时错误会重试，然后按配置顺序 fallback。Fast 路由不调用 Planner；Deep 路由最多使用
`planner.deep_agent_calls` 次结构化规划调用，非法动作自动退回固定策略。
Embedding/Reranker 仍由 LightRAG Server 和独立 Reranker endpoint 管理。

### Volcengine Ark 规划与可选总结

方舟的 OpenAI-compatible 地址是 `https://ark.cn-beijing.volces.com/api/v3`，模型字段填你创建的
接入点 ID（例如 `ep-20260806195706-892t8`）。项目使用 `Authorization: Bearer $ARK_API_KEY`，
不需要把方舟 Python SDK 加入容器；SDK 示例中的 AK/SK 方式与该兼容接口是两套鉴权方式。
密钥只放在运行环境或 Secret 中，不能写入 YAML。

Deep 检索规划使用 `planner` role，每次只返回一个白名单动作。默认配置使用方舟接入点，
只在复杂问题上调用，最多 3 次。它不返回思维链，也不读取整库，只接收查询变体和少量
检索结果预览。

`summary` role 和 `section_summaries` sidecar 是可选功能，不是向量化或诊断的前置条件。
当前默认诊断不会调用逐 section 总结。只有确实需要离线摘要时，才显式运行下面的脚本：

```bash
# 把 ARK_API_KEY=你的方舟 API Key 写入项目根目录 .env
uv run python scripts/import_official_corpus.py --product kubernetes \
  --skip-lightrag --database data/cloud_diag.sqlite3
uv run python scripts/summarize_sections.py --database data/cloud_diag.sqlite3 --workers 1
```

再在另一个终端执行不带 `--skip-lightrag` 的导入命令即可并行构建向量。总结任务可安全重跑，
但不建议对全量 chunk 执行；优先使用规则元数据，或只对最终命中的少量候选批量总结。
它按 section 内容哈希跳过已有成功记录（切换 Ark endpoint 后也会复用），并对标题和正文完全
相同的 section 合并一次请求；
`--force` 才会全部重算。原文、FTS、引用和向量索引
不会被总结覆盖。

Compose 场景不需要 `source .venv`；API 镜像会自动加载已注入的环境变量。Compose 的 SQLite
在 `app-data` 命名卷中，宿主机 `data/` 是另一份数据库，不能混用。先导入 SQLite，再在两个
终端分别启动总结和向量任务：

```bash
docker compose run --rm --no-deps \
  -v "$PWD/corpus:/app/corpus:ro" \
  -v "$PWD/scripts:/app/scripts:ro" \
  api python /app/scripts/import_official_corpus.py \
  --database /app/data/cloud_diag.sqlite3 --skip-lightrag

# 终端 A：ARK_API_KEY 从项目根目录 .env 自动加载
docker compose run --rm --no-deps \
  -v "$PWD/scripts:/app/scripts:ro" \
  -v "$PWD/configs:/app/configs:ro" \
  -v "$PWD/src:/app/src:ro" \
  api python /app/scripts/summarize_sections.py \
  --config /app/configs/app.example.yaml \
  --database /app/data/cloud_diag.sqlite3 --workers 1 --progress-every 10

# 终端 B：当前 LIGHTRAG_NETWORK_MODE=host 时使用 host.docker.internal
docker compose run --rm --no-deps \
  -v "$PWD/corpus:/app/corpus:ro" \
  -v "$PWD/scripts:/app/scripts:ro" \
  -v "$PWD/src:/app/src:ro" \
  api python /app/scripts/import_official_corpus.py \
  --database /app/data/cloud_diag.sqlite3 \
  --lightrag-url http://host.docker.internal:9621 \
  --lightrag-timeout 120 --lightrag-retries 3
```

如果使用 Compose bridge 网络，把最后一个地址改为 `http://lightrag:9621`。导入器会输出
文档和批次进度；另开终端可查看 LightRAG 实际向量状态：

```bash
docker compose run --rm --no-deps \
  -v "$PWD/scripts:/app/scripts:ro" \
  -v "$PWD/src:/app/src:ro" \
  api python /app/scripts/show_progress.py \
  --database /app/data/cloud_diag.sqlite3 \
  --lightrag-url http://host.docker.internal:9621 --watch --interval 5
```

总结脚本会输出 `[summary 已完成/总 section]` 进度；最终 `requests` 是去重后的实际方舟请求数。

每次模型调用记录 Role、Provider、Model、成功/失败、错误码、耗时、Token 和是否 fallback。
不保存提示正文、Provider 返回正文、`reasoning_content` 或 Responses reasoning item。

## 配置

完整示例在 [`configs/app.example.yaml`](../configs/app.example.yaml)。密钥只引用环境变量：

```yaml
model_gateway:
  providers:
    openai:
      adapter: openai_responses
      base_url: https://api.openai.com/v1
      api_key_env: OPENAI_API_KEY
      max_retries: 1
    deepseek:
      adapter: openai_compatible
      base_url: https://api.deepseek.com
      api_key_env: DEEPSEEK_API_KEY
      supports_json_mode: true
      max_retries: 1
    ark:
      adapter: openai_compatible
      base_url: https://ark.cn-beijing.volces.com/api/v3
      api_key_env: ARK_API_KEY
      supports_json_mode: true
      extra_headers:
        x-is-encrypted: "true"
      max_retries: 2
  roles:
    answer:
      targets:
        - provider: openai
          model: gpt-5.6-terra
          reasoning_effort: low
        - provider: deepseek
          model: deepseek-v4-flash
          reasoning_effort: low
    rewrite:
      targets:
        - provider: openai
          model: gpt-5.6-luna
          reasoning_effort: none
    planner:
      targets:
        - provider: ark
          model: ep-20260806195706-892t8
          max_output_tokens: 600
```

`api_key_env` 仅允许大写环境变量名。`base_url` 必须是 HTTP(S)，并拒绝内嵌账号、密码、query
和 fragment。OpenAI/DeepSeek 的密钥分别通过 `OPENAI_API_KEY`、`DEEPSEEK_API_KEY` 注入；
生产环境应改用 Docker Secret、Kubernetes Secret 或云厂商 Secret Manager。

0.2.x 的 `llm` 配置仍兼容：只有 `model_gateway` 没有任何 Target 时才启用，并同时服务
`answer` 和 `rewrite`。新部署不建议继续使用该模式。

## 管理 API

- `GET /api/v1/providers`：返回脱敏的 Provider、角色和模型优先级；
- `POST /api/v1/providers/{provider_id}/test`：主动调用 Provider `/models`，只返回连接状态、
  耗时以及已选模型是否可见。

两者都受应用 `X-API-Key` 保护。测试接口不返回 Provider 的完整模型清单或错误正文，防止泄露
供应商信息和上游响应细节。
