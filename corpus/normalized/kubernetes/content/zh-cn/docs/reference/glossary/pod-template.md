这个 API 对象定义了创建  时所用的模板。
PodTemplate API 也被嵌入在工作负载管理的 API 定义中，例如
 或
。

Pod 模板允许你定义常见的元数据（例如标签，或新 Pod 名称的模板）以及 Pod 的期望状态。
[工作负载管理](/zh-cn/docs/concepts/workloads/controllers/)控制器使用 Pod 模板
（嵌入到另一个对象中，例如 Deployment 或 StatefulSet）
来定义和管理一个或多个 。
当多个 Pod 基于同一个模板时，这些 Pod 称为。
尽管你可以直接创建 PodTemplate 对象，但通常不需要这样做。
