启用在 `ResourceClaim` 或 `ResourceClaimTemplate`
中对请求[管理员访问权限](/zh-cn/docs/concepts/scheduling-eviction/dynamic-resource-allocation/#admin-access)的支持。
管理员访问权限允许访问正在使用的设备，并且可以在允许容器访问设备时启用额外的访问权限。
从 Kubernetes v1.33 开始，只有被授权在带有标签 `resource.kubernetes.io/admin-access: "true"`
（区分大小写）的命名空间中创建 `ResourceClaim` 或 `ResourceClaimTemplate` 对象的用户，
才能使用 `adminAccess` 字段。这一机制确保了非管理员用户不会滥用此特性。从 Kubernetes v1.34
开始，此标签已更新为 `resource.kubernetes.io/admin-access: "true"`。
