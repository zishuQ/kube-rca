## 

kubectl 用于控制 Kubernetes 集群管理器。

参阅更多细节：
https://kubernetes.io/zh-cn/docs/reference/kubectl/

```bash
kubectl [flags]
```

## 

<table style="width: 100%; table-layout: fixed;">
<colgroup>
<col span="1" style="width: 10px;" />
<col span="1" />
</colgroup>
<tbody>

<tr>
<td colspan="2">--as string</td>
</tr>
<tr>
<td></td>
<td style="line-height: 130%; word-wrap: break-word;">
<p>

操作所用的伪装用户名。用户可以是常规用户或命名空间中的服务账号。
</p>
</td>
</tr>

<tr>
<td colspan="2">--as-group strings</td>
</tr>
<tr>
<td></td>
<td style="line-height: 130%; word-wrap: break-word;">
<p>

操作所用的伪装用户组，此标志可以被重复设置以指定多个组。
</p>
</td>
</tr>

<tr>
<td colspan="2">--as-uid string</td>
</tr>
<tr>
<td></td>
<td style="line-height: 130%; word-wrap: break-word;">
<p>

操作所用的伪装 UID。
</p>
</td>
</tr>

<tr>
<td colspan="2">--as-user-extra strings</td>
</tr>
<tr>
<td></td>
<td style="line-height: 130%; word-wrap: break-word;">
<p>
 
用户额外信息，用于伪装操作，此标志可以重复使用，为同一个键指定多个值。
</p>
</td>
</tr>

<tr>
<td colspan="2">--cache-dir string&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;默认值："$HOME/.kube/cache"</td>
</tr>
<tr>
<td></td>
<td style="line-height: 130%; word-wrap: break-word;">
<p>

默认缓存目录。
</p>
</td>
</tr>

<tr>
<td colspan="2">--certificate-authority string</td>
</tr>
<tr>
<td></td>
<td style="line-height: 130%; word-wrap: break-word;">
<p>

证书机构的证书文件的路径。
</p>
</td>
</tr>

<tr>
<td colspan="2">--client-certificate string</td>
</tr>
<tr>
<td></td>
<td style="line-height: 130%; word-wrap: break-word;">
<p>

TLS 客户端证书文件的路径。
</p>
</td>
</tr>

<tr>
<td colspan="2">--client-key string</td>
</tr>
<tr>
<td></td>
<td style="line-height: 130%; word-wrap: break-word;">
<p>

TLS 客户端密钥文件的路径。
</p>
</td>
</tr>

<tr>
<td colspan="2">--cluster string</td>
</tr>
<tr>
<td></td>
<td style="line-height: 130%; word-wrap: break-word;">
<p>

要使用的 kubeconfig 中的集群名称。
</p>
</td>
</tr>

<tr>
<td colspan="2">--context string</td>
</tr>
<tr>
<td></td>
<td style="line-height: 130%; word-wrap: break-word;">
<p>

要使用的 kubeconfig 上下文的名称。
</p>
</td>
</tr>

<tr>
<td colspan="2">--disable-compression</td>
</tr>
<tr>
<td></td>
<td style="line-height: 130%; word-wrap: break-word;">
<p>

如果为 true，则对服务器所有请求的响应不再压缩。
</p>
</td>
</tr>

<tr>
<td colspan="2">-h, --help</td>
</tr>
<tr>
<td></td>
<td style="line-height: 130%; word-wrap: break-word;">
<p>

kubectl 操作的帮助命令。
</p>
</td>
</tr>

<tr>
<td colspan="2">--insecure-skip-tls-verify</td>
</tr>
<tr>
<td></td>
<td style="line-height: 130%; word-wrap: break-word;">
<p>

如果为 true，则不检查服务器证书的有效性。这将使你的 HTTPS 连接不安全。
</p>
</td>
</tr>

<tr>
<td colspan="2">--kubeconfig string</td>
</tr>
<tr>
<td></td>
<td style="line-height: 130%; word-wrap: break-word;">
<p>

CLI 请求要使用的 kubeconfig 文件的路径。
</p>
</td>
</tr>

<tr>
<td colspan="2">--kuberc string</td>
</tr>
<tr>
<td></td>
<td style="line-height: 130%; word-wrap: break-word;">
<p>

用于偏好设置的 kuberc 文件的路径。可以通过导出 KUBECTL_KUBERC=false
特性门控或关闭 KUBERC=off 特性门控来禁用此功能。
</p>
</td>
</tr>

<tr>
<td colspan="2">--match-server-version</td>
</tr>
<tr>
<td></td>
<td style="line-height: 130%; word-wrap: break-word;">
<p>

