应用运行前必须先运行完成的一个或多个 Init 容器。

Init 容器像常规应用容器一样，只有一点不同：Init 容器必须在应用容器启动前运行完成。
Init 容器的运行顺序：一个 Init 容器必须在下一个 Init 容器开始前运行完成。

与不同，Init 容器在 Pod 启动后不会继续运行。

有关更多信息，请阅读 [Init 容器](/zh-cn/docs/concepts/workloads/pods/init-containers/)。
