配置 `kube-controller-manager` 以向每个命名空间发布名为 `kube-root-ca.crt` 的
。
这个 ConfigMap 包含一个 CA 证书包，用于验证与 kube-apiserver 的连接。
更多细节参阅[绑定的服务账户令牌](https://github.com/kubernetes/enhancements/blob/master/keps/sig-auth/1205-bound-service-account-tokens/README.md)。