要求服务器版本与客户端版本匹配。
</p>
</td>
</tr>

<tr>
<td colspan="2">-n, --namespace string</td>
</tr>
<tr>
<td></td>
<td style="line-height: 130%; word-wrap: break-word;">
<p>

如果存在，则是此 CLI 请求的命名空间范围。
</p>
</td>
</tr>

<tr>
<td colspan="2">--password string</td>
</tr>
<tr>
<td></td>
<td style="line-height: 130%; word-wrap: break-word;">
<p>

对 API 服务器进行基本身份验证所用的密码。
</p>
</td>
</tr>

<tr>
<td colspan="2">--profile string&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;默认值："none"</td>
</tr>
<tr>
<td></td>
<td style="line-height: 130%; word-wrap: break-word;">
<p>

要记录的性能分析信息。可选值为（none|cpu|heap|goroutine|threadcreate|block|mutex|trace）。
</p>
</td>
</tr>

<tr>
<td colspan="2">--profile-output string&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;默认值："profile.pprof"</td>
</tr>
<tr>
<td></td>
<td style="line-height: 130%; word-wrap: break-word;">
<p>

性能分析信息要写入的目标文件的名称。
</p>
</td>
</tr>

<tr>
<td colspan="2">--request-timeout string&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;默认值："0"</td>
</tr>
<tr>
<td></td>
<td style="line-height: 130%; word-wrap: break-word;">
<p>

在放弃某个服务器请求之前等待的时长。非零值应包含相应的时间单位（例如 1s、2m、3h）。
值为零表示请求不会超时。
</p>
</td>
</tr>

<tr>
<td colspan="2">-s, --server string</td>
</tr>
<tr>
<td></td>
<td style="line-height: 130%; word-wrap: break-word;"><p>

Kubernetes API 服务器的地址和端口。
</p>
</td>
</tr>

<tr>
<td colspan="2">--storage-driver-buffer-duration duration&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;默认值：1m0s</td>
</tr>
<tr>
<td></td>
<td style="line-height: 130%; word-wrap: break-word;"><p>

对存储驱动的写入操作将被缓存的时长；缓存的操作会作为一个事务提交给非内存后端。
</p>
</td>
</tr>

<tr>
<td colspan="2">--storage-driver-db string&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;默认值："cadvisor"</td>
</tr>
<tr>
<td></td>
<td style="line-height: 130%; word-wrap: break-word;">
<p>

数据库名称。
</p>
</td>
</tr>

<tr>
<td colspan="2">--storage-driver-host string&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;默认值："localhost:8086"</td>
</tr>
<tr>
<td></td>
<td style="line-height: 130%; word-wrap: break-word;">
<p>

数据库 host:port
</p>
</td>
</tr>

<tr>
<td colspan="2">--storage-driver-password string&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;默认值："root"</td>
</tr>
<tr>
<td></td>
<td style="line-height: 130%; word-wrap: break-word;">
<p>

数据库密码。
</p>
</td>
</tr>

<tr>
<td colspan="2">--storage-driver-secure</td>
</tr>
<tr>
<td></td><td style="line-height: 130%; word-wrap: break-word;"><p>

使用与数据库的安全连接。
</p>
</td>
</tr>

<tr>
<td colspan="2">--storage-driver-table string&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;默认值："stats"</td>
</tr>
<tr>
<td></td>
<td style="line-height: 130%; word-wrap: break-word;">
<p>

表名。
</p>
</td>
</tr>

<tr>
<td colspan="2">--storage-driver-user string&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;默认值："root"</td>
</tr>
<tr>
<td></td><td style="line-height: 130%; word-wrap: break-word;"><p>

数据库用户名。
</p>
</td>
</tr>

<tr>
<td colspan="2">--tls-server-name string</td>
</tr>
<tr>
<td></td><td style="line-height: 130%; word-wrap: break-word;"><p>

服务器证书验证所用的服务器名称。如果未提供，则使用与服务器通信所用的主机名。
</p></td>
</tr>

<tr>
<td colspan="2">--token string</td>
</tr>
<tr>
<td></td><td style="line-height: 130%; word-wrap: break-word;"><p>

向 API 服务器进行身份验证的持有者令牌。
</p></td>
</tr>

<tr>
<td colspan="2">--user string</td>
</tr>
<tr>
<td></td><td style="line-height: 130%; word-wrap: break-word;"><p>

要使用的 kubeconfig 用户的名称。
</p></td>
</tr>

<tr>
<td colspan="2">--username string</td>
</tr>
<tr>
<td></td><td style="line-height: 130%; word-wrap: break-word;"><p>

