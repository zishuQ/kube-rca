启用跟踪 [Job](/zh-cn/docs/concepts/workloads/controllers/job/)
完成情况，而非总是从集群剩余 Pod 获取信息来判断完成情况。
Job 控制器使用 Pod 终结器（finalizers）和 Job 状态中的一个字段
来跟踪已完成的 Pod 以计算完成度。
