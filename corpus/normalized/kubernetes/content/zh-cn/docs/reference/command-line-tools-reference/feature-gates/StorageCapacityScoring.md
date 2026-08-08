特性门控 `VolumeCapacityPriority` 在 v1.32 中用于支持静态制备的存储。
从 v1.33 开始，新的特性门控 `StorageCapacityScoring` 取代了旧的 `VolumeCapacityPriority` 特性门控，
并增加了对动态制备存储的支持。当 `StorageCapacityScoring` 被启用时，
kube-scheduler 中的 VolumeBinding 插件得到了扩展，可以基于每个节点上的存储容量对 Node 进行评分。
此特性适用于已支持[存储容量](/zh-cn/docs/concepts/storage/storage-capacity/) 的
CSI 卷，包括由 CSI 驱动所支持的本地存储。
