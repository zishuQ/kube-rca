当特性门控 `DisableCPUQuotaWithExclusiveCPUs` 被启用（默认）时，
Kubernetes **不会** 对使用 [Guaranteed](/zh-cn/docs/concepts/workloads/pods/pod-qos/#guaranteed)
的 Pod 强制执行 CPU 配额。

你可以通过禁用 `DisableCPUQuotaWithExclusiveCPUs` 特性门控来恢复以前的行为。
