`import "k8s.io/api/core/v1"`

LocalObjectReference 包含足够的信息，可以让你在同一命名空间（namespace）内找到引用的对象。

<hr>

- **name** (string)

  被引用者的名称。该字段实际上是必需的，但由于向后兼容性允许为空。
  这种类型的实例如果此处具有空值，几乎肯定是错误的。
  更多信息：https://kubernetes.io/zh-cn/docs/concepts/overview/working-with-objects/names/#names。
