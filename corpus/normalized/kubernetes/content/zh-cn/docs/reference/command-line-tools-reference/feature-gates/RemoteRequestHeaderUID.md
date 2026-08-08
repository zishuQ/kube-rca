允许 API 服务器通过请求头身份认证来接受 UID（用户 ID）。
在 `kube-apiserver` 的 API 聚合器将请求转发到提供聚合 API 的服务器时，
`kube-apiserver` 的 API 聚合器也将通过标准请求头添加 UID。
