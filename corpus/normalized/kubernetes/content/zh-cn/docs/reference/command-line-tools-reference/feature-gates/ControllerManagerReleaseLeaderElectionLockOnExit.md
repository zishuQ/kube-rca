启用 `kube-controller-manager` 在领导者转换期间主动释放其领导者选举锁，
而不是等待锁的 TTL 过期。
这允许更快地选举新的领导者。
