请参阅以只读方式挂载的 [`configMap`](/zh-cn/docs/concepts/storage/volumes/#configmap)、
[`secret`](/zh-cn/docs/concepts/storage/volumes/#secret)、
[`downwardAPI`](/zh-cn/docs/concepts/storage/volumes/#downwardapi)
和 [`projected`](/zh-cn/docs/concepts/storage/volumes/#projected) 卷。

自 Kubernetes v1.10 起，这些卷类型始终是只读的，无法选择其它模式。
