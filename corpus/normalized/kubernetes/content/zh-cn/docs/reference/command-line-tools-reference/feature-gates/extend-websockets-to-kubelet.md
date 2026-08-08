当 ExtendWebSocketsToKubelet 启用且 kubelet 节点通告支持时，
exec/attach/portforward 流量直接代理到 kubelet，而不是在 API 服务器处转换或隧道传输。
关键在于，API 服务器使用的相同流转换和隧道处理程序现在在 kubelet
中也以相同的方式设置 —— 逻辑只是更靠近容器运行时。
此特性依赖于 NodeDeclaredFeatures 升级到 Beta，以便 kubelet 能力通告在生产集群中可靠。
