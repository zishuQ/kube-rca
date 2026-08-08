从 `memory.available` 中减去巨页（HugePage）容量，使
kubelet 的驱逐信号能够反映真实的常规内存可用量。
如果不启用此特性门控，巨页预留会抬高 `AvailableBytes`，
从而延迟驱逐，并导致在配置了巨页的节点上发生 OOM 终止。
