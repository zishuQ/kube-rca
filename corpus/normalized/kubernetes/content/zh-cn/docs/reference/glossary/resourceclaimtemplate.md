定义一个模板，Kubernetes 可据此创建
。ResourceClaimTemplate
用于在[动态资源分配（DRA）](/zh/docs/concepts/scheduling-eviction/dynamic-resource-allocation/)中为每个
Pod 提供对一些独立、相似的资源的访问权限。

当工作负载规约中引用了 ResourceClaimTemplate 时，
Kubernetes 会基于模板自动创建 ResourceClaim 对象。
每个 ResourceClaim 都会绑定到一个特定的 Pod。
当 Pod 终止时，Kubernetes 会删除相应的 ResourceClaim。
