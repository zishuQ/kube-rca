启用在 client-go 中使用在处理事件时解锁的 FIFO 队列。
如果未启用，队列会在处理事件的整个过程中持有锁，这可能会在高吞吐量场景中出现性能问题。
此特性门控可以在 kube-controller-manager 和任何基于 client-go 的控制器中切换。

只有在同时启用了
[AtomicFIFO](/zh-cn/docs/reference/command-line-tools-reference/feature-gates/#AtomicFIFO)
特性门控的情况下，才能启用此特性门控。
