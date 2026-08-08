启用 ReplicaSet 控制器中的相应行为，以确保在对同一 ReplicaSet 进行其他数据协调之前，
先观察之前对 API 服务器的写入操作。
这样做是为了防止过期的缓存导致对 ReplicaSet 的错误或虚假更新。
