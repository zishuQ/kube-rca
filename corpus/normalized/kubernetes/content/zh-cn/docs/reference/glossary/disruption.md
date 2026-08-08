干扰是指导致一个或者多个  服务停止的事件。
干扰会影响依赖于受影响的 Pod 的，
例如 。

如果你作为一个集群操作人员，销毁了一个从属于某个应用的 Pod，
Kubernetes 视之为**自愿干扰（Voluntary Disruption）**。
如果由于节点故障或者影响更大区域故障的断电导致 Pod 离线，
Kubernetes 视之为**非自愿干扰（Involuntary Disruption）**。

更多信息请查阅[干扰](/zh-cn/docs/concepts/workloads/pods/disruptions/)。
