PriorityClass 是针对应分配给此类别 Pod 的调度优先级而命名的一种类别。

[PriorityClass](/zh-cn/docs/concepts/scheduling-eviction/pod-priority-preemption/#how-to-use-priority-and-preemption)
是用于 Pod 的一个非命名空间对象，负责将某个名称映射到一个整数优先级。
此名称在 `metadata.name` 字段中指定，优先级值在 `value` 字段中指定。
优先级范围从 -2147483648 到 1000000000（包含边界值）。
值越大，优先级越高。
