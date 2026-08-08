启用此特性门控会取消新激活 `kube-apiserver`、`kube-controller-manager` 和 `kubelet` 中与
`--cloud-provider` 命令行参数相关的功能。

在 Kubernetes v1.31 及更高版本中，`--cloud-provider`
的唯一有效值为空字符串（没有云驱动集成组件）或 "external"（通过独立的 cloud-controller-manager 进行集成）。
