启用旧版的写入机制，以在 kubelet
检测到[重启](/zh-cn/docs/concepts/workloads/pods/pod-lifecycle/#kubelet-restarts)后更新容器的
`ready` 状态。

此特性门控的引入是为了允许你将行为恢复到以前使用的默认值。
如果你对默认行为感到满意，则无需启用此特性门控。
