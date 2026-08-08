启用此特性门控后，kube-scheduler 使用 `.status.nominatedNodeName`
来表示 Pod 将要被绑定到哪个节点。
当 kube-scheduler 触发 Pod 抢占，或预计 WaitOnPermit 或 PreBinding
阶段耗时较长时，会设置 `.status.nominatedNodeName` 字段。

其他组件可以读取和使用 `.status.nominatedNodeName`，但不应设置它。
