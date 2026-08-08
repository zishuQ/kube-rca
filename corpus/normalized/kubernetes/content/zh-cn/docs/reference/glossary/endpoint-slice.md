EndpointSlices 跟踪后端端点的 IP 地址。
EndpointSlices 通常与某个  关联，
后端端点通常表示 。

一个 Service 可以由多个 Pod 支撑。Kubernetes 使用与该 Service 关联的一组 EndpointSlice
来表示这些支撑 Service 的端点。这些支撑的端点通常是集群中运行的 Pod，但并非总是如此。

控制平面通常为你自动管理 EndpointSlice。
EndpointSlice 可以手动定义给没有指定的
。
