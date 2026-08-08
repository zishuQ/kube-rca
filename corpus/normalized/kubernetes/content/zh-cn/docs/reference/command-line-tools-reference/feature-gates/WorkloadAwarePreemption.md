启用对[工作负载感知抢占](/zh-cn/docs/concepts/scheduling-eviction/workload-aware-preemption/)的支持。

启用后，如果 PodGroup 调度失败，调度器将使用工作负载感知抢占算法来选择要抢占的牺牲品，而不是默认的 Pod 抢占算法。
