表示挂接到节点上的一个或多个基础设施资源，
例如。
驱动会在集群中创建并管理 ResourceSlice。ResourceSlice
用于[动态资源分配（DRA）](/zh-cn/docs/concepts/scheduling-eviction/dynamic-resource-allocation/)。

当 
被创建时，Kubernetes 使用 ResourceSlice 找到有权限访问满足申领资源的节点。
Kubernetes 将这些资源分配给 ResourceClaim，并将对应的 Pod 调度到能够访问这些资源的节点上。
