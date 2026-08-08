当 `AuthorizePodWebsocketUpgradeCreatePermission` 特性门控为 `true`，  
即使通过 WebSocket 触发 Pod 子资源的创建，客户端也必须具有**创建** Pod 子资源的权限。

针对子资源 `pods/exec`、`pods/attach` 和 `pods/portforward` 的连接都会发生连接升级请求。
此特性门控修复了由协议转换引起的安全漏洞：SPDY 请求使用 HTTP `POST`
（自然对应 **create** RBAC 权限），而 WebSocket 协议在握手阶段需要 HTTP `GET` 请求。
为纠正此缺陷，现在系统会实施一项合成的 RBAC 检查，以确保 WebSocket 升级严格遵从
**create** 权限，匹配现有 SPDY 安全模型。

如果你有当前客户端或定制工具链依赖于之前的行为，特别是如果它们通过 WebSocket
连接但没有 **create** RBAC 权限，你可能希望禁用此特性门控。
