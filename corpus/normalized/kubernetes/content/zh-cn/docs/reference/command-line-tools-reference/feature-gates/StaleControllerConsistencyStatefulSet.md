启用 StatefulSet 控制器中的相应行为，以确保在对同一 StatefulSet 进行额外协调之前，
先观察之前对 API 服务器的写入操作。
这样做是为了防止过期的缓存导致对 StatefulSet 的错误或虚假更新。
