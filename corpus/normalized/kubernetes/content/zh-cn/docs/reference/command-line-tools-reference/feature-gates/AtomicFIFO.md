一个 client-go 实现的 FIFO 队列，使用原子操作确保批量传入的事件（例如来自
ListAndWatch 调用的事件）作为单个块处理。
这与之前的实现形成对比，之前的实现会逐个处理这些事件，可能导致内部缓存与 API 服务器暂时不一致。
此特性门控可以在 kube-controller-manager 和任何基于 client-go 的控制器中切换。
