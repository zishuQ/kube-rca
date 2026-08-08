允许 kubelet 在 Pod 的 `.status` 中设置 `observedGeneration`，并允许其他组件在 Pod 状况中设置
`observedGeneration`。此特性允许反映在记录总体状态或某些特定状况时 Pod 的 `metadata.generation`。
存储 `observedGeneration` 有助于回避与**丢失更新**关联的风险。
