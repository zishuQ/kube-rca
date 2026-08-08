QoS 类为 Kubernetes 提供了一种将集群中的 Pod 分为几个类并做出有关调度和驱逐决策的方法。

Pod 的 QoS 类是基于 Pod 在创建时配置的计算请求和限制。
QoS 类用于制定有关 Pod 调度和驱逐的决策。Kubernetes 可以为 Pod
分配三种 QoS 类：`Guaranteed`、`Burstable` 或 `BestEffort`。
