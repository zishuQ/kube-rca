搭建你自己的 Kubernetes 生产集群有许多方法和工具。例如：

- [kubeadm](/zh-cn/docs/setup/production-environment/tools/kubeadm/)

- [Cluster API](https://cluster-api.sigs.k8s.io/)：
  一个 Kubernetes 子项目，专注于提供声明式 API 和工具，以简化多个 Kubernetes 集群的安装、升级和操作。

- [kOps](https://kops.sigs.k8s.io/)：自动化集群制备工具。
  有关教程、最佳实践、配置选项和社区联系信息，请查阅
  [`kOps` 网站](https://kops.sigs.k8s.io/)。

- [Kubespray](https://kubespray.io/)：
  提供了 [Ansible](https://docs.ansible.com/) Playbook、
  [清单（Inventory）](https://github.com/kubernetes-sigs/kubespray/blob/master/docs/ansible/inventory.md)、
  制备工具和通用操作系统及 Kubernetes 集群配置管理任务领域的知识。
  你可以通过 Slack 频道 [#kubespray](https://kubernetes.slack.com/messages/kubespray/) 联系此社区。
