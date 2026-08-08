此特性门控存在于 Kubernetes API 服务器和控制器管理器中。

此特性由 kube-apiserver 使用，用于启用 ClusterTrustBundle 支持。

要在集群中使用 ClusterTrustBundle API，您需要启用此特性门控，
并且还需要使用 kube-apiserver 的 `--runtime-config`
命令行参数启用关联的 Alpha API 组。

在 Kubernetes 控制器管理器中，它用于控制为
`kubernetes.io/kube-apiserver-serving` 签名者发布
ClusterTrustBundle。
