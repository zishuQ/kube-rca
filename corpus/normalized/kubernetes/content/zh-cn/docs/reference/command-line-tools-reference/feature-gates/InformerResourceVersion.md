允许客户端在 Informer 上使用 `LastSyncResourceVersion()` 调用，
使其能够根据当前资源版本执行操作。
禁用此特性时，`LastSyncResourceVersion()` 调用会成功，但返回空字符串。
kube-controller-manager 会使用此特性进行 StorageVersionMigration。
