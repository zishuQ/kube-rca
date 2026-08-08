这是 Kubernetes 文档的参考部分。

## API 参考  {#api-reference}

* [术语表](/zh-cn/docs/reference/glossary/) —— 一个全面的、标准化的 Kubernetes 术语表
* [Kubernetes API 参考](/zh-cn/docs/reference/kubernetes-api/)
* [Kubernetes API 单页参考 ](/docs/reference/generated/kubernetes-api//)
* [使用 Kubernetes API ](/zh-cn/docs/reference/using-api/) —— Kubernetes 的 API 概述
* [API 的访问控制](/zh-cn/docs/reference/access-authn-authz/) —— 关于 Kubernetes 如何控制 API 访问的详细信息
* [常见的标签、注解和污点](/zh-cn/docs/reference/labels-annotations-taints/)

## 官方支持的客户端库   {#officially-supported-client-libraries}

如果你需要通过编程语言调用 Kubernetes API，你可以使用[客户端库](/zh-cn/docs/reference/using-api/client-libraries/)。
以下是官方支持的客户端库：

- [Kubernetes Go 语言客户端库](https://github.com/kubernetes/client-go/)
- [Kubernetes Python 语言客户端库](https://github.com/kubernetes-client/python)
- [Kubernetes Java 语言客户端库](https://github.com/kubernetes-client/java)
- [Kubernetes JavaScript 语言客户端库](https://github.com/kubernetes-client/javascript)
- [Kubernetes C# 语言客户端库](https://github.com/kubernetes-client/csharp)
- [Kubernetes Haskell 语言客户端库](https://github.com/kubernetes-client/haskell)

## CLI

* [kubectl](/zh-cn/docs/reference/kubectl/) —— 主要的 CLI 工具，用于运行命令和管理 Kubernetes 集群。
  * [JSONPath](/zh-cn/docs/reference/kubectl/jsonpath/) —— 通过 kubectl 使用
    [JSONPath 表达式](https://goessner.net/articles/JsonPath/)的语法指南。
* [kubeadm](/zh-cn/docs/reference/setup-tools/kubeadm/) —— 此 CLI 工具可轻松配置安全的 Kubernetes 集群。

## 组件  {#components}

* [kubelet](/zh-cn/docs/reference/command-line-tools-reference/kubelet/) ——
  在每个节点上运行的主代理。kubelet 接收一组 PodSpec 并确保其所描述的容器健康地运行。
* [kube-apiserver](/zh-cn/docs/reference/command-line-tools-reference/kube-apiserver/) ——
  REST API，用于验证和配置 API 对象（如 Pod、服务或副本控制器等）的数据。
* [kube-controller-manager](/zh-cn/docs/reference/command-line-tools-reference/kube-controller-manager/) ——
  一个守护进程，其中包含 Kubernetes 所附带的核心控制回路。
* [kube-proxy](/zh-cn/docs/reference/command-line-tools-reference/kube-proxy/) ——
  可进行简单的 TCP/UDP 流转发或针对一组后端执行轮流 TCP/UDP 转发。
* [kube-scheduler](/zh-cn/docs/reference/command-line-tools-reference/kube-scheduler/) ——
  一个调度程序，用于管理可用性、性能和容量。
  
  * [调度策略](/zh-cn/docs/reference/scheduling/policies)
  * [调度配置](/zh-cn/docs/reference/scheduling/config#profiles)

* 应该在控制平面和工作节点上打开的[端口和协议](/zh-cn/docs/reference/networking/ports-and-protocols/)列表

## 配置 API   {#config-apis}

本节包含用于配置 kubernetes 组件或工具的 "未发布" API 的文档。
尽管这些 API 对于用户或操作者使用或管理集群来说是必不可少的，
它们大都没有以 RESTful 的方式在 API 服务器上公开。

* [kubeconfig（v1）](/zh-cn/docs/reference/config-api/kubeconfig.v1/)
* [kuberc（v1alpha1）](/zh-cn/docs/reference/config-api/kuberc.v1alpha1/)和
  [kuberc (v1beta1)](/docs/reference/config-api/kuberc.v1beta1/)
* [kube-apiserver 准入（v1）](/zh-cn/docs/reference/config-api/apiserver-admission.v1/)
* [kube-apiserver 配置（v1alpha1）](/zh-cn/docs/reference/config-api/apiserver-config.v1alpha1/)和
  [kube-apiserver 配置（v1beta1）](/zh-cn/docs/reference/config-api/apiserver-config.v1beta1/)和
  [kube-apiserver 配置（v1）](/zh-cn/docs/reference/config-api/apiserver-config.v1/)
* [kube-apiserver 事件速率限制（v1alpha1）](/zh-cn/docs/reference/config-api/apiserver-eventratelimit.v1alpha1/)
* [kubelet 配置（v1alpha1）](/zh-cn/docs/reference/config-api/kubelet-config.v1alpha1/)、
  [kubelet 配置（v1beta1）](/zh-cn/docs/reference/config-api/kubelet-config.v1beta1/)和
  [kubelet 配置（v1）](/zh-cn/docs/reference/config-api/kubelet-config.v1/)
* [kubelet 凭据驱动（v1）](/zh-cn/docs/reference/config-api/kubelet-credentialprovider.v1/)
* [kube-scheduler 配置（v1）](/zh-cn/docs/reference/config-api/kube-scheduler-config.v1/)
* [kube-controller-manager 配置（v1alpha1）](/docs/reference/config-api/kube-controller-manager-config.v1alpha1/)
* [kube-proxy 配置（v1alpha1）](/zh-cn/docs/reference/config-api/kube-proxy-config.v1alpha1/)
* [`audit.k8s.io/v1` API](/zh-cn/docs/reference/config-api/apiserver-audit.v1/)
* [客户端身份认证 API（v1beta1）](/zh-cn/docs/reference/config-api/client-authentication.v1beta1/)和
  [客户端身份认证 API（v1）](/zh-cn/docs/reference/config-api/client-authentication.v1/)
* [WebhookAdmission 配置（v1）](/zh-cn/docs/reference/config-api/apiserver-webhookadmission.v1/)
* [ImagePolicy API（v1alpha1）](/zh-cn/docs/reference/config-api/imagepolicy.v1alpha1/)

## kubeadm 的配置 API   {#config-api-for-kubeadm}

* [v1beta3](/zh-cn/docs/reference/config-api/kubeadm-config.v1beta3/)
* [v1beta4](/zh-cn/docs/reference/config-api/kubeadm-config.v1beta4/)

## 外部 API    {#external-apis}

这些是 Kubernetes 项目所定义的 API，但不是由核心项目实现的：

* [指标 API（v1beta1）](/zh-cn/docs/reference/external-api/metrics.v1beta1/)
* [自定义指标 API（v1beta2）](/zh-cn/docs/reference/external-api/custom-metrics.v1beta2)
* [外部指标 API（v1beta1）](/zh-cn/docs/reference/external-api/external-metrics.v1beta1)

## 设计文档   {#design-docs}

Kubernetes 功能的设计文档归档，不妨考虑从
[Kubernetes 架构](https://git.k8s.io/design-proposals-archive/architecture/architecture.md)和
[Kubernetes 设计概述](https://git.k8s.io/design-proposals-archive)开始阅读。

## 编码

诸如 
之类的工具可以处理不同的格式/编码。这些包括：

* [CBOR](https://cbor.io/)，用于网络，但**不**可作为 kubectl 输出格式使用。
  * 请参阅 [CBOR 资源编码](/zh-cn/docs/reference/using-api/api-concepts/#cbor-encoding)
* [JSON](https://www.json.org/)，可作为 `kubectl` 输出格式使用，也用于 HTTP 层。
* [KYAML](/zh-cn/docs/reference/encodings/kyaml)，YAML 的 Kubernetes 方言。
  * KYAML 本质上是一种**输出格式**；任何可以向 Kubernetes 提供 KYAML 的地方，
    也可以提供任何其他有效的 YAML 输入。
* [YAML](https://yaml.org/)，可作为 `kubectl` 输出格式使用，也用于 HTTP 层。

Kubernetes 还拥有一个自定义的
[protobuf 编码](/zh-cn/docs/reference/using-api/api-concepts/#protobuf-encoding)，
该编码仅用于 HTTP 消息。

`kubectl` 工具支持一些其他的输出格式，例如**自定义列**；
请参阅 kubectl 参考文档中的[输出格式](/zh-cn/docs/reference/kubectl/#output-options)。
