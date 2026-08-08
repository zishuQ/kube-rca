使 kube-scheduler 能够将动态资源分配（DRA）管理的节点可分配资源
（例如 CPU、内存和巨页）纳入其标准节点资源统计中。

启用后，DRA 驱动程序可以使用 `ResourceSlice` 设备上的 `nodeAllocatableResourceMappings` 字段，
指定其设备如何消耗节点可分配资源。
这允许调度器将这些 DRA 分配与标准 Pod 请求结合起来。
它还在 Pod API 上公开 `status.nodeAllocatableResourceClaimStatuses` 字段，
以跟踪生成的资源分配。

有关更多信息，请参阅动态资源分配文档中的
[节点可分配资源](/zh-cn/docs/concepts/scheduling-eviction/dynamic-resource-allocation/#node-allocatable-resources)。
