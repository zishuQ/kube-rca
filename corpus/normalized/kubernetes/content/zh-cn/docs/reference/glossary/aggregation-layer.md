聚合层允许你在自己的集群上安装额外的 Kubernetes 风格的 API。

当你配置了
来[支持额外的 API](/zh-cn/docs/tasks/extend-kubernetes/configure-aggregation-layer/)，
你就可以在 Kubernetes API 中增加 `APIService` 对象来"申领（Claim）"一个 URL 路径。
