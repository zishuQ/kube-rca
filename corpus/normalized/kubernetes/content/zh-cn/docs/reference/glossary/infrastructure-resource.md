提供给一个或多个的能力（CPU、内存、GPU 等），
这些能力可以供这些节点上运行的  使用。

Kubernetes 也使用**资源**这个术语来描述 。

计算机提供基础硬件设施：处理能力、存储内存、网络等。
这些资源的容量有限，每个资源具有合适的测量单位（CPU 个数、内存字节数等）。
Kubernetes 抽象出常见的[资源](/zh-cn/docs/concepts/configuration/manage-resources-containers/)分配给工作负载，
并利用操作系统的原语（例如 Linux ）
来管理的使用。

你也可以使用[动态资源分配](/zh-cn/docs/concepts/scheduling-eviction/dynamic-resource-allocation/)来自动管理复杂的资源分配。
