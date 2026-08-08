启用 Pod 安全标准策略的放宽措施，适用于在命名空间中运行的 Pod。
你需要在集群的所有节点上统一设置此特性门控，并且必须启用 `UserNamespacesSupport` 才能使用此功能。

此特性门控不属于 Kubernetes v1.35（及更高版本）的一部分，
因为对于这些版本的 Kubernetes，如果 kubelet 请求用户命名空间，
但节点没有请求，则所有受支持的 kubelet 版本都将无法创建这一 Pod。
