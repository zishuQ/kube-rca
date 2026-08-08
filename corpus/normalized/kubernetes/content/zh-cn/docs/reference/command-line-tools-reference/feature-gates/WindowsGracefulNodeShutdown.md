在 kubelet 中启用对 Windows 节点体面关闭的支持。
在系统关闭期间，kubelet 将尝试检测关闭事件并体面终止节点上正运行的 Pod。
细节参见[体面节点关闭](/zh-cn/docs/concepts/architecture/nodes/#graceful-node-shutdown)。
