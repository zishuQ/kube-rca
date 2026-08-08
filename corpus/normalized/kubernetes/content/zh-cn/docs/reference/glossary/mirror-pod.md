镜像 Pod（Mirror Pod）是被 
用来代表 的
 对象。

当 kubelet 在其配置中发现一个静态容器时，
它会自动地尝试在 Kubernetes API 服务器上为它创建 Pod 对象。
这意味着 pod 在 API 服务器上将是可见的，但不能在其上进行控制。

（例如，删除镜像 Pod 也不会阻止 kubelet 守护进程继续运行它）。
