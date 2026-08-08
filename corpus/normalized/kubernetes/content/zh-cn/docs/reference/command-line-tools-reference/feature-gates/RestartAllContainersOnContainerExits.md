启用在容器的 `restartPolicyRules` 中将 `RestartAllContainers` 指定为动作的能力。
当容器的退出符合包含此动作的某个规则时，整个 Pod 被终止并进行就地重启。
详情参见[重启所有容器](/zh-cn/docs/concepts/workloads/pods/pod-lifecycle/#restart-all-containers)。
