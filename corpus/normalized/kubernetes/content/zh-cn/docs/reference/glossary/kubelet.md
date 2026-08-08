`kubelet` 会在集群中每个上运行。
它保证都运行在
 中。

[kubelet](/zh-cn/docs/reference/command-line-tools-reference/kubelet/)
接收一组通过各类机制提供给它的 PodSpec，确保这些 PodSpec 中描述的容器处于运行状态且健康。
kubelet 不会管理不是由 Kubernetes 创建的容器。
