StorageClass 是管理员用来描述不同的可用存储类型的一种方法。

StorageClass 可以映射到服务质量等级（QoS）、备份策略、或者管理员任意定义的策略。
每个 StorageClass 对象包含的字段有 `provisioner`、`parameters` 和 `reclaimPolicy`。
动态制备该存储类别的时需要用到这些字段值。
通过设置 StorageClass 对象的名称，用户可以请求特定存储类别。
