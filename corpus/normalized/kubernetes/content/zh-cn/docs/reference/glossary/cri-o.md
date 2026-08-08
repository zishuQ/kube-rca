该工具可让你通过 Kubernetes CRI 使用 OCI 容器运行时。

CRI-O 是  的一种实现，
使得你可以使用与开放容器倡议（Open Container Initiative；OCI）
[运行时规范](https://www.github.com/opencontainers/runtime-spec)
兼容的运行时。

部署 CRI-O 允许 Kubernetes 使用任何符合 OCI 要求的运行时作为容器运行时去运行
，
并从远程容器仓库获取 OCI 容器镜像。
