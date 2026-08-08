允许 API 客户端请求数据流，而不是获取完整的列表。
此功能可以在 `client-go` 中使用，需要在服务器上启用
[WatchList](/zh-cn/docs/reference/command-line-tools-reference/feature-gates/)
特性。如果服务器不支持 `WatchList`，客户端将自动回退为标准的 list 请求。
