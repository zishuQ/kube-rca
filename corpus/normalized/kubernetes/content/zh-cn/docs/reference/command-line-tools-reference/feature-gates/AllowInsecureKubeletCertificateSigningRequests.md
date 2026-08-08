针对签名者为 kubelet 的 [CertificateSigningRequest）](/zh-cn/docs/reference/access-authn-authz/certificate-signing-requests/#certificate-signing-requests)，
禁用节点准入检查。除非禁用此特性门控，
否则 Kubernetes 会强制要求新的 kubelet 证书的 `commonName` 为 `system:node:$nodeName`。