对 API 服务器进行基本身份验证时所用的用户名。
</p>
</td>
</tr>

<tr>
<td colspan="2">--version version[=true]</td>
</tr>
<tr>
<td></td>
<td style="line-height: 130%; word-wrap: break-word;">
<p>

--version, --version=raw 打印版本信息并退出；--version=vX.Y.Z... 设置报告的版本。
</p>
</td>
</tr>

<tr>
<td colspan="2">--warnings-as-errors</td>
</tr>
<tr>
<td></td>
<td style="line-height: 130%; word-wrap: break-word;">
<p>

将从服务器收到的警告视为错误，并以非零退出码退出。
</p>
</td>
</tr>

</tbody>
</table>

## 

* [kubectl annotate](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_annotate/) - 更新资源上的注解
* [kubectl api-resources](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_api-resources/) - 打印服务器上所支持的 API 资源
* [kubectl api-versions](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_api-versions/) - 以“组/版本”的格式输出服务端所支持的 API 版本
* [kubectl apply](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_apply/) - 基于文件名或标准输入，将新的配置应用到资源上
* [kubectl attach](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_attach/) - 挂接到一个正在运行的容器

* [kubectl auth](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_auth/) - 检查授权信息
* [kubectl autoscale](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_autoscale/) - 对一个资源对象
  （Deployment、ReplicaSet 或 ReplicationController）进行自动扩缩
* [kubectl certificate](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_certificate/) - 修改证书资源
* [kubectl cluster-info](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_cluster-info/) - 显示集群信息
* [kubectl completion](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_completion/) - 根据已经给出的 Shell（bash 或 zsh），输出 Shell 补全后的代码
* [kubectl config](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_config/) - 修改 kubeconfig 配置文件

* [kubectl cordon](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_cordon/) - 标记节点为不可调度的
* [kubectl cp](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_cp/) - 将文件和目录拷入/拷出容器
* [kubectl create](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_create/) - 通过文件或标准输入来创建资源
* [kubectl debug](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_debug/) - 创建用于排查工作负载和节点故障的调试会话
* [kubectl delete](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_delete/) - 通过文件名、标准输入、资源和名字删除资源，
  或者通过资源和标签选择算符来删除资源

* [kubectl describe](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_describe/) - 显示某个资源或某组资源的详细信息
* [kubectl diff](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_diff/) - 显示目前版本与将要应用的版本之间的差异
* [kubectl drain](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_drain/) - 腾空节点，准备维护
* [kubectl edit](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_edit/) - 修改服务器上的某资源
* [kubectl events](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_events/) - 列举事件
* [kubectl exec](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_exec/) - 在容器中执行命令
* [kubectl explain](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_explain/) - 显示资源文档说明
* [kubectl expose](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_expose/) - 给定 ReplicationController、Service、Deployment 或 Pod，
  将其暴露为新的 kubernetes Service

* [kubectl get](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_get/) - 显示一个或者多个资源
* [kubectl kuberc](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_kuberc/) - 管理 kuberc 配置文件
* [kubectl kustomize](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_kustomize/) - 基于目录或远程 URL 内容构建 kustomization 目标
* [kubectl label](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_label/) - 更新资源的标签
* [kubectl logs](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_logs/) - 输出 Pod 中某容器的日志
* [kubectl options](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_options/) - 打印所有命令都支持的共有参数列表
* [kubectl patch](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_patch/) - 更新某资源中的字段

* [kubectl plugin](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_plugin/) - 提供与插件交互的工具
* [kubectl port-forward](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_port-forward/) - 将一个或者多个本地端口转发到 Pod
* [kubectl proxy](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_proxy/) - 运行一个 kubernetes API 服务器代理
* [kubectl replace](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_replace/) - 基于文件名或标准输入替换资源
* [kubectl rollout](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_rollout/) - 管理资源的上线
* [kubectl run](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_run/) - 在集群中使用指定镜像启动容器

* [kubectl scale](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_scale/) - 为一个 Deployment、ReplicaSet 或
  ReplicationController 设置一个新的规模值
* [kubectl set](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_set/) - 为对象设置功能特性
* [kubectl taint](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_taint/) - 在一个或者多个节点上更新污点配置
* [kubectl top](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_top/) - 显示资源（CPU/内存/存储）使用率
* [kubectl uncordon](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_uncordon/) - 标记节点为可调度的
* [kubectl version](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_version/) - 打印客户端和服务器的版本信息
* [kubectl wait](https://kubernetes.io/zh-cn/docs/reference/kubectl/generated/kubectl_wait/) - 实验级特性：等待一个或多个资源达到某种状态
