允许 kubelet TLS 服务器在指定的证书文件发生变化时更新其证书。

此特性在 kubelet 配置中指定了 `tlsCertFile` 和 `tlsPrivateKeyFile` 时非常有用。
对于其他情况，例如使用 TLS 引导启动时，此特性门控无效。
