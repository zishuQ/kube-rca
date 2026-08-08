启用检测来自 
的 kubelet CGroup 驱动配置选项。
此特性门控现已对所有集群开启。然而，它仅在有支持 `RuntimeConfig`
CRI 调用的 CRI 容器运行时的节点上工作。如果 CRI 支持此特性，
kubelet 将忽略 `cgroupDriver` 配置设置（或已弃用的 `--cgroup-driver` 命令行参数）。
如果容器运行时不支持它，则 kubelet 将回退到使用通过 `cgroupDriver` 配置设置进行配置的驱动。
kubelet 将在 Kubernetes 1.36 中停止回退到此配置。因此，用户必须升级其 CRI 容器运行时到支持
`RuntimeConfig` CRI 调用的版本。管理员可以使用指标
`kubelet_cri_losing_support` 来查看集群中是否有节点将在 1.36 版本中失去支持。
以下 CRI 版本支持此 CRI 调用：

* containerd：在 v2.0.0 版本中添加了对此特性的支持
* CRI-O：在 v1.28.0 版本中添加了对此特性的支持

详情参见[配置 CGroup 驱动](/zh-cn/docs/tasks/administer-cluster/kubeadm/configure-cgroup-driver/)。
