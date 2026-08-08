此特性使 kube-apiserver 能够将资源请求代理到另一个对等 API 服务器。

当集群中多个 API 服务器在运行不同版本 Kubernetes 时，
此特性可以确保请求由正确的
API 服务器处理。

MVP 默认被禁用，可以在 启动时通过启用名为
`UnknownVersionInteroperabilityProxy` 的[特性门控](/zh-cn/docs/reference/command-line-tools-reference/feature-gates/)来激活。
