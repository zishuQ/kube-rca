securityContext 字段定义 
或的特权和访问控制设置。

在一个 `securityContext` 字段中，你可以设置进程所属用户和用户组、权限相关设置。
你也可以设置安全策略（例如：SELinux、AppArmor、seccomp）。

`PodSpec.securityContext` 字段配置会应用到一个 Pod 中的所有容器。
