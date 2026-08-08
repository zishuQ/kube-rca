以前的 Kubernetes API，在 
创建和更新期间强制执行安全限制。

PodSecurityPolicy 已于 Kubernetes v1.21 起弃用，并在 v1.25 中删除。
作为替代方案，请使用
[Pod 安全准入](/zh-cn/docs/concepts/security/pod-security-admission/)或第三方准入插件。
