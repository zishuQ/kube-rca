如果 CSI 驱动程序支持，则通过 NodeStageVolume
和 NodePublishVolume CSI 调用传递 `fsGroup`，
委托驱动来应用 Pod 的 `securityContext` 中的 `fsGroup`。
