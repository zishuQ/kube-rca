状况（Condition）是 Kubernetes 资源状态（status）中的一个字段，用于描述该资源的当前状态。

状况为 Kubernetes 组件提供了标准化的方式来传达资源的状态。每个状况包含一个 `type`（类型）、
一个 `status`（状态，取值为 True、False 或 Unknown），以及可选的 `reason`（原因）和 `message`（消息）
字段来提供额外细节。例如，Pod 可能拥有 `Ready`、`ContainersReady` 或 `PodScheduled` 等状况。
