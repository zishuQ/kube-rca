为所有对象和集合将 `.metadata.selfLink` 字段设置为空（空字符串）。
此字段自 Kubernetes v1.16 版本以来已被弃用。
当此特性被启用时，`.metadata.selfLink` 字段仍然是 Kubernetes API 的一部分，但始终不设置。
