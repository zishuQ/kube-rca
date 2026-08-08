Kubernetes 中的抢占逻辑通过驱逐
上的低优先级 
来帮助悬决的 Pod 找到合适的节点。

如果一个 Pod 无法调度，
调度器会尝试[抢占](/zh-cn/docs/concepts/scheduling-eviction/pod-priority-preemption/#preemption)较低优先级的
Pod，以使得悬决的 Pod 有可能被调度。
