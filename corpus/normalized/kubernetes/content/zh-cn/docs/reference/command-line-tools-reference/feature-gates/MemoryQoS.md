使用 cgroup v2 内存控制器为 Pod 或容器启用内存保护和使用限制。
在 Burstable Pod 上设置 `memory.high` 以实现内存使用限流；当
`memoryReservationPolicy` 设置为 `TieredReservation`（分层预留）时，
还可选择性地设置 `memory.min` / `memory.low`，用于分层内存保护。
