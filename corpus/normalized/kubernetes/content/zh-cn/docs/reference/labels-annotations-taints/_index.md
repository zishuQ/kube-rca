Kubernetes 保留 `kubernetes.io` 和 `k8s.io` 名字空间中的所有标签、注解和污点。

本文档既可作为值的参考，也可作为分配值的协调点。

## API 对象上使用的标签、注解和污点   {#labels-annotations-and-taints-used-on-api-objects}

### apf.kubernetes.io/autoupdate-spec

类别：注解

例子：`apf.kubernetes.io/autoupdate-spec: "true"`

用于：[`FlowSchema` 和 `PriorityLevelConfiguration` 对象](/zh-cn/docs/concepts/cluster-administration/flow-control/#defaults)

如果在 FlowSchema 或 PriorityLevelConfiguration 上将此注解设置为 true，
那么该对象的 `spec` 将由 kube-apiserver 进行管理。如果 API 服务器不识别 APF 对象，
并且你对其添加了自动更新的注解，则 API 服务器将删除整个对象。否则，API 服务器不管理对象规约。
更多细节参阅[维护强制性和建议的配置对象](/zh-cn/docs/concepts/cluster-administration/flow-control/#maintenance-of-the-mandatory-and-suggested-configuration-objects)

### app.kubernetes.io/component

类别：标签

例子：`app.kubernetes.io/component: "database"`

用于：所有对象（通常用于[工作负载资源](/zh-cn/docs/reference/kubernetes-api/workload-resources/)）。

应用架构中的组件。

[推荐标签](/zh-cn/docs/concepts/overview/working-with-objects/common-labels/#labels)之一。

### app.kubernetes.io/created-by（已弃用）  {#app-kubernetes-io-created-by}

类别：标签

示例：`app.kubernetes.io/created-by: "controller-manager"`

用于：所有对象（通常用于[工作负载资源](/zh-cn/docs/reference/kubernetes-api/workload-resources/)）。

创建此资源的控制器/用户。

从 v1.9 开始，这个标签被弃用。

### app.kubernetes.io/instance

类别：标签

示例：`app.kubernetes.io/instance: "mysql-abcxyz"`

用于：所有对象（通常用于[工作负载资源](/zh-cn/docs/reference/kubernetes-api/workload-resources/)）。

标识应用实例的唯一名称。要分配一个不唯一的名称，可使用 [app.kubernetes.io/name](#app-kubernetes-io-name)。

[推荐标签](/zh-cn/docs/concepts/overview/working-with-objects/common-labels/#labels)之一。

### app.kubernetes.io/managed-by

类别：标签

示例：`app.kubernetes.io/managed-by: "helm"`

用于：所有对象（通常用于[工作负载资源](/zh-cn/docs/reference/kubernetes-api/workload-resources/)）。

用于管理应用操作的工具。

[推荐标签](/zh-cn/docs/concepts/overview/working-with-objects/common-labels/#labels)之一。

### app.kubernetes.io/name

类别：标签

示例：`app.kubernetes.io/name: "mysql"`

用于：所有对象（通常用于[工作负载资源](/zh-cn/docs/reference/kubernetes-api/workload-resources/)）。

应用的名称。

[推荐标签](/zh-cn/docs/concepts/overview/working-with-objects/common-labels/#labels)之一。

### app.kubernetes.io/part-of

类别：标签

示例：`app.kubernetes.io/part-of: "wordpress"`

用于：所有对象（通常用于[工作负载资源](/zh-cn/docs/reference/kubernetes-api/workload-resources/)）。

此应用所属的更高级别应用的名称。

[推荐标签](/zh-cn/docs/concepts/overview/working-with-objects/common-labels/#labels)之一。

### app.kubernetes.io/version

类别：标签

示例：`app.kubernetes.io/version: "5.7.21"`

用于：所有对象（通常用于[工作负载资源](/zh-cn/docs/reference/kubernetes-api/workload-resources/)）。

值的常见形式包括：

- [语义版本](https://semver.org/spec/v1.0.0.html)
- 针对源代码的 Git [修订哈希](https://git-scm.com/book/en/v2/Git-Tools-Revision-Selection#_single_revisions)。

[推荐标签](/zh-cn/docs/concepts/overview/working-with-objects/common-labels/#labels)之一。

### applyset.kubernetes.io/additional-namespaces (alpha) {#applyset-kubernetes-io-additional-namespaces}

类别：注解

示例：`applyset.kubernetes.io/additional-namespaces: "namespace1,namespace2"`

用于：作为 ApplySet 父对象使用的对象。

此注解处于 Alpha 阶段。
对于 Kubernetes  版本，如果定义它们的

打了 `applyset.kubernetes.io/is-parent-type` 标签，
那么你可以在 Secret、ConfigMap 或定制资源上使用此注解。
  

规范的部分功能用来实现[在 kubectl 中基于 ApplySet 的删除](/zh-cn/docs/tasks/manage-kubernetes-objects/declarative-config/#alternative-kubectl-apply-f-directory-prune)。
此注解应用于父对象，这些父对象用于跟踪 ApplySet 以优化 ApplySet 成员对象列表。
它在 ApplySet 规范中是可选的，因为工具可以执行发现或使用不同的优化。
然而，对于 Kubernetes  版本，它是 kubectl 必需的。
当存在时，注解的值必须是一个以逗号分隔的 group-kinds 列表，采用完全限定的名称格式，例如 `<resource>.<group>`。

### applyset.kubernetes.io/contains-group-resources (alpha) {#applyset-kubernetes-io-contains-group-resources}

类别：注解

示例：`applyset.kubernetes.io/contains-group-resources: "certificates.cert-manager.io,configmaps,deployments.apps,secrets,services"`

用于：作为 ApplySet 父对象使用的对象。

此注解处于 Alpha 阶段。
对于 Kubernetes  版本，如果定义它们的

打了 `applyset.kubernetes.io/is-parent-type` 标签，
那么你可以在 Secret、ConfigMap 或定制资源上使用此注解。

规范的部分功能用来实现[在 kubectl 中基于 ApplySet 的删除](/zh-cn/docs/tasks/manage-kubernetes-objects/declarative-config/#alternative-kubectl-apply-f-directory-prune)。
此注解应用于父对象，这些父对象用于跟踪 ApplySet 以优化 ApplySet 成员对象列表。
它在 ApplySet 规范中是可选的，因为工具可以执行发现或使用不同的优化。
然而，对于 Kubernetes  版本，它是 kubectl 必需的。
当存在时，注解的值必须是一个以逗号分隔的 group-kinds 列表，采用完全限定的名称格式，例如 `<resource>.<group>`。

### applyset.kubernetes.io/contains-group-resources（已弃用） {#applyset-kubernetes-io-contains-group-resources}

类别：注解

例子：`applyset.kubernetes.io/contains-group-resources: "certificates.cert-manager.io,configmaps,deployments.apps,secrets,services"`

用于：作为 ApplySet 父对象的对象。

对于 Kubernetes  版本，如果定义它们的
CustomResourceDefinition 打了 `applyset.kubernetes.io/is-parent-type` 标签，
那么你可以在 Secret、ConfigMap 或定制资源上使用此注解。

规范的部分功能用来实现[在 kubectl 中基于 ApplySet 的删除](/zh-cn/docs/tasks/manage-kubernetes-objects/declarative-config/#alternative-kubectl-apply-f-directory-prune)。
此注解应用于父对象，这些父对象用于跟踪 ApplySet 以优化 ApplySet 成员对象列表。
它在 ApplySet 规范中是可选的，因为工具可以执行发现或使用不同的优化。
然而，对于 Kubernetes  版本，它是 kubectl 必需的。
当存在时，注解的值必须是一个以逗号分隔的 group-kinds 列表，采用完全限定的名称格式，例如 `<resource>.<group>`。

此注解目前已弃用，替换为
[`applyset.kubernetes.io/contains-group-kinds`](#applyset-kubernetes-io-contains-group-kinds)，
对此注解的支持将在 ApplySet 进阶至 Beta 或 GA 后移除。

### applyset.kubernetes.io/id (alpha) {#applyset-kubernetes-io-id}

类别：标签

示例：`applyset.kubernetes.io/id: "applyset-0eFHV8ySqp7XoShsGvyWFQD3s96yqwHmzc4e0HR1dsY-v1"`

用于：作为 ApplySet 父对象使用的对象。

此注解处于 Alpha 阶段。
对于 Kubernetes  版本，如果定义它们的

打了 `applyset.kubernetes.io/is-parent-type` 标签，那么你可以在 Secret、ConfigMap 或定制资源上使用此注解。

规范的部分功能用来实现[在 kubectl 中基于 ApplySet 的删除](/zh-cn/docs/tasks/manage-kubernetes-objects/declarative-config/#alternative-kubectl-apply-f-directory-prune)。
此标签使对象成为 ApplySet 父对象。
它的值是 ApplySet 的唯一 ID，该 ID 派生自父对象本身的标识。
该 ID **必须**是所在对象的 group-kind-name-namespace 的哈希的 base64 编码（使用 RFC4648 的 URL 安全编码），
格式为：`<base64(sha256(<name>.<namespace>.<kind>.<group>))>`。
此标签的值与对象 UID 之间没有关系。

### applyset.kubernetes.io/is-parent-type (alpha) {#applyset-kubernetes-io-is-parent-type}

类别：标签

示例：`applyset.kubernetes.io/is-parent-type: "true"`

用于：定制资源（CRD）

此注解处于 Alpha 阶段。
规范的部分功能用来实现[在 kubectl 中基于 ApplySet 的删除](/zh-cn/docs/tasks/manage-kubernetes-objects/declarative-config/#alternative-kubectl-apply-f-directory-prune)。
你可以在 （CRD）
上设置这个标签，以将它定义的定制资源类型（而不是 CRD 本身）标识为 ApplySet 的允许父类。
这个标签唯一允许的值是 `"true"`；如果你想将一个 CRD 标记为不是 ApplySet 的有效父级，请省略这个标签。

### applyset.kubernetes.io/part-of (alpha) {#applyset-kubernetes-io-part-of}

类别：标签

示例：`applyset.kubernetes.io/part-of: "applyset-0eFHV8ySqp7XoShsGvyWFQD3s96yqwHmzc4e0HR1dsY-v1"`

用于：所有对象。

此注解处于 Alpha 阶段。
规范的部分功能用来实现[在 kubectl 中基于 ApplySet 的删除](/zh-cn/docs/tasks/manage-kubernetes-objects/declarative-config/#alternative-kubectl-apply-f-directory-prune)。
此标签使对象成为 ApplySet 的成员。
标签的值**必须**与父对象上的 `applyset.kubernetes.io/id` 标签的值相匹配。

### applyset.kubernetes.io/tooling (alpha) {#applyset-kubernetes-io-tooling}

类别：注解

示例：`applyset.kubernetes.io/tooling: "kubectl/v"`

用于：作为 ApplySet 父对象使用的对象。

此注解处于 Alpha 阶段。
对于 Kubernetes  版本，如果定义它们的

打了 `applyset.kubernetes.io/is-parent-type` 标签，那么你可以在 Secret、ConfigMap 或定制资源上使用此注解。

规范的部分功能用来实现[在 kubectl 中基于 ApplySet 的删除](/zh-cn/docs/tasks/manage-kubernetes-objects/declarative-config/#alternative-kubectl-apply-f-directory-prune)。
此注解应用于父对象，这些父对象用于跟踪 ApplySet 以指示哪个工具管理 ApplySet。
工具应该拒绝改变属于其他工具的 ApplySet。
该值必须采用 `<toolname>/<semver>` 格式。

### apps.kubernetes.io/pod-index (beta) {#apps-kubernetes.io-pod-index}

类别：标签

例子：`apps.kubernetes.io/pod-index: "0"`

用于：Pod

当 StatefulSet 控制器为 StatefulSet 创建 Pod 时，该控制器会在 Pod 上设置这个标签。
标签的值是正在创建的 Pod 的序号索引。

更多细节参阅 StatefulSet 主题中的
[Pod 索引标签](/zh-cn/docs/concepts/workloads/controllers/statefulset/#pod-index-label)。
请注意，[PodIndexLabel](/zh-cn/docs/reference/command-line-tools-reference/feature-gates/)
特性门控必须被启用，才能将此标签添加到 Pod 上。

### resource.kubernetes.io/pod-claim-name

类别：注解

示例：`resource.kubernetes.io/pod-claim-name: "my-pod-claim"`

用于：ResourceClaim

该注解被赋予自动生成的 ResourceClaim。
注解的值对应于触发 ResourceClaim 创建的 Pod 在 `.spec` 中的资源声明名称。
在[动态资源分配](/zh-cn/docs/concepts/scheduling-eviction/dynamic-resource-allocation/)中，
可发现设备元数据特性使用此注解将生成的 ResourceClaim 映射回基于模板的资源申领的
Pod 申领名称（`pod.spec.resourceClaims[].name`）。
Kubernetes 管理此注解，因此你不应修改它。

### cluster-autoscaler.kubernetes.io/safe-to-evict  {#cluster-autoscaler-safe-to-evict}

类别：注解

例子：`cluster-autoscaler.kubernetes.io/safe-to-evict: "true"`

用于：Pod

当这个注解设置为 `"true"` 时，即使其他规则通常会阻止驱逐操作，也会允许该集群自动扩缩器驱逐一个 Pod。
集群自动扩缩器从不驱逐将此注解显式设置为 `"false"` 的 Pod；你可以针对要保持运行的重要 Pod 设置此注解。
如果未设置此注解，则集群自动扩缩器将遵循其 Pod 级别的行为。

### config.kubernetes.io/local-config {#config-kubernetes-io-local-config}

类别：注解

例子：`config.kubernetes.io/local-config: "true"`

用于：所有对象

该注解用于清单中的对象，表示某对象是本地配置，不应提交到 Kubernetes API。

对于这个注解，当值为 `"true"` 时，表示该对象仅被客户端工具使用，不应提交到 API 服务器。

当值为 `"false"` 时，可以用来声明该对象应提交到 API 服务器，即使它是本地对象。

该注解是 Kubernetes 资源模型（KRM）函数规范的一部分，被 Kustomize 和其他类似的第三方工具使用。
例如，Kustomize 会从其最终构建输出中移除带有此注解的对象。

### container.apparmor.security.beta.kubernetes.io/*（已弃用） {#container-apparmor-security-beta-kubernetes-io}

类别：注解

例子：`container.apparmor.security.beta.kubernetes.io/my-container: my-custom-profile`

用于：Pod

此注解允许你为 Kubernetes Pod 中的容器指定 AppArmor 安全配置文件。
从 Kubernetes v1.30 开始，此注解应该通过 `appArmorProfile` 字段进行设置。
更多细节参阅 [AppArmor](/zh-cn/docs/tutorials/security/apparmor/) 教程。
该教程演示了如何使用 AppArmor 限制容器的权能和访问权限。

所指定的配置文件定义了容器进程必须遵守的规则集和限制集。这有助于针对容器实施安全策略和隔离措施。

### deployment.kubernetes.io/desired-replicas   {#deployment-kubernetes-io-desired-replicas}

类别：注解

例子：`deployment.kubernetes.io/desired-replicas: "3"`

用于：ReplicaSet

此注解由 Deployment 控制器在其所管理的 ReplicaSet 上进行设置。
注解值代表拥有该 ReplicaSet 所属 Deployment 期望的副本数（`.spec.replicas`）。
Deployment 控制器利用此注解在滚动更新和扩缩容操作期间追踪期望状态。

这是一个供 Deployment 控制器使用的内部注解，不应手动修改。

### deployment.kubernetes.io/max-replicas   {#deployment-kubernetes-io-max-replicas}

类别：注解

例子：`deployment.kubernetes.io/max-replicas: "5"`

用于：ReplicaSet

此注解由 Deployment 控制器在其所管理的 ReplicaSet 上进行设置。
注解值代表在滚动更新期间，该 ReplicaSet 允许拥有的最大副本数。
这用于实现 Deployment 滚动更新策略中的 `maxSurge`参数，
该参数控制了在更新过程中允许在期望副本数之外额外创建多少个 Pod。

这是一个供 Deployment 控制器使用的内部注解，不应手动修改。

### deployment.kubernetes.io/revision   {#deployment-kubernetes-io-revision}

类别：注解

例子：`deployment.kubernetes.io/revision: "2"`

用于：ReplicaSet

此注解由 Deployment 控制器在其所管理的 ReplicaSet 上进行设置。
此注解的值表示 Deployment 的修订版本号。每当 Deployment 的
Pod 模板（`.spec.template`）发生变更时，该修订版本号都会递增。
此注解用于跟踪发布历史，并支持使用 `kubectl rollout undo` 回滚到之前的修订版本。

在执行 `kubectl rollout history deployment/<name>` 命令时，也可以查看到对应的修订版本号。

这是一个供 Deployment 控制器使用的内部注解，不应手动修改。

### deployment.kubernetes.io/revision-history

类别：注解

例子：`deployment.kubernetes.io/revision-history: "1,3"`

用于：ReplicaSet

当发生回滚并导致某个 ReplicaSet 被重新使用时，此注解由 Deployment 控制器在该 ReplicaSet 上设置。
此注解的值是一个以逗号分隔的列表，记录此 ReplicaSet 在某个 Deployment 中曾经对应的所有历史修订号。
当 `deployment.kubernetes.io/revision` 注解被更新为新的修订号时，记录并维护这些历史修订号。

这是 Deployment 控制器使用的内部注解，不得手动修改。

### internal.config.kubernetes.io/*（保留的前缀） {#internal.config.kubernetes.io-reserved-wildcard}

类别：注解

用于：所有对象

该前缀被保留，供遵从 Kubernetes 资源模型（KRM）函数规范的编排工具内部使用。
带有该前缀的注解仅在编排过程中使用，不会持久化到文件系统。
换句话说，编排工具应从本地文件系统读取文件时设置这些注解，并在将函数输出写回文件系统时移除这些注解。

除非特定注解另有说明，KRM 函数**不得**修改带有此前缀的注解。
这使得编排工具可以添加额外的内部注解，而不需要更改现有函数。

### internal.config.kubernetes.io/path {#internal-config-kubernetes-io-path}

类别：注解

例子：`internal.config.kubernetes.io/path: "relative/file/path.yaml"`

用于：所有对象

此注解记录了加载对象清单文件的（斜线分隔、与操作系统无关）相对路径。
该路径相对于文件系统上由编排工具确定的固定位置。

该注解是 Kubernetes 资源模型（KRM）函数规范的一部分，被 Kustomize 和其他类似的第三方工具使用。

KRM 函数**不应**在输入对象上修改此注解，除非它正在修改引用的文件。
KRM 函数**可以**在它所生成的对象上包含这个注解。

### `kube-scheduler-simulator.sigs.k8s.io/bind-result`

类别：注解

例子：`kube-scheduler-simulator.sigs.k8s.io/bind-result: '{"DefaultBinder":"success"}'`

用于：Pod

此注解记录了 bind 调度插件的结果，用于
[kube-scheduler-simulator](https://sigs.k8s.io/kube-scheduler-simulator)。

### kube-scheduler-simulator.sigs.k8s.io/filter-result

类别：注解

例子：

```yaml
kube-scheduler-simulator.sigs.k8s.io/filter-result: >-
      {"node-282x7":{"AzureDiskLimits":"passed","EBSLimits":"passed","GCEPDLimits":"passed","InterPodAffinity":"passed","NodeAffinity":"passed","NodeName":"passed","NodePorts":"passed","NodeResourcesFit":"passed","NodeUnschedulable":"passed","NodeVolumeLimits":"passed","PodTopologySpread":"passed","TaintToleration":"passed","VolumeBinding":"passed","VolumeRestrictions":"passed","VolumeZone":"passed"},"node-gp9t4":{"AzureDiskLimits":"passed","EBSLimits":"passed","GCEPDLimits":"passed","InterPodAffinity":"passed","NodeAffinity":"passed","NodeName":"passed","NodePorts":"passed","NodeResourcesFit":"passed","NodeUnschedulable":"passed","NodeVolumeLimits":"passed","PodTopologySpread":"passed","TaintToleration":"passed","VolumeBinding":"passed","VolumeRestrictions":"passed","VolumeZone":"passed"}}
```

用于：Pod

此注解记录了 filter 调度插件的结果，用于
[kube-scheduler-simulator](https://sigs.k8s.io/kube-scheduler-simulator)。

### kube-scheduler-simulator.sigs.k8s.io/finalscore-result

类别：注解

例子：

```yaml
kube-scheduler-simulator.sigs.k8s.io/finalscore-result: >-
      {"node-282x7":{"ImageLocality":"0","InterPodAffinity":"0","NodeAffinity":"0","NodeNumber":"0","NodeResourcesBalancedAllocation":"76","NodeResourcesFit":"73","PodTopologySpread":"200","TaintToleration":"300","VolumeBinding":"0"},"node-gp9t4":{"ImageLocality":"0","InterPodAffinity":"0","NodeAffinity":"0","NodeNumber":"0","NodeResourcesBalancedAllocation":"76","NodeResourcesFit":"73","PodTopologySpread":"200","TaintToleration":"300","VolumeBinding":"0"}}
```

用于：Pod

此注解记录了调度器从 score 调度插件计算出的最终分数，用于
[kube-scheduler-simulator](https://sigs.k8s.io/kube-scheduler-simulator)。

```yaml
kube-scheduler-simulator.sigs.k8s.io/finalscore-result: >-
      {"node-282x7":{"ImageLocality":"0","InterPodAffinity":"0","NodeAffinity":"0","NodeNumber":"0","NodeResourcesBalancedAllocation":"76","NodeResourcesFit":"73","PodTopologySpread":"200","TaintToleration":"300","VolumeBinding":"0"},"node-gp9t4":{"ImageLocality":"0","InterPodAffinity":"0","NodeAffinity":"0","NodeNumber":"0","NodeResourcesBalancedAllocation":"76","NodeResourcesFit":"73","PodTopologySpread":"200","TaintToleration":"300","VolumeBinding":"0"}}
```

### kube-scheduler-simulator.sigs.k8s.io/permit-result

类别：注解

例子：`kube-scheduler-simulator.sigs.k8s.io/permit-result: '{"CustomPermitPlugin":"success"}'`

用于：Pod

此注解记录了 permit 调度插件的结果，用于
[kube-scheduler-simulator](https://sigs.k8s.io/kube-scheduler-simulator)。

### kube-scheduler-simulator.sigs.k8s.io/permit-result-timeout

类别：注解

例子：`kube-scheduler-simulator.sigs.k8s.io/permit-result-timeout: '{"CustomPermitPlugin":"10s"}'`

用于：Pod

此注解记录了 permit 调度插件返回的超时时间，用于
[kube-scheduler-simulator](https://sigs.k8s.io/kube-scheduler-simulator)。

### kube-scheduler-simulator.sigs.k8s.io/postfilter-result

类别：注解

例子：`kube-scheduler-simulator.sigs.k8s.io/postfilter-result: '{"DefaultPreemption":"success"}'`

用于：Pod

此注解记录了 postfilter 调度插件的结果，用于
[kube-scheduler-simulator](https://sigs.k8s.io/kube-scheduler-simulator)。

### kube-scheduler-simulator.sigs.k8s.io/prebind-result

类别：注解

例子：`kube-scheduler-simulator.sigs.k8s.io/prebind-result: '{"VolumeBinding":"success"}'`

用于：Pod

此注解记录了 prebind 调度插件的结果，用于
[kube-scheduler-simulator](https://sigs.k8s.io/kube-scheduler-simulator)。

### kube-scheduler-simulator.sigs.k8s.io/prefilter-result

类别：注解

例子：`kube-scheduler-simulator.sigs.k8s.io/prebind-result: '{"NodeAffinity":"[\"node-\a"]"}'`

用于：Pod

此注解记录了 prefilter 调度插件的预过滤结果，用于
[kube-scheduler-simulator](https://sigs.k8s.io/kube-scheduler-simulator)。

### kube-scheduler-simulator.sigs.k8s.io/prefilter-result-status

类别：注解

例子：

```yaml
kube-scheduler-simulator.sigs.k8s.io/prefilter-result-status: >-
      {"InterPodAffinity":"success","NodeAffinity":"success","NodePorts":"success","NodeResourcesFit":"success","PodTopologySpread":"success","VolumeBinding":"success","VolumeRestrictions":"success"}
```

用于：Pod

此注解记录了 prefilter 调度插件的结果，用于
[kube-scheduler-simulator](https://sigs.k8s.io/kube-scheduler-simulator)。

### kube-scheduler-simulator.sigs.k8s.io/prescore-result

类别：注解

例子：

```yaml
    kube-scheduler-simulator.sigs.k8s.io/prescore-result: >-
      {"InterPodAffinity":"success","NodeAffinity":"success","NodeNumber":"success","PodTopologySpread":"success","TaintToleration":"success"}
```

用于：Pod

此注解记录了 prefilter 调度插件的结果，用于
[kube-scheduler-simulator](https://sigs.k8s.io/kube-scheduler-simulator)。

### kube-scheduler-simulator.sigs.k8s.io/reserve-result

类别：注解

例子：`kube-scheduler-simulator.sigs.k8s.io/reserve-result: '{"VolumeBinding":"success"}'`

用于：Pod

此注解记录了 reserve 调度插件的结果，用于
[kube-scheduler-simulator](https://sigs.k8s.io/kube-scheduler-simulator)。

### kube-scheduler-simulator.sigs.k8s.io/result-history

类别：注解

例子：`kube-scheduler-simulator.sigs.k8s.io/result-history: '[]'`

用于：Pod

此注解记录了所有过去的调度插件的调度结果，用于
[kube-scheduler-simulator](https://sigs.k8s.io/kube-scheduler-simulator)。

### kube-scheduler-simulator.sigs.k8s.io/score-result

类别：注解

例子：

```yaml
    kube-scheduler-simulator.sigs.k8s.io/score-result: >-
      {"node-282x7":{"ImageLocality":"0","InterPodAffinity":"0","NodeAffinity":"0","NodeNumber":"0","NodeResourcesBalancedAllocation":"76","NodeResourcesFit":"73","PodTopologySpread":"0","TaintToleration":"0","VolumeBinding":"0"},"node-gp9t4":{"ImageLocality":"0","InterPodAffinity":"0","NodeAffinity":"0","NodeNumber":"0","NodeResourcesBalancedAllocation":"76","NodeResourcesFit":"73","PodTopologySpread":"0","TaintToleration":"0","VolumeBinding":"0"}}
```

用于：Pod

此注解记录了 score 调度插件的结果，用于
[kube-scheduler-simulator](https://sigs.k8s.io/kube-scheduler-simulator)。

### kube-scheduler-simulator.sigs.k8s.io/selected-node

类别：注解

例子：`kube-scheduler-simulator.sigs.k8s.io/selected-node: node-282x7`

用于：Pod

此注解记录了调度周期选择的节点，用于
[kube-scheduler-simulator](https://sigs.k8s.io/kube-scheduler-simulator)。

### internal.config.kubernetes.io/index {#internal-config-kubernetes-io-index}

类别：注解

例子：`internal.config.kubernetes.io/index: "2"`

用于：所有对象

该注解记录了包含对象的 YAML 文档在加载对象的清单文件中的零索引位置。
请注意，YAML 文档由三个破折号（`---`）分隔，每个文档可以包含一个对象。
如果未指定此注解，则该值为 0。

该注解是 Kubernetes 资源模型（KRM）函数规范的一部分，被 Kustomize 和其他类似的第三方工具使用。

KRM 函数**不应**在输入对象上修改此注解，除非它正在修改引用的文件。
KRM 函数**可以**在它所生成的对象上包含这个注解。

### kubernetes.io/arch {#kubernetes-io-arch}

类别：标签

例子：`kubernetes.io/arch: "amd64"`

用于：Node

kubelet 使用 Go 定义的 `runtime.GOARCH` 填充此标签。如果你混合使用 ARM 和 X86 节点，这会很方便。

### kubernetes.io/os {#kubernetes-io-os}

类别：标签

例子：`kubernetes.io/os: "linux"`

用于：Node、Pod

对于节点，kubelet 会根据 Go 定义的 `runtime.GOOS` 填充这个标签。
你可以很方便地在集群中混合使用操作系统（例如：混合使用 Linux 和 Windows 节点）。

你还可以在 Pod 上设置这个标签。
Kubernetes 允许你为此标签设置任何值；如果你使用此标签，
你应该将其设置为与该 Pod 实际使用的操作系统相对应的 Go `runtime.GOOS` 字符串。

当 Pod 的 kubernetes.io/os 标签值与节点上的标签值不匹配时，节点上的 kubelet 不会运行该 Pod。
但是，kube-scheduler 并未考虑这一点。
另外，如果你为 Pod 指定的操作系统与运行该 kubelet 的节点操作系统不相同，那么 kubelet 会拒绝运行该 Pod。
请查看 [Pod 操作系统](/zh-cn/docs/concepts/workloads/pods/#pod-os)了解更多详情。

### kubernetes.io/metadata.name {#kubernetes-io-metadata-name}

类别：标签

例子：`kubernetes.io/metadata.name: "mynamespace"`

用于：Namespace

Kubernetes API 服务器（ 的一部分）在所有
Namespace 上设置此标签。标签值被设置 Namespace 的名称。你无法更改此标签的值。

如果你想使用标签定位特定 Namespace，这很有用。

### kubernetes.io/limit-ranger   {#kubernetes-io-limit-ranger}

类别：注解

例子：`kubernetes.io/limit-ranger: "LimitRanger plugin set: cpu, memory request for container nginx; cpu, memory limit for container nginx"`

用于：Pod

Kubernetes 默认不提供任何资源限制，这意味着除非你明确定义限制，否则你的容器将可以无限消耗 CPU 和内存。
你可以为 Pod 定义默认请求或默认限制。为此，你可以在相关名字空间中创建一个 LimitRange。
在你定义 LimitRange 后部署的 Pod 将受到这些限制。
注解 `kubernetes.io/limit-ranger` 记录了为 Pod 指定的资源默认值，以及成功应用这些默认值。
有关更多详细信息，请阅读 [LimitRange](/zh-cn/docs/concepts/policy/limit-range)。

### kubernetes.io/config.hash

类别：注解

例子：`kubernetes.io/config.hash: "df7cc47f8477b6b1226d7d23a904867b"`

用于：Pod

当 kubelet 基于给定的清单创建静态 Pod 时，kubelet 会将此注解挂接到静态 Pod 上。
注解的取值是 Pod 的 UID。请注意，kubelet 还会将 `.spec.nodeName` 设置为当前节点名称，
就像 Pod 被调度到此节点一样。

### kubernetes.io/config.mirror

类别：注解

例子：`kubernetes.io/config.mirror: "df7cc47f8477b6b1226d7d23a904867b"`

用于：Pod

对于 kubelet 在节点上创建的静态 Pod，
系统会在 API 服务器上创建。
kubelet 添加一个注解以指示此 Pod 实际上是镜像 Pod。
注解的值是从 [`kubernetes.io/config.hash`](#kubernetes-io-config-hash) 注解复制过来的，即 Pod 的 UID。

在更新设置了此注解的 Pod 时，注解不能被更改或移除。
如果 Pod 没有此注解，此注解在 Pod 更新期间不能被添加。

### kubernetes.io/config.source

类别：注解

例子：`kubernetes.io/config.source: "file"`

用于：Pod

此注解由 kubelet 添加，以指示 Pod 的来源。
对于静态 Pod，注解的值可以是 `file` 或 `http` 之一，具体取决于 Pod 清单所在的位置。
对于在 API 服务器上创建并调度到当前节点的 Pod，注解的值是 `api`。

### kubernetes.io/config.seen

类别：注解

例子：`kubernetes.io/config.seen: "2023-10-27T04:04:56.011314488Z"`

用于：Pod

当 kubelet 第一次看到 Pod 时，kubelet 可以将此注解添加到 Pod 上，
注解的值是格式为 RFC3339 的当前时间戳。

### addonmanager.kubernetes.io/mode

类别：标签

示例：`addonmanager.kubernetes.io/mode: "Reconcile"`

用于：所有对象

要指定如何管理外接插件，你可以使用 `addonmanager.kubernetes.io/mode` 标签。
这个标签可以有三个标签之一：`Reconcile`、`EnsureExists` 或者 `Ignore`。

- `Reconcile`：插件资源将定期与预期状态协调。如果有任何差异，插件管理器将根据需要重新创建、重新配置或删除资源。
  如果没有指定标签，此值是默认值。
- `EnsureExists`：插件资源将仅检查是否存在，但在创建后不会修改。当没有具有该名称的资源实例时，
  外接程序管理器将创建或重新创建资源。
- `Ignore`：插件资源将被忽略。此模式对于与外接插件管理器不兼容或由其他控制器管理的插件程序非常有用。

有关详细信息，请参见
[Addon-manager](https://github.com/kubernetes/kubernetes/blob/master/cluster/addons/addon-manager/README.md)。

### beta.kubernetes.io/arch（已弃用） {#beta-kubernetes-io-arch}

类别：标签

此标签已被弃用。请改用 [`kubernetes.io/arch`](#kubernetes-io-arch)。

### beta.kubernetes.io/os（已弃用） {#beta-kubernetes-io-os}

类别：标签

此标签已被弃用。请改用 [`kubernetes.io/os`](#kubernetes-io-os)。

### kube-aggregator.kubernetes.io/automanaged {#kube-aggregator-kubernetesio-automanaged}

类别：标签

例子：`kube-aggregator.kubernetes.io/automanaged: "onstart"`

用于：APIService

`kube-apiserver` 会在由 API 服务器自动创建的所有 APIService 对象上设置这个标签。
该标签标记了控制平面应如何管理该 APIService。你不应自行添加、修改或移除此标签。

当自动托管的 APIService 对象没有内置或定制资源 API 对应于该 APIService 的 API 组/版本时，
它将被 kube-apiserver 删除。

有两个可能的值：

- `onstart`：API 服务器应在启动时协调 APIService，但在其他时间不会进行协调。
- `true`：API 服务器应持续协调此 APIService。

### service.alpha.kubernetes.io/tolerate-unready-endpoints（已弃用）   {#service-alpha-kubernetes-io-tolerate-unready-endpoints-deprecated}

类别：注解

用于：Service

此注解以前用于指示 Endpoints 控制器是否应该继续为未准备好的 Pod 创建 Endpoints。
自 Kubernetes 1.11 起，此特性的首选 API 是 
 上的 `.publishNotReadyAddresses` 字段。
此注解在 Kubernetes  中不起作用。

### autoscaling.alpha.kubernetes.io/behavior（已弃用）  {#autoscaling-alpha-kubernetes-io-behavior}

类别：注解

用于：HorizontalPodAutoscaler

此注解曾在早期的 Kubernetes 版本中用于配置 HorizontalPodAutoscaler（HPA）的扩缩容行为。
它允许你指定 HPA 应如何扩容或缩容 Pod，包括设置稳定窗口和扩缩容策略。
在所有受支持的 Kubernetes 版本中，设置此注解没有任何效果。

### kubernetes.io/hostname {#kubernetesiohostname}

类别：标签

示例：`kubernetes.io/hostname: "ip-172-20-114-199.ec2.internal"`

用于：Node

kubelet 使用主机名填充此标签。请注意，可以通过将 `--hostname-override` 标志传递给 `kubelet` 来替代“实际”主机名。

此标签也用作拓扑层次结构的一部分。有关详细信息，请参阅 [topology.kubernetes.io/zone](#topologykubernetesiozone)。

### kubernetes.io/change-cause {#change-cause}

类别：注解

示例：`kubernetes.io/change-cause: "kubectl edit --record deployment foo"`

用于：所有对象

此注解是对某些事物发生变更的原因的最佳猜测。

将 `--record` 添加到可能会更改对象的 `kubectl` 命令时会填充它。

### kubernetes.io/description {#description}

类别：注解

示例：`kubernetes.io/description: "Description of K8s object."`

用于：所有对象

此注解用于描述给定对象的特定行为。

### kubernetes.io/enforce-mountable-secrets（已弃用）    {#enforce-mountable-secrets}

类别：注解

示例：`kubernetes.io/enforce-mountable-secrets: "true"`

用于：ServiceAccount

`kubernetes.io/enforce-mountable-secrets` 自 Kubernetes v1.32 起已弃用。
使用单独的名字空间来隔离对挂载 Secret 的访问。

此注解的值必须为 **true** 才能生效。
当你将此注解设置为 "true" 时，Kubernetes 会对以此 ServiceAccount 运行的 Pod 强制执行以下规则：

1. 作为卷挂载的 Secret 必须列在 ServiceAccount 的 `secrets` 字段中。
2. 针对容器（包括边车容器和 Init 容器）在 `envFrom` 中引用的 Secret 也必须列在 ServiceAccount 的 `secrets` 字段中。
   如果 Pod 中的任一容器引用了未在 ServiceAccount 的 `secrets` 字段中列出的 Secret（即使该引用被标记为 `optional`），
   则 Pod 将启动失败，并报错表示不合规的 Secret 引用。
3. 在 Pod 的 `imagePullSecrets` 中引用的 Secret 必须出现在 ServiceAccount 的 `imagePullSecrets` 字段中，
   否则 Pod 将启动失败，并报错表示不合规的镜像拉取 Secret 引用。

当你创建或更新 Pod 时，系统会检查这些规则。
如果 Pod 未遵循这些规则，Pod 将启动失败，并且你将看到一条错误消息。
如果 Pod 已经在运行，并且你将 `kubernetes.io/enforce-mountable-secrets` 注解更改为 true，
或者你编辑关联的 ServiceAccount 以移除 Pod 已经在使用的对 Secret 的引用，那么 Pod 将继续运行。

### node.alpha.kubernetes.io/ttl（已弃用） {#node-alpha-kubernetes-io-ttl-deprecated}

类别：标签

示例：`node.alpha.kubernetes.io/ttl: "0"`

用于：Node

此标签在历史上曾被某些工具（如 minikube）用于为节点设置存活时间（TTL）值。  
此标签已弃用，不应在新的部署中继续使用。

此标签已弃用，在当前的 Kubernetes 版本中已无任何影响。
出于向后兼容的目的，旧版本的工具可能仍会设置此标签。

### node.kubernetes.io/exclude-from-external-load-balancers   {#exclude-from-external-load-balancer}

类别：标签

示例：`node.kubernetes.io/exclude-from-external-load-balancers`

用于：Node

你可以向特定的 Worker 节点添加标签，以将这些节点从外部负载均衡器使用的后端服务器列表中去除。
以下命令可用于从后端集的后端服务器列表中排除一个 Worker 节点：

```shell
kubectl label nodes <节点名称> node.kubernetes.io/exclude-from-external-load-balancers=true
```

### controller.kubernetes.io/pod-deletion-cost {#pod-deletion-cost}

类别：注解

示例：`controller.kubernetes.io/pod-deletion-cost: "10"`

用于：Pod

该注解用于设置
[Pod 删除成本](/zh-cn/docs/concepts/workloads/controllers/replicaset/#pod-deletion-cost)允许用户影响
ReplicaSet 缩减顺序。注解解析为 `int32` 类型。

### cluster-autoscaler.kubernetes.io/enable-ds-eviction {#enable-ds-eviction}

类别：注解

示例：`cluster-autoscaler.kubernetes.io/enable-ds-eviction: "true"`

用于：Pod

该注解控制 DaemonSet Pod 是否应由 ClusterAutoscaler 驱逐。
该注解需要在 DaemonSet 清单中的 DaemonSet Pod 上指定。
当该注解设为 `"true"` 时，即使其他规则通常会阻止驱逐，也将允许 ClusterAutoscaler 驱逐 DaemonSet Pod。
要取消允许 ClusterAutoscaler 驱逐 DaemonSet Pod，你可以为重要的 DaemonSet Pod 将该注解设为 `"false"`。
如果未设置该注解，则 Cluster Autoscaler 将遵循其整体行为（即根据其配置驱逐 DaemonSet）。

该注解仅影响 DaemonSet Pod。

### kubernetes.io/ingress-bandwidth {#ingerss-bandwidth}

类别：注解

示例：`kubernetes.io/ingress-bandwidth: 10M`

用于：Pod

你可以对 Pod 应用服务质量流量控制并有效限制其可用带宽。
入站流量（到 Pod）通过控制排队的数据包来处理，以有效地处理数据。
要限制 Pod 的带宽，请编写对象定义 JSON 文件并使用 `kubernetes.io/ingress-bandwidth`
注解指定数据流量速度。用于指定入站的速率单位是每秒，
作为[量纲（Quantity）](/zh-cn/docs/reference/kubernetes-api/common-definitions/quantity/)。
例如，`10M` 表示每秒 10 兆比特。

入站流量控制注解是一项实验性功能。
如果要启用流量控制支持，必须将 `bandwidth` 插件添加到 CNI 配置文件（默认为 `/etc/cni/net.d`）
并确保二进制文件包含在你的 CNI bin 目录中（默认为 `/opt/cni/bin`）。

### kubernetes.io/egress-bandwidth {#egress-bandwidth}

类别：注解

示例：`kubernetes.io/egress-bandwidth: 10M`

用于：Pod

出站流量（来自 pod）由策略控制，策略只是丢弃超过配置速率的数据包。
你为一个 Pod 所设置的限制不会影响其他 Pod 的带宽。
要限制 Pod 的带宽，请编写对象定义 JSON 文件并使用 `kubernetes.io/egress-bandwidth` 注解指定数据流量速度。
用于指定出站的速率单位是每秒比特数，
以[量纲（Quantity）](/zh-cn/docs/reference/kubernetes-api/common-definitions/quantity/)的形式给出。
例如，`10M` 表示每秒 10 兆比特。

出站流量控制注解是一项实验性功能。
如果要启用流量控制支持，必须将 `bandwidth` 插件添加到 CNI 配置文件（默认为 `/etc/cni/net.d`）
并确保二进制文件包含在你的 CNI bin 目录中（默认为 `/opt/cni/bin`）。

### beta.kubernetes.io/instance-type（已弃用） {#beta-kubernetes-io-instance-type}

类别：标签

从 v1.17 开始，此标签已弃用，取而代之的是 [node.kubernetes.io/instance-type](#nodekubernetesioinstance-type)。

### node.kubernetes.io/instance-type {#nodekubernetesioinstance-type}

类别：标签

示例：`node.kubernetes.io/instance-type: "m3.medium"`

用于：Node

kubelet 使用云驱动定义的实例类型填充它。
仅当你使用云驱动时才会设置此项。如果你希望将某些工作负载定位到某些实例类型，
则此设置非常方便，但通常你希望依靠 Kubernetes 调度程序来执行基于资源的调度。
你应该基于属性而不是实例类型来调度（例如：需要 GPU，而不是需要 `g2.2xlarge`）。

### failure-domain.beta.kubernetes.io/region（已弃用） {#failure-domainbetakubernetesioregion}

类别：标签

从 v1.17 开始，此标签已弃用，取而代之的是 [topology.kubernetes.io/region](#topologykubernetesioregion)。

### failure-domain.beta.kubernetes.io/zone（已弃用） {#failure-domainbetakubernetesiozone}

类别：标签

从 v1.17 开始，此标签已弃用，取而代之的是 [topology.kubernetes.io/zone](#topologykubernetesiozone)。

### pv.kubernetes.io/bind-completed {#pv-kubernetesiobind-completed}

类别：注解

示例：`pv.kubernetes.io/bind-completed: "yes"`

用于：PersistentVolumeClaim

当在 PersistentVolumeClaim (PVC) 上设置此注解时，表示 PVC 的生命周期已通过初始绑定设置。
当存在此注解时，该信息会改变控制平面解释 PVC 对象状态的方式。此注解的值对 Kubernetes 无关紧要。

### pv.kubernetes.io/bound-by-controller {#pv-kubernetesioboundby-controller}

类别：注解

示例：`pv.kubernetes.io/bound-by-controller: "yes"`

用于：PersistentVolume、PersistentVolumeClaim

如果此注解设置在 PersistentVolume 或 PersistentVolumeClaim 上，则表示存储绑定
（PersistentVolume → PersistentVolumeClaim，或 PersistentVolumeClaim → PersistentVolume）
已由配置完毕。
如果未设置此注解，且存在存储绑定，则缺少该注解意味着绑定是手动完成的。此注解的值无关紧要。

### pv.kubernetes.io/provisioned-by {#pv-kubernetesiodynamically-provisioned}

类别：注解

示例：`pv.kubernetes.io/provisioned-by: "kubernetes.io/rbd"`

用于：PersistentVolume

此注解被添加到已由 Kubernetes 动态制备的 PersistentVolume (PV)。
它的值是创建卷的卷插件的名称。它同时服务于用户（显示 PV 的来源）和 Kubernetes（识别其决策中动态制备的 PV）。

### pv.kubernetes.io/migrated-to {#pv-kubernetesio-migratedto}

类别：注解

示例：`pv.kubernetes.io/migrated-to: pd.csi.storage.gke.io`

用于：PersistentVolume、PersistentVolumeClaim

它被添加到 PersistentVolume (PV) 和 PersistentVolumeClaim (PVC)，应该由其相应的 CSI
驱动程序通过 `CSIMigration` 特性门控动态制备/删除。设置此注解后，Kubernetes 组件将“停止”，
而 `external-provisioner` 将作用于对象。

### statefulset.kubernetes.io/pod-name {#statefulsetkubernetesiopod-name}

类别：标签

例子：`statefulset.kubernetes.io/pod-name: "mystatefulset-7"`

当 StatefulSet 控制器为 StatefulSet 创建 Pod 时，控制平面会在该 Pod 上设置此标签。标签的值是正在创建的 Pod 的名称。

有关详细信息，请参阅 StatefulSet 主题中的
[Pod 名称标签](/zh-cn/docs/concepts/workloads/controllers/statefulset/#pod-name-label)。

### scheduler.alpha.kubernetes.io/node-selector {#schedulerkubernetesnode-selector}

类别：注解

示例：`scheduler.alpha.kubernetes.io/node-selector: "name-of-node-selector"`

用于：Namespace

[PodNodeSelector](/zh-cn/docs/reference/access-authn-authz/admission-controllers/#podnodeselector)
使用此注解键为名字空间中的 Pod 设置节点选择算符。

### topology.kubernetes.io/region {#topologykubernetesioregion}

类别：标签

示例：`topology.kubernetes.io/region: "us-east-1"`

用于：Node、PersistentVolume

请参阅 [topology.kubernetes.io/zone](#topologykubernetesiozone)。

### topology.kubernetes.io/zone {#topologykubernetesiozone}

类别：标签

示例：`topology.kubernetes.io/zone: "us-east-1c"`

用于：Node、PersistentVolume

**在 Node 上**：`kubelet` 或外部 `cloud-controller-manager` 使用 `cloudprovider` 提供的信息填充它。
仅当你使用 `cloudprovider` 时才会设置此项。
但是，如果它在你的拓扑中有意义，你应该考虑在 Node 上设置它。

**在 PersistentVolume 上**：拓扑感知卷配置器将自动在 `PersistentVolume` 上设置 Node 亲和性约束。

一个 Zone 代表一个逻辑故障域。Kubernetes 集群通常跨越多个 Zone 以提高可用性。
虽然 Zone 的确切定义留给基础设施实现，但 Zone 的常见属性包括 Zone 内非常低的网络延迟、Zone
内的免费网络流量以及与其他 Zone 的故障独立性。例如，一个 Zone 内的 Node 可能共享一个网络交换机，
但不同 Zone 中的 Node 无法共享交换机。

一个 Region 代表一个更大的域，由一个或多个 Zone 组成。Kubernetes 集群跨多个 Region 并不常见，
虽然 Zone 或 Region 的确切定义留给基础设施实现，
但 Region 的共同属性包括它们之间的网络延迟比它们内部更高，它们之间的网络流量成本非零，
以及与其他 Zone 或 Region 的故障独立性。例如，一个 Region 内的 Node 可能共享电力基础设施
（例如 UPS 或发电机），但不同 Region 的 Node 通常不会共享电力基础设施。

Kubernetes 对 Zone 和 Region 的结构做了一些假设：

1. Zone 和 Region 是分层的：Zone 是 Region 的严格子集，没有 Zone 可以在两个 Region 中；

2. Zone 名称跨 Region 是唯一的；例如，Region “africa-east-1” 可能由 Zone “africa-east-1a”
   和 “africa-east-1b” 组成。

你可以大胆假设拓扑标签不会改变。尽管严格地讲标签是可变的，
但节点的用户可以假设给定节点只能通过销毁和重新创建才能完成 Zone 间移动。

Kubernetes 可以通过多种方式使用这些信息。例如，调度程序会自动尝试将 ReplicaSet 中的 Pod
分布在单 Zone 集群中的多个节点上（以便减少节点故障的影响，请参阅 [kubernetes.io/hostname](#kubernetesiohostname)）。
对于多 Zone 集群，这种分布行为也适用于 Zone（以减少 Zone 故障的影响）。
Zone 级别的 Pod 分布是通过 **SelectorSpreadPriority** 实现的。

**SelectorSpreadPriority** 是一个尽力而为的放置机制。如果集群中的 Zone 是异构的
（例如：节点数量不同、节点类型不同或 Pod 资源需求有别等），这种放置机制可能会让你的
Pod 无法实现跨 Zone 均匀分布。
如果需要，你可以使用同质 Zone（节点数量和类型均相同）来减少不均匀分布的可能性。

调度程序还将（通过 **VolumeZonePredicate** 条件）确保申领给定卷的 Pod 仅被放置在与该卷相同的 Zone 中。
卷不能跨 Zone 挂接。

你应该考虑手动添加标签（或添加对 `PersistentVolumeLabel` 的支持）。
基于 `PersistentVolumeLabel`，调度程序可以防止 Pod 挂载来自其他 Zone 的卷。
如果你的基础架构没有此限制，则不需要将 Zone 标签添加到卷上。

### volume.alpha.kubernetes.io/node-affinity （已弃用） {#volume-alpha-kubernetes-io-node-affinity}
  
类别：注解
  
用于：PersistentVolumeClaim
  
此注解以 JSON 序列化的 `NodeAffinity` 对象形式存储了 PersistentVolume 的节点亲和性规则。
调度器使用这些规则来限制哪些节点可以访问该卷。
  
自 Kubernetes v1.10 起，此注解已被弃用。请在 PersistentVolume 规格中使用
[`nodeAffinity` 字段](/zh-cn/docs/concepts/storage/persistent-volumes/#node-affinity)。

### volume.beta.kubernetes.io/storage-provisioner（已弃用） {#volume-beta-kubernetes-io-storage-provisioner}

类别：注解

示例：`volume.beta.kubernetes.io/storage-provisioner: "k8s.io/minikube-hostpath"`

用于：PersistentVolumeClaim

此注解自 v1.23 已被弃用。
参见 [volume.kubernetes.io/storage-provisioner](#volume-kubernetes-io-storage-provisioner)。

### volume.beta.kubernetes.io/storage-class（已弃用）   {#volume-beta-storage-class}

类别：注解

示例：`volume.beta.kubernetes.io/storage-class: "example-class"`

用于：PersistentVolume、PersistentVolumeClaim

此注解可以为 PersistentVolume（PV）或 PersistentVolumeClaim（PVC）指定
[StorageClass](/zh-cn/docs/concepts/storage/storage-classes/)。
当 `storageClassName` 属性和 `volume.beta.kubernetes.io/storage-class` 注解均被指定时，
注解 `volume.beta.kubernetes.io/storage-class` 将优先于 `storageClassName` 属性。

此注解已被弃用。作为替代方案，你应该为 PersistentVolumeClaim 或 PersistentVolume 设置
[`storageClassName` 字段](/zh-cn/docs/concepts/storage/persistent-volumes/#class)。

### volume.beta.kubernetes.io/mount-options（已弃用） {#mount-options}

类别：注解

示例：`volume.beta.kubernetes.io/mount-options: "ro,soft"`

用于：PersistentVolume

针对 PersistentVolume 挂载到一个节点上的情形，
Kubernetes 管理员可以指定更多的[挂载选项](/zh-cn/docs/concepts/storage/persistent-volumes/#mount-options)。

### volume.kubernetes.io/storage-provisioner {#volume-kubernetes-io-storage-provisioner}

类别：注解

用于：PersistentVolumeClaim

此注解将被添加到根据需要动态制备的 PVC 上。
其取值是假设为 PVC 制备卷时卷插件的名称。

### volume.kubernetes.io/selected-node   {#selected-node}

类别：注解

用于：PersistentVolumeClaim

此注解被添加到调度程序所触发的 PVC 上，对应的 PVC 需要被动态制备。注解值是选定节点的名称。

### volumes.kubernetes.io/controller-managed-attach-detach   {#controller-managed-attach-detach}

类别：注解

用于：Node

如果节点已在其自身上设置了注解 `volumes.kubernetes.io/controller-managed-attach-detach`，
那么它的存储挂接和解除挂接的操作是交由
**卷挂接/解除挂接**来管理的。

注解的值并不重要。

### node.kubernetes.io/windows-build {#nodekubernetesiowindows-build}

类别：标签

示例：`node.kubernetes.io/windows-build: "10.0.17763"`

用于：Node

当 kubelet 在 Microsoft Windows 上运行时，它会自动标记其所在节点以记录所使用的 Windows Server 的版本。

标签的值采用 “MajorVersion.MinorVersion.BuildNumber” 格式。

### storage.alpha.kubernetes.io/migrated-plugins {#storagealphakubernetesiomigrated-plugins}

类别：注解

示例：`storage.alpha.kubernetes.io/migrated-plugins: "kubernetes.io/cinder"`

用于：CSINode（一个扩展 API）

系统会自动为映射到安装 CSIDriver 的节点的 CSINode 对象添加此注解。
此注解显示已迁移插件的树内插件名称，其值取决于集群的树内云驱动存储类型。

例如，如果树内云驱动存储类型为 `CSIMigrationvSphere`，则此节点的 CSINode 实例应更新为：
`storage.alpha.kubernetes.io/migerated-plugins: "kubernetes.io/vsphere-volume"`

### service.kubernetes.io/headless {#servicekubernetesioheadless}

类别：标签

示例：`service.kubernetes.io/headless: ""`

用于：EndpointSlice、Endpoints

当拥有的  是无头类型时，
（作为对 Service 代理的提示，它可以忽略这些端点），

会将此添加到 EndpointSlice 和 
Endpoints 对象中。
更多细节参阅[无头服务](/zh-cn/docs/concepts/services-networking/service/#headless-services)。

### service.kubernetes.io/topology-aware-hints（已弃用） {#servicekubernetesiotopology-aware-hints}

示例：`service.kubernetes.io/topology-aware-hints: "Auto"`

用于：Service

这是 [`service.kubernetes.io/topology-mode`](#service-kubernetes-io-topology-mode)
注解的别名（已弃用），具有与之相同的功能。

### service.kubernetes.io/topology-mode

类别：注解

示例：`service.kubernetes.io/topology-mode: Auto`

用于：Service

此注解提供了一种定义 Service 如何处理网络拓扑的方式；
例如，你可以配置 Service，以便 Kubernetes 更倾向于将客户端和服务器之间的流量保持在同一拓扑区域内。
在某些情况下，这有助于降低成本或提高网络性能。

更多细节参阅[拓扑感知路由](/zh-cn/docs/concepts/services-networking/topology-aware-routing/)。

### kubernetes.io/service-name {#kubernetesioservice-name}

类别：标签

示例：`kubernetes.io/service-name: "my-website"`

用于：EndpointSlice

Kubernetes 使用这个标签将
[EndpointSlices](/zh-cn/docs/concepts/services-networking/endpoint-slices/)
与[服务](/zh-cn/docs/concepts/services-networking/service/)关联。

这个标签记录了 EndpointSlice 后备服务的。
所有 EndpointSlice 都应将此标签设置为其关联服务的名称。

### kubernetes.io/service-account.name {#service-account-name}

类别：注解

示例：`kubernetes.io/service-account.name: "sa-name"`

用于：Secret

这个注解记录了令牌（存储在 `kubernetes.io/service-account-token` 类型的 Secret 中）所代表的
ServiceAccount 的。

### kubernetes.io/service-account.uid {#service-account-uid}

类别：注解

示例：`kubernetes.io/service-account.uid: da68f9c6-9d26-11e7-b84e-002dc52800da`

用于：Secret

该注解记录了令牌（存储在 `kubernetes.io/service-account-token` 类型的 Secret 中）所代表的
ServiceAccount 的。

### kubernetes.io/legacy-token-last-used

类别：标签

示例：`kubernetes.io/legacy-token-last-used: 2022-10-24`

用于：Secret

控制面仅为 `kubernetes.io/service-account-token` 类型的 Secret 添加此标签。
该标签的值记录着控制面最近一次接到客户端使用服务账号令牌进行身份验证请求的日期（ISO 8601
格式，UTC 时区）

如果上一次使用老的令牌的时间在集群获得此特性（添加于 Kubernetes v1.26）之前，则不会设置此标签。

### kubernetes.io/legacy-token-invalid-since

类别：标签

示例：`kubernetes.io/legacy-token-invalid-since: 2023-10-27`

用于：Secret

控制平面会自动将此标签添加到类别为 `kubernetes.io/service-account-token` 的自动生成的 Secret 中。
此标签将基于 Secret 的令牌标记为无效的认证令牌。此标签的值记录了控制平面检测到自动生成的
Secret 在指定时间段内（默认是一年）未被使用的日期（ISO 8601 格式，UTC 时区）。

### endpoints.kubernetes.io/managed-by（已弃用） {#endpoints-kubernetes-io-managed-by}

类别：标签

示例：`endpoints.kubernetes.io/managed-by: endpoint-controller`

用于：Endpoints

此标签用于在内部标记由 Kubernetes 创建的 Endpoints
对象（与用户或外部控制器所创建的 Endpoints 相对）。

[Endpoints](/zh-cn/docs/reference/kubernetes-api/service-resources/endpoints-v1/) API
已被弃用，推荐使用
[EndpointSlice](/zh-cn/docs/reference/kubernetes-api/service-resources/endpoint-slice-v1/) 作为替代方案。

### endpointslice.kubernetes.io/managed-by {#endpointslicekubernetesiomanaged-by}

类别：标签

示例：`endpointslice.kubernetes.io/managed-by: "endpointslice-controller.k8s.io"`

用于：EndpointSlice

用于标示管理 EndpointSlice 的控制器或实体。该标签旨在使不同的 EndpointSlice
对象能够由同一集群内的不同控制器或实体管理。取值 `endpointslice-controller.k8s.io`
表示某个 EndpointSlice 对象是由 Kubernetes
自动为具有的 Service 所创建的。

### endpointslice.kubernetes.io/skip-mirror {#endpointslicekubernetesioskip-mirror}

类别：标签

示例：`endpointslice.kubernetes.io/skip-mirror: "true"`

用于：Endpoints

可以在 Endpoints 资源上将此标签设置为 `"true"`，以指示 EndpointSliceMirroring
控制器不应使用 EndpointSlice 镜像此 Endpoints 资源。

### service.kubernetes.io/service-proxy-name {#servicekubernetesioservice-proxy-name}

类别：标签

示例：`service.kubernetes.io/service-proxy-name: "foo-bar"`

用于：Service

为这个标签设置一个值会告诉 kube-proxy 在执行代理操作时忽略此 Service。
这一标签使得用户能够为此 Service 使用替代的代理实现（例如，运行管理 nftables 的 DaemonSet）。
通过此字段，可以同时激活多个替代代理实现，例如，为每个替代代理实现设置唯一值，
以负责各自的 Service。

### experimental.windows.kubernetes.io/isolation-type（已弃用） {#experimental-windows-kubernetes-io-isolation-type}

类别：注解

示例：`experimental.windows.kubernetes.io/isolation-type: "hyperv"`

用于：Pod

此注解用于运行具有 Hyper-V 隔离的 Windows 容器。

从 v1.20 开始，此注解已弃用。v1.21 中移除了实验性 Hyper-V 支持。

### gateway.networking.k8s.io/generator

类别：注解

示例：`gateway.networking.k8s.io/generator: "ingress2gateway"`

用于：Gateway、HTTPRoute 以及其他 Gateway API 资源

此注解由自动生成 [Gateway API](/zh-cn/docs/concepts/services-networking/gateway/)
资源的工具添加。其取值用于标识创建此资源的工具（例如 `ingress2gateway`）。
此注解仅用于提供说明信息，不会影响任何 Gateway API 实现的行为。

### ingressclass.kubernetes.io/is-default-class {#ingressclass-kubernetes-io-is-default-class}

类别：注解

示例：`ingressclass.kubernetes.io/is-default-class: "true"`

用于：IngressClass

当单个 IngressClass 资源将此注解设置为 `"true"`时，新的未指定 Ingress 类的 Ingress
资源将被设置为此默认类。

### kubernetes.io/ingress.class（已弃用） {#kubernetes-io-ingress-class}

类别：注解

用于：Ingress

从 v1.18 开始，此注解被弃用，改为鼓励使用 `spec.ingressClassName`。

### kubernetes.io/cluster-service（已弃用）   {#kubernetes-io-cluster-service}

类别：Label

示例：`kubernetes.io/cluster-service: "true"`

用于：Service

此标签表示当值设置为 `true` 时，Service 向集群提供服务。
当你运行 `kubectl cluster-info` 时，该工具会查询具有此标签且值为 `true` 的 Service。

然而，在此任何 Service 上设置此标签已弃用。

### storageclass.kubernetes.io/is-default-class {#storageclass-kubernetes-io-is-default-class}

类别：注解

示例：`storageclass.kubernetes.io/is-default-class: "true"`

用于：StorageClass

当单个 StorageClass 资源将此注解设置为 `"true"` 时，新的未指定存储类的 PersistentVolumeClaim
资源将被设置为此默认类。

### alpha.kubernetes.io/provided-node-ip (alpha) {#alpha-kubernetes-io-provided-node-ip}

类别：注解

示例：`alpha.kubernetes.io/provided-node-ip: "10.0.0.1"`

用于：Node

kubelet 可以在 Node 上设置此注解来表示其配置的 IPv4 与/或 IPv6 地址。

如果 kubelet 被启动时 `--cloud-provider` 标志设置为任一云驱动（包括外部云驱动和传统树内云驱动）
kubelet 会在 Node 上设置此注解以表示从命令行标志（`--node-ip`）设置的 IP 地址。
云控制器管理器通过云驱动验证此 IP 是否有效。

### batch.kubernetes.io/job-completion-index {#batch-kubernetes-io-job-completion-index}

类别：注解、标签

示例：`batch.kubernetes.io/job-completion-index: "3"`

用于：Pod

kube-controller-manager 中的 Job 控制器为使用 Indexed
[完成模式](/zh-cn/docs/concepts/workloads/controllers/job/#completion-mode)创建的 Pod
设置此标签和注解。

请注意，[PodIndexLabel](/zh-cn/docs/reference/command-line-tools-reference/feature-gates/)
特性门控必须被启用，才能将其添加为 Pod 的**标签**，否则它只会用作注解。

### batch.kubernetes.io/cronjob-scheduled-timestamp

类别：注解

例子：`batch.kubernetes.io/cronjob-scheduled-timestamp: "2016-05-19T03:00:00-07:00"`

用于：CronJob 所控制的 Job 和 Pod

此注解在 Job 是 CronJob 的一部分时用于记录 Job 的原始（预期）创建时间戳。
控制平面会将该值设置为 RFC3339 格式的时间戳。如果 Job 属于设置了时区的 CronJob，
则时间戳以该时区为基准。否则，时间戳以 controller-manager 的本地时间为准。

### kubectl.kubernetes.io/default-container {#kubectl-kubernetes-io-default-container}

类别：注解

例子：`kubectl.kubernetes.io/default-container: "front-end-app"`

此注解的值是此 Pod 的默认容器名称。例如，未指定 `-c` 或 `--container` 标志时执行
`kubectl logs` 或 `kubectl exec` 命令将使用此默认容器。

### kubectl.kubernetes.io/default-logs-container（已弃用）   {#default-logs-container}

类别：注解

例子：`kubectl.kubernetes.io/default-logs-container: "front-end-app"`

此注解的值是针对此 Pod 的默认日志记录容器的名称。例如，不带 `-c` 或 `--container`
标志的 `kubectl logs` 将使用此默认容器。

此注解已被弃用。取而代之的是使用
[`kubectl.kubernetes.io/default-container`](#kubectl-kubernetes-io-default-container) 注解。
Kubernetes v1.25 及更高版本将忽略此注解。

### kubectl.kubernetes.io/last-applied-configuration

类别：注解

例子：**参见以下代码片段**

```yaml
    kubectl.kubernetes.io/last-applied-configuration: >
      {"apiVersion":"apps/v1","kind":"Deployment","metadata":{"annotations":{},"name":"example","namespace":"default"},"spec":{"selector":{"matchLabels":{"app.kubernetes.io/name":foo}},"template":{"metadata":{"labels":{"app.kubernetes.io/name":"foo"}},"spec":{"containers":[{"image":"container-registry.example/foo-bar:1.42","name":"foo-bar","ports":[{"containerPort":42}]}]}}}}
```

用于：所有对象

kubectl 命令行工具使用此注解作为一种旧的机制来跟踪变更。
该机制已被[服务器端应用](/zh-cn/docs/reference/using-api/server-side-apply/)取代。

### kubectl.kubernetes.io/restartedAt {#kubectl-k8s-io-restart-at}

类别：注解

例子：`kubectl.kubernetes.io/restartedAt: "2024-06-21T17:27:41Z"`

用于：Deployment、ReplicaSet、StatefulSet、DaemonSet、Pod

此注解包含资源（Deployment、ReplicaSet、StatefulSet 或 DaemonSet）的最新重启时间，
kubectl 通过触发一次 rollout 来强制创建新的 Pod。
`kubectl rollout restart <RESOURCE>` 命令触发资源重启时给资源的所有 Pod 的模板元数据打上此注解补丁。
在上述例子中，最新的重启时间显示为 2024 年 6 月 21 日 17:27:41 UTC。

你不应假设此注解代表最近一次更新的日期/时间；在上次手动触发的 rollout 之后，可能还进行了其他独立更改。

如果你手动在 Pod 上设置此注解，什么都不会发生。这个重启的副作用是工作负载管理和 Pod 模板化的工作方式所造成的。

### endpoints.kubernetes.io/over-capacity（已弃用）   {#endpoints-kubernetes-io-over-capacity}

类别：注解

例子：`endpoints.kubernetes.io/over-capacity: truncated`

用于：Endpoints

如果关联的  有超过 1000 个后备端点，
则将此注解添加到
[Endpoints](/zh-cn/docs/concepts/services-networking/service/#endpoints) 对象。
此注解表示 Endpoints 对象已超出容量，并且已将 Endpoints 数截断为 1000。

如果后端端点的数量低于 1000，则控制平面将移除此注解。

[Endpoints](/zh-cn/docs/reference/kubernetes-api/service-resources/endpoints-v1/)
API 已被弃用，推荐使用
[EndpointSlice](/zh-cn/docs/reference/kubernetes-api/service-resources/endpoint-slice-v1/)。
一个 Service 可以拥有多个 EndpointSlice 对象。因此，EndpointSlice 不需要截断。

### endpoints.kubernetes.io/last-change-trigger-time（已弃用）   {#endpoints-kubernetes-io-last-change-trigger-time}

类别：注解

例子：`endpoints.kubernetes.io/last-change-trigger-time: "2023-07-20T04:45:21Z"`

用于：Endpoints

此注解设置在 [Endpoints](/zh-cn/docs/concepts/services-networking/service/#endpoints) 对象上，
表示时间戳（此时间戳以 RFC 3339 日期时间字符串格式存储。例如，“2018-10-22T19:32:52.1Z”）。
这是某个 Pod 或 Service 对象发生变更并触发 Endpoints 对象变更的时间戳。

[Endpoints](/zh-cn/docs/reference/kubernetes-api/service-resources/endpoints-v1/)
API 已被弃用，推荐使用
[EndpointSlice](/zh-cn/docs/reference/kubernetes-api/service-resources/endpoint-slice-v1/)。

### control-plane.alpha.kubernetes.io/leader（已弃用） {#control-plane-alpha-kubernetes-io-leader}

类别：注解

例子：`control-plane.alpha.kubernetes.io/leader={"holderIdentity":"controller-0","leaseDurationSeconds":15,"acquireTime":"2023-01-19T13:12:57Z","renewTime":"2023-01-19T13:13:54Z","leaderTransitions":1}`

用于：Endpoints

之前使用
一个 [Endpoints](/zh-cn/docs/concepts/services-networking/service/#endpoints)
对象来协调 Kubernetes 控制平面的领导者分配。
此 Endpoints 对象包含一个带有以下详细信息的注解：

- 当前的领导者是谁。
- 获取当前领导权的时间。
- 租约（领导权）的持续时间，以秒为单位。
- 当前租约（当前领导权）应被续约的时间。
- 过去发生的领导权转换次数。

Kubernetes 现在使用[租约](/zh-cn/docs/concepts/architecture/leases/)来管理 Kubernetes 控制平面的领导者分配。

### batch.kubernetes.io/job-tracking（已弃用） {#batch-kubernetes-io-job-tracking}

类别：注解

例子：`batch.kubernetes.io/job-tracking: ""`

用于：Job

Job 上存在此注解表明控制平面正在[使用 Finalizer 追踪 Job](/zh-cn/docs/concepts/workloads/controllers/job/#job-tracking-with-finalizers)。

添加或删除此注解不再有效（Kubernetes v1.27 及更高版本），
所有 Job 均通过 Finalizer 进行追踪。

### job-name (deprecated) {#job-name}

类别：标签

示例：`job-name: "pi"`

用于：由 Job 控制的 Job 和 Pod

由 Kubernetes 1.27 开始，此标签被弃用。
Kubernetes 1.27 及更高版本忽略这个标签，改为具有 `job-name` 前缀的标签。

### controller-uid (deprecated) {#controller-uid}

类别：标签

示例：`controller-uid: "$UID"`

用于：由 Job 控制的 Job 和 Pod

由 Kubernetes 1.27 开始，此标签被弃用。
Kubernetes 1.27 及更高版本忽略这个标签，改为具有 `controller-uid` 前缀的标签。

### batch.kubernetes.io/job-name {#batchkubernetesio-job-name}

类别：标签

示例：`batch.kubernetes.io/job-name: "pi"`

用于：由 Job 控制的 Job 和 Pod

这个标签被用作一种用户友好的方式来获得与某个 Job 相对应的 Pod。
`job-name` 来自 Job 的 `name` 并且允许以一种简单的方式获得与 Job 对应的 Pod。

### batch.kubernetes.io/controller-uid {#batchkubernetesio-controller-uid}

类别：标签

示例：`batch.kubernetes.io/controller-uid: "$UID"`

用于：由 Job 控制的 Job 和 Pod

这个标签被用作一种编程方式来获得对应于某个 Job 的所有 Pod。
`controller-uid` 是在 `selector` 字段中设置的唯一标识符，
因此 Job 控制器可以获取所有对应的 Pod。

### scheduler.alpha.kubernetes.io/defaultTolerations {#scheduleralphakubernetesio-defaulttolerations}

类别：注解

例子：`scheduler.alpha.kubernetes.io/defaultTolerations: '[{"operator": "Equal", "value": "value1", "effect": "NoSchedule", "key": "dedicated-node"}]'`

用于：Namespace

此注解需要启用
[PodTolerationRestriction](/zh-cn/docs/reference/access-authn-authz/admission-controllers/#podtolerationrestriction)
准入控制器。此注解键允许为某个名字空间分配容忍度，在这个名字空间中创建的所有新 Pod 都会被添加这些容忍度。

### scheduler.alpha.kubernetes.io/tolerationsWhitelist {#schedulerkubernetestolerations-whitelist}

类别：注解

示例：`scheduler.alpha.kubernetes.io/tolerationsWhitelist: '[{"operator": "Exists", "effect": "NoSchedule", "key": "dedicated-node"}]'`

用于：名字空间

此注解只有在启用（Alpha）
[PodTolerationRestriction](/zh-cn/docs/reference/access-authn-authz/admission-controllers/#podtolerationrestriction)
控制器时才生效。注解值是一个 JSON 文档，它为它所注解的名字空间定义了一个允许容忍的列表。
当你创建一个 Pod 或修改其容忍度时，API 服务器将检查容忍度，以查看它们是否在允许列表中。
只有在检查成功的情况下，Pod 才被允操作。

### scheduler.alpha.kubernetes.io/preferAvoidPods（已弃用） {#scheduleralphakubernetesio-preferavoidpods}

类别：注解

用于：Node

此注解需要启用 [NodePreferAvoidPods 调度插件](/zh-cn/docs/reference/scheduling/config/#scheduling-plugins)。
该插件自 Kubernetes 1.22 起已被弃用。
请改用[污点和容忍度](/zh-cn/docs/concepts/scheduling-eviction/taint-and-toleration/)。

### node.kubernetes.io/not-ready {#node-kubernetes-io-not-ready}

类别：污点

例子：`node.kubernetes.io/not-ready: "NoExecute"`

用于：Node

Node 控制器通过监控 Node 的健康状况来检测 Node 是否准备就绪，并相应地添加或移除此污点。

### node.kubernetes.io/unreachable {#node-kubernetes-io-unreachable}

类别：污点

例子：`node.kubernetes.io/unreachable: "NoExecute"`

用于：Node

Node 控制器将此污点添加到对应[节点状况](/zh-cn/docs/concepts/architecture/nodes/#condition)
`Ready` 为 `Unknown` 的 Node 上。

### node.kubernetes.io/unschedulable {#node-kubernetes-io-unschedulable}

类别：污点

例子：`node.kubernetes.io/unschedulable: "NoSchedule"`

用于：Node

在初始化 Node 期间，为避免竞争条件，此污点将被添加到 Node 上。

### node.kubernetes.io/memory-pressure {#node-kubernetes-io-memory-pressure}

类别：污点

例子：`node.kubernetes.io/memory-pressure: "NoSchedule"`

用于：Node

kubelet 根据在 Node 上观察到的 `memory.available` 和 `allocatableMemory.available` 检测内存压力。
然后将观察到的值与可以在 kubelet 上设置的相应阈值进行比较，以确定是否应添加/移除 Node 状况和污点。

### node.kubernetes.io/disk-pressure {#node-kubernetes-io-disk-pressure}

类别：污点

例子：`node.kubernetes.io/disk-pressure :"NoSchedule"`

用于：Node

kubelet 根据在 Node 上观察到的 `imagefs.available`、`imagefs.inodesFree`、`nodefs.available`
和 `nodefs.inodesFree`（仅限 Linux ）检测磁盘压力。
然后将观察到的值与可以在 kubelet 上设置的相应阈值进行比较，以确定是否应添加/移除 Node 状况和污点。

### node.kubernetes.io/network-unavailable {#node-kubernetes-io-network-unavailable}

类别：污点

例子：`node.kubernetes.io/network-unavailable: "NoSchedule"`

用于：Node

当使用的云驱动指示需要额外的网络配置时，此注解最初由 kubelet 设置。
只有云上的路由被正确地配置了，此污点才会被云驱动移除。

### node.kubernetes.io/pid-pressure {#node-kubernetes-io-pid-pressure}

类别：污点

例子：`node.kubernetes.io/pid-pressure: "NoSchedule"`

用于：Node

kubelet 检查 `/proc/sys/kernel/pid_max` 大小的 D 值和 Kubernetes 在 Node 上消耗的 PID，
以获取可用 PID 数量，并将其作为 `pid.available` 指标值。
然后该指标与在 kubelet 上设置的相应阈值进行比较，以确定是否应该添加/移除 Node 状况和污点。

### node.kubernetes.io/out-of-service {#out-of-service}

类别：污点

例子：`node.kubernetes.io/out-of-service:NoExecute`

用于：Node

用户可以手动将污点添加到节点，标记其为停止服务。
如果一个节点被这个污点标记为停止服务，则该节点上的 Pod 将会在没有匹配的容忍时被强制删除，
并且针对在此节点上终止的 Pod 的卷分离操作将立即发生。
这允许停止服务的节点上的 Pod 快速在不同节点上恢复。

有关何时以及如何使用此污点的更多详细信息，
请参阅[非正常节点关闭](/zh-cn/docs/concepts/cluster-administration/node-shutdown/#non-graceful-node-shutdown)。

### node.cloudprovider.kubernetes.io/uninitialized {#node-cloudprovider-kubernetes-io-shutdown}

类别：污点

例子：`node.cloudprovider.kubernetes.io/uninitialized: "NoSchedule"`

用于：Node

在使用“外部”云驱动启动 kubelet 时，在 Node 上设置此污点以将其标记为不可用，直到来自
cloud-controller-manager 的控制器初始化此 Node，然后移除污点。

### node.cloudprovider.kubernetes.io/shutdown {#node-cloudprovider-kubernetes-io-shutdown}

类别：污点

例子：`node.cloudprovider.kubernetes.io/shutdown: "NoSchedule"`

用于：Node

如果 Node 处于云驱动所指定的关闭状态，则 Node 会相应地被设置污点，对应的污点和效果为
`node.cloudprovider.kubernetes.io/shutdown` 和 `NoSchedule`。

### feature.node.kubernetes.io/*

类别：标签

示例：`feature.node.kubernetes.io/network-sriov.capable: "true"`

用于：节点

这些特性作为标签在运行 NFD 的节点上的 KubernetesNode 对象中公布。
所有内置的标签都使用 feature.node.kubernetes.io 标签名字空间，并且格式为
`feature.node.kubernetes.io/<feature-name>: <true>`。
NFD 有许多用于创建特定于供应商和应用的标签的扩展点。
有关详细信息，请参阅[定制资源](https://kubernetes-sigs.github.io/node-feature-discovery/v0.12/usage/customization-guide)。

### nfd.node.kubernetes.io/master.version

类别：注解

示例：`nfd.node.kubernetes.io/master.version: "v0.6.0"`

用于：节点

对于调度 NFD-[master](https://kubernetes-sigs.github.io/node-feature-discovery/stable/usage/nfd-master.html)
的节点，此注解记录 NFD-master 的版本。它仅用于提供信息。

### nfd.node.kubernetes.io/worker.version

类别：注解

示例：`nfd.node.kubernetes.io/worker.version: "v0.4.0"`

用于：节点

这个注解记录 NFD-[worker](https://kubernetes-sigs.github.io/node-feature-discovery/stable/usage/nfd-worker.html)
的版本（如果在节点上运行了一个 NFD-worker 的话）。
此注解只用于提供信息。

### nfd.node.kubernetes.io/feature-labels

类别：注解

示例：`nfd.node.kubernetes.io/feature-labels: "cpu-cpuid.ADX,cpu-cpuid.AESNI,cpu-hardware_multithreading,kernel-version.full"`

用于：节点

此注解记录由 [Node Feature Discovery](https://kubernetes-sigs.github.io/node-feature-discovery/)（NFD）
管理的以逗号分隔的节点特性标签列表。NFD 将其用于内部机制。你不应该自己编辑这个注解。

### nfd.node.kubernetes.io/extended-resources

类别：注解

示例：`nfd.node.kubernetes.io/extended-resources: "accelerator.acme.example/q500,example.com/coprocessor-fx5"`

用于：节点

此注解记录由 [Node Feature Discovery](https://kubernetes-sigs.github.io/node-feature-discovery/)（NFD）
管理的以逗号分隔的[扩展资源](/zh-cn/docs/concepts/configuration/manage-resources-containers/#extended-resources)列表。
NFD 将其用于内部机制。你不应该自己编辑这个注解。

### nfd.node.kubernetes.io/node-name

类别：标签

例子：`nfd.node.kubernetes.io/node-name: node-1`

用于：Node

此标签指定哪个节点是 NodeFeature 对象的目标节点。
NodeFeature 对象的创建者必须设置此标签，而此对象的使用者应该使用此标签过滤为某个节点指定的特性。

这些节点特性发现（Node Feature Discovery，NFD）的标签或注解仅适用于运行 NFD 的节点。
要了解关于 NFD 及其组件的信息，
请访问官方[文档](https://kubernetes-sigs.github.io/node-feature-discovery/stable/get-started/)。

### service.beta.kubernetes.io/aws-load-balancer-access-log-emit-interval (beta) {#service-beta-kubernetes-io-aws-load-balancer-access-log-emit-interval}

示例：`service.beta.kubernetes.io/aws-load-balancer-access-log-emit-interval: "5"`

用于：Service

与 AWS 弹性负载均衡集成的云控制器管理器会根据此注解为 Service 配置负载均衡器。
此注解值决定负载均衡器写入日志条目的频率。例如，如果你将该值设置为 5，则日志的写入间隔为 5 秒。

### service.beta.kubernetes.io/aws-load-balancer-access-log-enabled (beta) {#service-beta-kubernetes-io-aws-load-balancer-access-log-enabled}

示例：`service.beta.kubernetes.io/aws-load-balancer-access-log-s3-bucket-name: example`

用于：Service

与 AWS 弹性负载均衡集成的云控制器管理器会根据此注解为 Service 配置负载均衡器。
如果你将此注解设置为 "true"，则访问日志将被启用。

### service.beta.kubernetes.io/aws-load-balancer-access-log-s3-bucket-name (beta) {#service-beta-kubernetes-io-aws-load-balancer-access-log-s3-bucket-name}

示例：`service.beta.kubernetes.io/aws-load-balancer-access-log-s3-bucket-prefix: "/example"`

用于：Service

与 AWS 弹性负载均衡集成的云控制器管理器会根据此注解为 Service 配置负载均衡器。
负载均衡器将日志写入到一个你指定名称的 S3 桶。

### service.beta.kubernetes.io/aws-load-balancer-access-log-s3-bucket-prefix (beta) {#service-beta-kubernetes-io-aws-load-balancer-access-log-s3-bucket-prefix}

示例：`service.beta.kubernetes.io/aws-load-balancer-access-log-enabled: "/example"`

用于：Service

与 AWS 弹性负载均衡集成的云控制器管理器会根据此注解为 Service 配置负载均衡器。
负载均衡器用你指定的前缀写入日志对象。

### service.beta.kubernetes.io/aws-load-balancer-additional-resource-tags (beta) {#service-beta-kubernetes-io-aws-load-balancer-additional-resource-tags}

示例：`service.beta.kubernetes.io/aws-load-balancer-additional-resource-tags: "Environment=demo,Project=example"`

用于：Service

与 AWS 弹性负载均衡集成的云控制器管理器会根据此注解取值中逗号分隔的键/值对为负载均衡器配置标记（这是 AWS 的一个概念）。

### service.beta.kubernetes.io/aws-load-balancer-alpn-policy (beta) {#service-beta-kubernetes-io-aws-load-balancer-alpn-policy}

示例：`service.beta.kubernetes.io/aws-load-balancer-alpn-policy: HTTP2Optional`

用于：Service

[AWS 负载均衡器控制器](https://kubernetes-sigs.github.io/aws-load-balancer-controller/)使用此注解。
参见 AWS 负载均衡器控制器文档中的[注解](https://kubernetes-sigs.github.io/aws-load-balancer-controller/latest/guide/service/annotations/)。

### service.beta.kubernetes.io/aws-load-balancer-attributes (beta) {#service-beta-kubernetes-io-aws-load-balancer-attributes}

示例：`service.beta.kubernetes.io/aws-load-balancer-attributes: "deletion_protection.enabled=true"`

用于：Service

[AWS 负载均衡器控制器](https://kubernetes-sigs.github.io/aws-load-balancer-controller/)使用此注解。
参见 AWS 负载均衡器控制器文档中的[注解](https://kubernetes-sigs.github.io/aws-load-balancer-controller/latest/guide/service/annotations/)。

### service.beta.kubernetes.io/aws-load-balancer-backend-protocol (beta) {#service-beta-kubernetes-io-aws-load-balancer-backend-protocol}

示例：`service.beta.kubernetes.io/aws-load-balancer-backend-protocol: tcp`

用于：Service

与 AWS 弹性负载均衡集成的云控制器管理器会根据此注解取值配置负载均衡器的监听器。

### service.beta.kubernetes.io/aws-load-balancer-connection-draining-enabled (beta) {#service-beta-kubernetes-io-aws-load-balancer-connection-draining-enabled}

示例：`service.beta.kubernetes.io/aws-load-balancer-connection-draining-enabled: "false"`

用于：Service

与 AWS 弹性负载均衡集成的云控制器管理器会根据此注解取值配置负载均衡器。
负载均衡器的连接排空设置取决于你所设置的值。

### service.beta.kubernetes.io/aws-load-balancer-connection-draining-timeout (beta) {#service-beta-kubernetes-io-aws-load-balancer-connection-draining-timeout}

示例：`service.beta.kubernetes.io/aws-load-balancer-connection-draining-timeout: "60"`

用于：Service

如果你为 `type: LoadBalancer` 的 Service 配置[连接排空](#service-beta-kubernetes-io-aws-load-balancer-connection-draining-enabled)，
且你使用 AWS 云服务，则集成机制将根据此注解来配置排空期。
你所设置的值决定了排空超时秒数。

### service.beta.kubernetes.io/aws-load-balancer-ip-address-type (beta) {#service-beta-kubernetes-io-aws-load-balancer-ip-address-type}

示例：`service.beta.kubernetes.io/aws-load-balancer-ip-address-type: ipv4`

用于：Service

[AWS 负载均衡器控制器](https://kubernetes-sigs.github.io/aws-load-balancer-controller/)使用此注解。
参见 AWS 负载均衡器控制器文档中的[注解](https://kubernetes-sigs.github.io/aws-load-balancer-controller/latest/guide/service/annotations/)。

### service.beta.kubernetes.io/aws-load-balancer-connection-idle-timeout (beta) {#service-beta-kubernetes-io-aws-load-balancer-connection-idle-timeout}

示例：`service.beta.kubernetes.io/aws-load-balancer-connection-idle-timeout: "60"`

用于：Service

与 AWS 弹性负载均衡集成的云控制器管理器会根据此注解配置负载均衡器。
负载均衡器配置了一个空闲超时时间（以秒为单位）应用到其连接。
如果在空闲超时时间到期之前没有发送或接收任何数据，负载均衡器将关闭连接。

### service.beta.kubernetes.io/aws-load-balancer-cross-zone-load-balancing-enabled (beta) {#service-beta-kubernetes-io-aws-load-balancer-cross-zone-load-balancing-enabled}

示例：`service.beta.kubernetes.io/aws-load-balancer-cross-zone-load-balancing-enabled: "true"`

用于：Service

与 AWS 弹性负载均衡集成的云控制器管理器会根据此注解配置负载均衡器。如果你将此注解设置为 "true"，
每个负载均衡器节点将在所有启用的[可用区](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/using-regions-availability-zones.html#concepts-availability-zones)中的注册目标上均匀地分发请求。
如果你禁用跨区负载均衡，则每个负载均衡器节点仅在其可用区中跨注册目标均匀地分发请求。

### service.beta.kubernetes.io/aws-load-balancer-eip-allocations (beta) {#service-beta-kubernetes-io-aws-load-balancer-eip-allocations}

示例：`service.beta.kubernetes.io/aws-load-balancer-eip-allocations: "eipalloc-01bcdef23bcdef456,eipalloc-def1234abc4567890"`

用于：Service

与 AWS 弹性负载均衡集成的云控制器管理器会根据此注解配置负载均衡器。
取值是逗号分隔的弹性 IP 地址分配 ID 列表。

此注解仅与 `type: LoadBalancer` 的 Service 相关，其中负载均衡器是 AWS Network Load Balancer。

### service.beta.kubernetes.io/aws-load-balancer-extra-security-groups (beta) {#service-beta-kubernetes-io-aws-load-balancer-extra-security-groups}

示例：`service.beta.kubernetes.io/aws-load-balancer-extra-security-groups: "sg-12abcd3456,sg-34dcba6543"`

用于：Service

与 AWS 弹性负载均衡集成的云控制器管理器会根据此注解配置负载均衡器。
此注解值是一个逗号分隔的附加 AWS VPC 安全组列表，用于配置负载均衡器。

### service.beta.kubernetes.io/aws-load-balancer-healthcheck-healthy-threshold (beta) {#service-beta-kubernetes-io-aws-load-balancer-healthcheck-healthy-threshold}

示例：`service.beta.kubernetes.io/aws-load-balancer-healthcheck-healthy-threshold: "3"`

用于：Service

与 AWS 弹性负载均衡集成的云控制器管理器会根据此注解配置负载均衡器。
此注解值指定后端需要连续成功多少次健康检查才能被视为流量健康。

### service.beta.kubernetes.io/aws-load-balancer-healthcheck-interval (beta) {#service-beta-kubernetes-io-aws-load-balancer-healthcheck-interval}

示例：`service.beta.kubernetes.io/aws-load-balancer-healthcheck-interval: "30"`

用于：Service

与 AWS 弹性负载均衡集成的云控制器管理器会根据此注解配置负载均衡器。
此注解值指定负载均衡器进行健康检查探测之间的间隔秒数。

### service.beta.kubernetes.io/aws-load-balancer-healthcheck-path (beta) {#service-beta-kubernetes-io-aws-load-balancer-healthcheck-papth}

示例：`service.beta.kubernetes.io/aws-load-balancer-healthcheck-path: /healthcheck`

用于：Service

与 AWS 弹性负载均衡集成的云控制器管理器会根据此注解配置负载均衡器。
此注解值决定了 HTTP 健康检查所用的 URL 的路径部分。

### service.beta.kubernetes.io/aws-load-balancer-healthcheck-port (beta) {#service-beta-kubernetes-io-aws-load-balancer-healthcheck-port}

示例：`service.beta.kubernetes.io/aws-load-balancer-healthcheck-port: "24"`

用于：Service

与 AWS 弹性负载均衡集成的云控制器管理器会根据此注解配置负载均衡器。
此注解值决定了负载均衡器执行健康检查时连接到哪个端口。

### service.beta.kubernetes.io/aws-load-balancer-healthcheck-protocol (beta) {#service-beta-kubernetes-io-aws-load-balancer-healthcheck-protocol}

示例：`service.beta.kubernetes.io/aws-load-balancer-healthcheck-protocol: TCP`

用于：Service

与 AWS 弹性负载均衡集成的云控制器管理器会根据此注解配置负载均衡器。
此注解值决定了负载均衡器如何检查后端目标的健康。

### service.beta.kubernetes.io/aws-load-balancer-healthcheck-timeout (beta) {#service-beta-kubernetes-io-aws-load-balancer-healthcheck-timeout}

示例：`service.beta.kubernetes.io/aws-load-balancer-healthcheck-timeout: "3"`

用于：Service

与 AWS 弹性负载均衡集成的云控制器管理器会根据此注解配置负载均衡器。
此注解值指定探测还未成功之前将自动视为已失败的秒数。

### service.beta.kubernetes.io/aws-load-balancer-healthcheck-unhealthy-threshold (beta) {#service-beta-kubernetes-io-aws-load-balancer-healthcheck-unhealthy-threshold}

示例：`service.beta.kubernetes.io/aws-load-balancer-healthcheck-unhealthy-threshold: "3"`

用于：Service

与 AWS 弹性负载均衡集成的云控制器管理器会根据此注解配置负载均衡器。
此注解值指定后端需要连续多少次失败的健康检查才被视为流量不健康。

### service.beta.kubernetes.io/aws-load-balancer-internal (beta) {#service-beta-kubernetes-io-aws-load-balancer-internal}

示例：`service.beta.kubernetes.io/aws-load-balancer-internal: "true"`

用于：Service

与 AWS 弹性负载均衡集成的云控制器管理器会根据此注解配置负载均衡器。
当你将此注解设置为 "true" 时，此集成机制将配置一个内部负载均衡器。

如果你使用 [AWS 负载均衡器控制器](https://kubernetes-sigs.github.io/aws-load-balancer-controller/)，
参见 [`service.beta.kubernetes.io/aws-load-balancer-scheme`](#service-beta-kubernetes-io-aws-load-balancer-scheme)。

### service.beta.kubernetes.io/aws-load-balancer-manage-backend-security-group-rules (beta) {#service-beta-kubernetes-io-aws-load-balancer-manage-backend-security-group-rules}

示例：`service.beta.kubernetes.io/aws-load-balancer-manage-backend-security-group-rules: "true"`

用于：Service

[AWS 负载均衡器控制器](https://kubernetes-sigs.github.io/aws-load-balancer-controller/)使用此注解。
参见 AWS 负载均衡器控制器文档中的[注解](https://kubernetes-sigs.github.io/aws-load-balancer-controller/latest/guide/service/annotations/)。

### service.beta.kubernetes.io/aws-load-balancer-name (beta) {#service-beta-kubernetes-io-aws-load-balancer-name}

示例：`service.beta.kubernetes.io/aws-load-balancer-name: my-elb`

用于：Service

如果你对 Service 上设置了这个注解，并且还使用 `service.beta.kubernetes.io/aws-load-balancer-type: "external"`
为该 Service 添加了注解，并在集群中使用了
[AWS 负载均衡器控制器](https://kubernetes-sigs.github.io/aws-load-balancer-controller/)，那么
AWS 负载均衡器控制器将该负载均衡器的名称设置为针对这个注解设置的值。

参见 AWS 负载均衡器控制器文档中的[注解](https://kubernetes-sigs.github.io/aws-load-balancer-controller/latest/guide/service/annotations/)。

### service.beta.kubernetes.io/aws-load-balancer-nlb-target-type (beta) {#service-beta-kubernetes-io-aws-load-balancer-nlb-target-type}

示例：`service.beta.kubernetes.io/aws-load-balancer-nlb-target-type: "true"`

用于：Service

[AWS 负载均衡器控制器](https://kubernetes-sigs.github.io/aws-load-balancer-controller/)使用此注解。
参见 AWS 负载均衡器控制器文档中的[注解](https://kubernetes-sigs.github.io/aws-load-balancer-controller/latest/guide/service/annotations/)。

### service.beta.kubernetes.io/aws-load-balancer-private-ipv4-addresses (beta) {#service-beta-kubernetes-io-aws-load-balancer-private-ipv4-addresses}

示例：`service.beta.kubernetes.io/aws-load-balancer-private-ipv4-addresses: "198.51.100.0,198.51.100.64"`

用于：Service

[AWS 负载均衡器控制器](https://kubernetes-sigs.github.io/aws-load-balancer-controller/)使用此注解。
参见 AWS 负载均衡器控制器文档中的[注解](https://kubernetes-sigs.github.io/aws-load-balancer-controller/latest/guide/service/annotations/)。

### service.beta.kubernetes.io/aws-load-balancer-proxy-protocol (beta) {#service-beta-kubernetes-io-aws-load-balancer-proxy-protocol}

示例：`service.beta.kubernetes.io/aws-load-balancer-proxy-protocol: "*"`

用于：Service

官方的 Kubernetes 与 AWS 弹性负载均衡集成会根据此注解配置负载均衡器。
唯一允许的值是 `"*"`，表示负载均衡器应该使用 PROXY 协议将 TCP 连接封装到后端 Pod 中。

### service.beta.kubernetes.io/aws-load-balancer-scheme (beta) {#service-beta-kubernetes-io-aws-load-balancer-scheme}

示例：`service.beta.kubernetes.io/aws-load-balancer-scheme: internal`

用于：Service

[AWS 负载均衡器控制器](https://kubernetes-sigs.github.io/aws-load-balancer-controller/)使用此注解。
参见 AWS 负载均衡器控制器文档中的[注解](https://kubernetes-sigs.github.io/aws-load-balancer-controller/latest/guide/service/annotations/)。

### service.beta.kubernetes.io/aws-load-balancer-security-groups（已弃用） {#service-beta-kubernetes-io-aws-load-balancer-security-groups}

例子：`service.beta.kubernetes.io/aws-load-balancer-security-groups: "sg-53fae93f,sg-8725gr62r"`

用于：Service

AWS 负载均衡器控制器使用此注解来指定要附加到 AWS 负载均衡器的安全组的逗号分隔列表。
安全名称和 ID 均被支持，其中名称匹配 `Name` 标记，而不是 `groupName` 属性。

当将此注解添加到 Service 时，负载均衡器控制器会将注解引用的安全组附加到负载均衡器上。
如果你省略了此注解，AWS 负载均衡器控制器会自动创建一个新的安全组并将其附加到负载均衡器上。

Kubernetes v1.27 及更高版本不直接设置或读取此注解。然而，AWS 负载均衡器控制器
（作为 Kubernetes 项目的一部分）仍在使用
`service.beta.kubernetes.io/aws-load-balancer-security-groups` 注解。

### service.beta.kubernetes.io/load-balancer-source-ranges (deprecated) {#service-beta-kubernetes-io-load-balancer-source-ranges}

示例：`service.beta.kubernetes.io/load-balancer-source-ranges: "192.0.2.0/25"`

用于：Service

[AWS 负载均衡器控制器](https://kubernetes-sigs.github.io/aws-load-balancer-controller/)使用此注解。
你应该为 Service 设置 `.spec.loadBalancerSourceRanges` 作为替代方案。

### service.beta.kubernetes.io/aws-load-balancer-ssl-cert (beta) {#service-beta-kubernetes-io-aws-load-balancer-ssl-cert}

示例：`service.beta.kubernetes.io/aws-load-balancer-ssl-cert: "arn:aws:acm:us-east-1:123456789012:certificate/12345678-1234-1234-1234-123456789012"`

用于：Service

官方与 AWS 弹性负载均衡的集成会根据此注解为 `type: LoadBalancer` 的服务配置 TLS。
该注解的值是负载均衡器的监听器应该使用的 X.509 证书的 AWS 资源名称（ARN）。

（TLS 协议基于一种更老的、简称为 SSL 的技术）。

### service.beta.kubernetes.io/aws-load-balancer-ssl-negotiation-policy (beta) {#service-beta-kubernetes-io-aws-load-balancer-ssl-negotiation-policy}

示例：`service.beta.kubernetes.io/aws-load-balancer-ssl-negotiation-policy: ELBSecurityPolicy-TLS-1-2-2017-01`

官方与 AWS 弹性负载均衡的集成会根据此注解为 `type: LoadBalancer` 的服务配置 TLS。
该注解的值是与客户端对等方进行 TLS 协商的 AWS 策略的名称。

### service.beta.kubernetes.io/aws-load-balancer-ssl-ports (beta) {#service-beta-kubernetes-io-aws-load-balancer-ssl-ports}

示例：`service.beta.kubernetes.io/aws-load-balancer-ssl-ports: "*"`

官方与 AWS 弹性负载均衡的集成会根据此注解为 `type: LoadBalancer` 的服务配置 TLS。
此注解的值可以是 `"*"`（这意味着所有负载均衡器的端口应使用 TLS）或逗号分隔的端口号列表。

### service.beta.kubernetes.io/aws-load-balancer-subnets (beta) {#service-beta-kubernetes-io-aws-load-balancer-subnets}

示例：`service.beta.kubernetes.io/aws-load-balancer-subnets: "private-a,private-b"`

Kubernetes 官方与 AWS 的集成使用此注解来配置负载均衡器，并决定在哪些 AWS 可用区部署托管的负载均衡服务。
该值可以是逗号分隔的子网名称列表或逗号分隔的子网 ID 列表。

### service.beta.kubernetes.io/aws-load-balancer-target-group-attributes (beta) {#service-beta-kubernetes-io-aws-load-balancer-target-group-attributes}

示例：`service.beta.kubernetes.io/aws-load-balancer-target-group-attributes: "stickiness.enabled=true,stickiness.type=source_ip"`

用于：Service

[AWS 负载均衡器控制器](https://kubernetes-sigs.github.io/aws-load-balancer-controller/)使用此注解。
参见 AWS 负载均衡器控制器文档中的[注解](https://kubernetes-sigs.github.io/aws-load-balancer-controller/latest/guide/service/annotations/)。

### service.beta.kubernetes.io/aws-load-balancer-target-node-labels (beta) {#service-beta-kubernetes-io-aws-target-node-labels}

示例：`service.beta.kubernetes.io/aws-load-balancer-target-node-labels: "kubernetes.io/os=Linux,topology.kubernetes.io/region=us-east-2"`

Kubernetes 官方与 AWS 的集成使用此注解来确定集群中的哪些节点应被视为负载均衡器的有效目标。

### service.beta.kubernetes.io/aws-load-balancer-type (beta) {#service-beta-kubernetes-io-aws-load-balancer-type}

示例：`service.beta.kubernetes.io/aws-load-balancer-type: external`

Kubernetes 官方与 AWS 的集成使用此注解来决定 AWS 云提供商是否应管理 `type: LoadBalancer` 的 Service。

有两个允许的值：

`nlb`
: 云控制器管理器配置 Network Load Balancer

`external`
: 云控制器管理器不配置任何负载均衡器

如果你在 AWS 上部署 `type: LoadBalancer` 的 Service，并且没有设置任何
`service.beta.kubernetes.io/aws-load-balancer-type` 注解，AWS 集成将部署经典的弹性负载均衡器。
这种行为是不带注解的默认行为，除非你另有指定。

当你针对 `type: LoadBalancer` 的服务将此注解设置为 `external`，
并且你的集群中已经成功部署了 AWS 负载均衡器控制器时，
AWS 负载均衡器控制器将尝试根据服务规约部署一个负载均衡器。

不要在现有 Service 对象上修改或添加 `service.beta.kubernetes.io/aws-load-balancer-type` 注解。
参阅 AWS 关于此主题的文档以了解更多细节。

### service.beta.kubernetes.io/azure-load-balancer-disable-tcp-reset（已弃用） {#service-beta-kubernetes-azure-load-balancer-disble-tcp-reset}

例子：`service.beta.kubernetes.io/azure-load-balancer-disable-tcp-reset: "false"`

用于：Service

此注解仅适用于由 Azure 标准负载均衡器支持的服务。
此注解用于指定负载均衡器是否应在空闲超时时禁用或启用 TCP 重置。
如果启用，它有助于提升应用行为的可预测度、检测连接的终止以及移除过期的连接并发起新的连接等。
你可以将值设置为 true 或 false。

更多细节参阅[负载均衡器 TCP 重置](https://learn.microsoft.com/zh-cn/azure/load-balancer/load-balancer-tcp-reset)。

 

此注解已弃用。

### pod-security.kubernetes.io/enforce {#pod-security-kubernetes-io-enforce}

类别：标签

例子：`pod-security.kubernetes.io/enforce: "baseline"`

用于：Namespace

值**必须**是 `privileged`、`baseline` 或 `restricted` 之一，它们对应于
[Pod 安全标准](/zh-cn/docs/concepts/security/pod-security-standards)级别。
特别地，`enforce` 标签**禁止**在带标签的 Namespace 中创建任何不符合指示级别要求的 Pod。

请参阅[在名字空间级别实施 Pod 安全性](/zh-cn/docs/concepts/security/pod-security-admission)了解更多信息。

### pod-security.kubernetes.io/enforce-version {#pod-security-kubernetes-io-enforce-version}

类别：标签

例子：`pod-security.kubernetes.io/enforce-version: ""`

用于：Namespace

值**必须**是 `latest` 或格式为 `v<MAJOR>.<MINOR>` 的有效 Kubernetes 版本。
此注解决定了在验证提交的 Pod 时要应用的
[Pod 安全标准](/zh-cn/docs/concepts/security/pod-security-standards)策略的版本。

请参阅[在名字空间级别实施 Pod 安全性](/zh-cn/docs/concepts/security/pod-security-admission)了解更多信息。

### pod-security.kubernetes.io/audit {#pod-security-kubernetes-io-audit}

类别：标签

例子：`pod-security.kubernetes.io/audit: "baseline"`

用于：Namespace

值**必须**是与 [Pod 安全标准](/zh-cn/docs/concepts/security/pod-security-standards) 级别相对应的
`privileged`、`baseline` 或 `restricted` 之一。
具体来说，`audit` 标签不会阻止在带标签的 Namespace 中创建不符合指示级别要求的 Pod，
但会向该 Pod 添加审计注解。

请参阅[在名字空间级别实施 Pod 安全性](/zh-cn/docs/concepts/security/pod-security-admission)了解更多信息。

### pod-security.kubernetes.io/audit-version {#pod-security-kubernetes-io-audit-version}

类别：标签

例子：`pod-security.kubernetes.io/audit-version: ""`

用于：Namespace

值**必须**是 `latest` 或格式为 `v<MAJOR>.<MINOR>` 的有效 Kubernetes 版本。
此注解决定了在验证提交的 Pod 时要应用的
[Pod 安全标准](/zh-cn/docs/concepts/security/pod-security-standards)策略的版本。

请参阅[在名字空间级别实施 Pod 安全性](/zh-cn/docs/concepts/security/pod-security-admission)了解更多信息。

### pod-security.kubernetes.io/warn {#pod-security-kubernetes-io-warn}

类别：标签

例子：`pod-security.kubernetes.io/warn: "baseline"`

用于：Namespace

值**必须**是与 [Pod 安全标准](/zh-cn/docs/concepts/security/pod-security-standards)级别相对应的
`privileged`、`baseline` 或 `restricted` 之一。特别地，
`warn` 标签不会阻止在带标签的 Namespace 中创建不符合指示级别概述要求的 Pod，但会在这样做后向用户返回警告。
请注意，在创建或更新包含 Pod 模板的对象时也会显示警告，例如 Deployment、Job、StatefulSet 等。

请参阅[在名字空间级别实施 Pod 安全性](/zh-cn/docs/concepts/security/pod-security-admission)了解更多信息。

### pod-security.kubernetes.io/warn-version {#pod-security-kubernetes-io-warn-version}

类别：标签

例子：`pod-security.kubernetes.io/warn-version: ""`

用于：Namespace

值**必须**是 `latest` 或格式为 `v<MAJOR>.<MINOR>` 的有效 Kubernetes 版本。
此注解决定了在验证提交的 Pod 时要应用的
[Pod 安全标准](/zh-cn/docs/concepts/security/pod-security-standards)策略的版本。
请注意，在创建或更新包含 Pod 模板的对象时也会显示警告，
例如 Deployment、Job、StatefulSet 等。

请参阅[在名字空间级别实施 Pod 安全性](/zh-cn/docs/concepts/security/pod-security-admission)了解更多信息。

### rbac.authorization.kubernetes.io/autoupdate

类别：注解

例子：`rbac.authorization.kubernetes.io/autoupdate: "false"`

用于：ClusterRole、ClusterRoleBinding、Role、RoleBinding

当在 kube-apiserver 创建的默认 RBAC 对象上将此注解设置为 `"true"` 时，
这些对象会在服务器启动时自动更新以添加缺少的权限和主体（额外的权限和主体留在原处）。
要防止自动更新特定的 Role 或 RoleBinding，请将此注解设置为 `"false"`。
如果你创建自己的 RBAC 对象并将此注解设置为 `"false"`，则 `kubectl auth reconcile`
（允许协调在中给出的任意 RBAC 对象）
尊重此注解并且不会自动添加缺少的权限和主体。

### kubernetes.io/psp（已弃用） {#kubernetes-io-psp}

类别：注解

例如：`kubernetes.io/psp: restricted`

用于：Pod

这个注解只在你使用 [PodSecurityPolicies](/zh-cn/docs/concepts/security/pod-security-policy/) 时才有意义。
Kubernetes v 不支持 PodSecurityPolicy API。

当 PodSecurityPolicy 准入控制器接受一个 Pod 时，会修改该 Pod，并给这个 Pod 添加此注解。
注解的值是用来对 Pod 进行验证检查的 PodSecurityPolicy 的名称。

### seccomp.security.alpha.kubernetes.io/pod (非功能性) {#seccomp-security-alpha-kubernetes-io-pod}

类别：注解

用于：Pod

v1.25 之前的 Kubernetes 允许你使用此注解配置 seccomp 行为。
请参考[使用 seccomp 限制容器的系统调用](/zh-cn/docs/tutorials/security/seccomp/)，
了解为 Pod 指定 seccomp 限制的受支持方法。

### container.seccomp.security.alpha.kubernetes.io/[NAME] (非功能性) {#container-seccomp-security-alpha-kubernetes-io}

类别：注解

用于：Pod

v1.25 之前的 Kubernetes 允许你使用此注解配置 seccomp 行为。
请参考[使用 seccomp 限制容器的系统调用](/zh-cn/docs/tutorials/security/seccomp/)
了解为 Pod 指定 seccomp 限制的受支持方法。

### snapshot.storage.kubernetes.io/allow-volume-mode-change {#allow-volume-mode-change}

类别：注解

例子：`snapshot.storage.kubernetes.io/allow-volume-mode-change: "true"`

用于：VolumeSnapshotContent

值可以是 `true` 或者 `false`。取值决定了当从 VolumeSnapshot 创建 PersistentVolumeClaim 时，
用户是否可以修改源卷的模式。

更多信息请参阅[转换快照的卷模式](/zh-cn/docs/concepts/storage/volume-snapshots/#convert-volume-mode)和
[Kubernetes CSI 开发者文档](https://kubernetes-csi.github.io/docs/)。

### scheduler.alpha.kubernetes.io/critical-pod（已弃用）{#scheduler-alpha-kubernetes-io-critical-pod}

类别：注解

例子：`scheduler.alpha.kubernetes.io/critical-pod: ""`

用于：Pod

此注解让 Kubernetes 控制平面知晓某个 Pod 是一个关键的 Pod，这样 descheduler
将不会移除该 Pod。

从 v1.16 开始，此注解被移除，取而代之的是
[Pod 优先级](/zh-cn/docs/concepts/scheduling-eviction/pod-priority-preemption/)。

### jobset.sigs.k8s.io/jobset-name

类别：标签、注解

例子：`jobset.sigs.k8s.io/jobset-name: "my-jobset"`

用于：Job、Pod

此标签/注解用于存储 Job 或 Pod 所属的 JobSet 的名称。
[JobSet](https://jobset.sigs.k8s.io) 是一个你可以部署到 Kubernetes 集群中的扩展 API。

### jobset.sigs.k8s.io/replicatedjob-replicas

类别：标签、注解

例子：`jobset.sigs.k8s.io/replicatedjob-replicas: "5"`

用于：Job、Pod

此标签/注解指定 ReplicatedJob 副本的数量。

### jobset.sigs.k8s.io/replicatedjob-name

类别：标签、注解

例子：`jobset.sigs.k8s.io/replicatedjob-name: "my-replicatedjob"`

用于：Job、Pod

此标签或注解保存 Job 或 Pod 所属的 ReplicatedJob 的名称。

### jobset.sigs.k8s.io/job-index

类别：标签、注解

例子：`jobset.sigs.k8s.io/job-index: "0"`

用于：Job、Pod

此标签/注解由 JobSet 控制器设置在其子 Job 和 Pod 上。
它包含 Job 副本在其父 ReplicatedJob 中的索引。

### jobset.sigs.k8s.io/job-key

类别：标签、注解

例子：`jobset.sigs.k8s.io/job-key: "0f1e93893c4cb372080804ddb9153093cb0d20cefdd37f653e739c232d363feb"`

用于：Job、Pod

JobSet 控制器在 JobSet 的子 Job 和 Pod 上设置此标签（以及键名相同的注解）。
取值为名字空间内 Job 名称的 SHA256 哈希。

### alpha.jobset.sigs.k8s.io/exclusive-topology

类别：注解

例子：`alpha.jobset.sigs.k8s.io/exclusive-topology: "zone"`

用于：JobSet、Job

你可以在 [JobSet](https://jobset.sigs.k8s.io) 上设置此标签/注解，
以确保在拓扑组层面实现互斥性的 Job 调度。
你也可以在 ReplicatedJob 模板中定义此标签或注解。有关细节查阅 JobSet 文档。

### alpha.jobset.sigs.k8s.io/node-selector

类别：注解

例子：`alpha.jobset.sigs.k8s.io/node-selector: "true"`

用于：Job、Pod

此注解可以被应用到 JobSet 上。当此注解被设置时，
JobSet 控制器通过添加节点选择算符和容忍度来修改 Job 及其对应的 Pod。
这一设置可以确保在拓扑域层面实现作业的排斥性调度，
基于策略设置，禁止这些 Pod 被调度到特定节点上。

### alpha.jobset.sigs.k8s.io/namespaced-job

类别：标签

例子：`alpha.jobset.sigs.k8s.io/namespaced-job: "default_myjobset-replicatedjob-0"`

用于：Node

此标签可以被自动或手动设置到节点上（例如，集群自动扩缩器）。
当 `alpha.jobset.sigs.k8s.io/node-selector` 被设置为 `"true"` 时，
JobSet 控制器会向此节点标签添加 nodeSelector
（以及下一节讨论的针对 `alpha.jobset.sigs.k8s.io/no-schedule` 污点的容忍度）。

### alpha.jobset.sigs.k8s.io/no-schedule

类别：污点

例子：`alpha.jobset.sigs.k8s.io/no-schedule: "NoSchedule"`

用于：Node

此污点可以被自动或手动设置在节点上（例如，集群自动扩缩器）。
当 `alpha.jobset.sigs.k8s.io/node-selector` 设置为 `"true"` 时，
JobSet 控制器会向此节点污点添加容忍度
（以及上一节讨论的针对 `alpha.jobset.sigs.k8s.io/namespaced-job` 标签的节点选择算符）。

### jobset.sigs.k8s.io/coordinator

类别：注解、标签

例子：`jobset.sigs.k8s.io/coordinator: "myjobset-workers-0-0.headless-svc"`

用于：Job、Pod

此注解/标签在 Job 和 Pod 上用于存储一个稳定的网络端点，
以便在 [JobSet](https://jobset.sigs.k8s.io) 规约定义了 .spec.coordinator 字段时，
可以访问 `coordinator` Pod。

## 用于审计的注解    {#annotations-used-for-audit}

- [`authorization.k8s.io/decision`](/zh-cn/docs/reference/labels-annotations-taints/audit-annotations/#authorization-k8s-io-decision)
- [`authorization.k8s.io/reason`](/zh-cn/docs/reference/labels-annotations-taints/audit-annotations/#authorization-k8s-io-reason)
- [`insecure-sha1.invalid-cert.kubernetes.io/$hostname`](/zh-cn/docs/reference/labels-annotations-taints/audit-annotations/#insecure-sha1-invalid-cert-kubernetes-io-hostname)
- [`missing-san.invalid-cert.kubernetes.io/$hostname`](/zh-cn/docs/reference/labels-annotations-taints/audit-annotations/#missing-san-invalid-cert-kubernetes-io-hostname)
- [`pod-security.kubernetes.io/audit-violations`](/zh-cn/docs/reference/labels-annotations-taints/audit-annotations/#pod-security-kubernetes-io-audit-violations)
- [`pod-security.kubernetes.io/enforce-policy`](/zh-cn/docs/reference/labels-annotations-taints/audit-annotations/#pod-security-kubernetes-io-enforce-policy)
- [`pod-security.kubernetes.io/exempt`](/zh-cn/docs/reference/labels-annotations-taints/audit-annotations/#pod-security-kubernetes-io-exempt)
- [`validation.policy.admission.k8s.io/validation_failure`](/zh-cn/docs/reference/labels-annotations-taints/audit-annotations/#validation-policy-admission-k8s-io-validation-failure)

在[审计注解](/zh-cn/docs/reference/labels-annotations-taints/audit-annotations/)页面上查看更多详细信息。

## kubeadm

### kubeadm.alpha.kubernetes.io/cri-socket (已弃用) {#kubeadm-alpha-kubernetes-io-cri-socket}

类别：注解

例子：`kubeadm.alpha.kubernetes.io/cri-socket: unix:///run/containerd/container.sock`

用于：Node

从 v1.34 开始，此注解已弃用，kubeadm 不再主动设置和使用它。

### kubeadm.kubernetes.io/etcd.advertise-client-urls  {#etcd-advertise-client-urls}

类别：注解

例子：`kubeadm.kubernetes.io/etcd.advertise-client-urls: https://172.17.0.18:2379`

用于：Pod

kubeadm 为本地管理的 etcd Pod 设置的注解，用来跟踪 etcd 客户端应连接到的 URL 列表。
这主要用于 etcd 集群健康检查目的。

### kubeadm.kubernetes.io/kube-apiserver.advertise-address.endpoint {#kube-apiserver-advertise-address-endpoint}

类别：注解

例子：`kubeadm.kubernetes.io/kube-apiserver.advertise-address.endpoint: https://172.17.0.18:6443`

用于：Pod

kubeadm 为本地管理的 `kube-apiserver` Pod 设置的注解，用以跟踪该 API 服务器实例的公开宣告地址/端口端点。

### kubeadm.kubernetes.io/component-config.hash {#component-config-hash}

类别：注解

用于：ConfigMap

例子：`kubeadm.kubernetes.io/component-config.hash: 2c26b46b68ffc68ff99b453c1d30413413422d706483bfa0f98a5e886266e7ae`

kubeadm 为它所管理的 ConfigMaps 设置的注解，用于配置组件。它包含一个哈希（SHA-256）值，
用于确定用户是否应用了不同于特定组件的 kubeadm 默认设置的设置。

### node-role.kubernetes.io/control-plane

类别：标签

用于：节点

用来指示该节点用于运行控制平面组件的标记标签。Kubeadm 工具将此标签应用于其管理的控制平面节点。
其他集群管理工具通常也会设置此污点。

你可以使用此标签来标记控制平面节点，以便更容易地将 Pod 仅安排到这些节点上，
或者避免在控制平面上运行 Pod。如果设置了此标签，
[EndpointSlice 控制器](/zh-cn/docs/concepts/services-networking/topology-aware-routing/#implementation-control-plane)在计算拓扑感知提示时将忽略该节点。

### node-role.kubernetes.io/*

类别：标签

示例：`node-role.kubernetes.io/control-plane:NoSchedule`

用于：Node

当你希望标记节点角色时，可以为 Node 添加此可选标签。
只要标签的整体键名符合对象标签的[语法和字符集规则](/zh-cn/docs/concepts/overview/working-with-objects/labels/#syntax-and-character-set)，
就可以用此标签设置节点的角色（标签键 `/` 后面的文本为节点角色名）。

Kubernetes 定义了一个特定的节点角色：**control-plane（控制平面）**。你可以使用标签
[`node-role.kubernetes.io/control-plane`](#node-role-kubernetes-io-control-plane)
来标记节点的这一角色。

### node-role.kubernetes.io/control-plane {#node-role-kubernetes-io-control-plane-taint}

类别：污点

示例：`node-role.kubernetes.io/control-plane:NoSchedule`

用于：节点

Kubeadm 应用在控制平面节点上的污点, 用来限制启动 Pod，并且只允许特定 Pod 可调度到这些节点上。

如果应用此污点，则控制平面节点只允许对其进行关键工作负载调度。可以在特定节点上使用以下命令手动移除此污点。

```shell
kubectl taint nodes <节点名称> node-role.kubernetes.io/control-plane:NoSchedule-
```

### node-role.kubernetes.io/master（已弃用） {#node-role-kubernetes-io-master-taint}

类别：污点

用于：Node

例子：`node-role.kubernetes.io/master:NoSchedule`

kubeadm 先前应用在控制平面节点上的污点，仅允许在其上调度关键工作负载。
替换为 [`node-role.kubernetes.io/control-plane`](#node-role-kubernetes-io-control-plane-taint)；
kubeadm 不再设置或使用这个已弃用的污点。

### resource.kubernetes.io/admin-access {resource-kubernetes-io-admin-access}

类别：标签

示例：`resource.kubernetes.io/admin-access: "true"`

用于：Namespace

用于授予某个名字空间内对特定 `resource.k8s.io` API 类别的管理访问权限。
当此标签在名字空间上设置为取值 `"true"`（区分大小写）时，允许在任何名字空间作用域下的
`resource.k8s.io` API 类别中使用 `adminAccess: true`。
目前，此权限适用于 `ResourceClaim` 和 `ResourceClaimTemplate` 对象。

更多信息请参阅[动态资源分配的管理员访问权限](/zh-cn/docs/concepts/scheduling-eviction/dynamic-resource-allocation/#enabling-admin-access)。
