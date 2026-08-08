在 Kubernetes 中 **亲和性（affinity）** 是一组规则，它们为调度程序提供在何处放置 Pod 提示信息。

亲和性有两种：

* [节点亲和性](/zh-cn/docs/concepts/scheduling-eviction/assign-pod-node/#node-affinity)
* [Pod 间亲和性](/zh-cn/docs/concepts/scheduling-eviction/assign-pod-node/#inter-pod-affinity-and-anti-affinity)

这些规则是使用 Kubernetes （label）
和 
中指定的定义的，
这些规则可以是必需的或首选的，这取决于你希望调度程序执行它们的严格程度。
