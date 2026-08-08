将 kubelet 配置为从 CRI 容器运行时收集容器和 Pod 的统计信息，而不是从 cAdvisor 收集统计信息。
从 1.26 版本开始，这还包括从 CRI 收集指标并通过 `/metrics/cadvisor` 进行发布（而不是直接由 cAdvisor 发布）。
