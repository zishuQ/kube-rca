表示特定的 Kubernetes API 的唯一方法。

组版本资源（Group Version Resource，GVR）指定了与访问 Kubernetes 中对象的特定 id 相关联的 API 组、API
版本和**资源**（URI 中显示的对象类别的名称）。GVR 允许你定义和区分不同的 Kubernetes 对象，
并指定了一种访问对象的方式，即使在 API 发生变化时这也是一种稳定的访问方式。

在本用法中，**资源**指的是 HTTP 资源。因为某些 API 是命名空间化的，因此
GVR 可能不会引用特定的
