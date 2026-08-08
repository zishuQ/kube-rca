你可以启用 `MultiCIDRServiceAllocator` 特性门控。API 服务器支持从旧的位图
ClusterIP 分配器迁移到新的 IPAddress 分配器。

API 服务器会在两个分配器上执行双重写入。此特性门控用于禁用对 ClusterIP
分配器的多余写入；如果你已经完成了机制迁移的重要阶段，可以启用此特性门控。
