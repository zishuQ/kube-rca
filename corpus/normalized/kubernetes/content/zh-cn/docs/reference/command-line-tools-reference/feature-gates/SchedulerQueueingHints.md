启用调度器的[排队提示](/zh-cn/docs/concepts/scheduling-eviction/scheduling-framework/#queueinghint)，
有助于减少无效的重新排队。调度器会在集群中发生可能导致 Pod 被重新调度的变化时，尝试重新进行 Pod 的调度。
排队提示是一些内部信号，用于帮助调度器基于先前的调度尝试来筛选集群中与未调度的 Pod 相关的变化。
