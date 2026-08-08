一种通用的表达式语言，其设计目标是快速执行、可移植，并且具备安全性。

在 Kubernetes 中，CEL 可用于运行查询并进行细粒度的筛选。例如，你可以将 CEL
表达式用于[动态准入控制](/zh-cn/docs/reference/access-authn-authz/extensible-admission-controllers/)，  
以筛选请求中的特定字段；也可以与[动态资源分配（DRA）](/zh-cn/docs/concepts/scheduling-eviction/dynamic-resource-allocation)结合使用，
基于特定属性选择资源。
