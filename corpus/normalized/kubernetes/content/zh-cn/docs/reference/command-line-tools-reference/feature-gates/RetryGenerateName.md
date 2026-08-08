当 要生成[名称](/zh-cn/docs/concepts/overview/working-with-objects/names/#names)时，
允许重试对象创建。

当此特性被启用时，如果控制平面检测到与某个现有对象存在名称冲突，
则使用 `generateName` 的请求将被自动重试，最多重试 8 次。
