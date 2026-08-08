启用封装和转换逻辑，将卷操作从 RBD 的内嵌插件路由到 Ceph RBD CSI 插件。
此特性要求 CSIMigration 和 csiMigrationRBD 特性标志均被启用，
且集群中安装并配置了 Ceph CSI 插件。

此特性门控已被弃用，以鼓励使用 `InTreePluginRBDUnregister` 特性门控。
后者会禁止注册内嵌的 RBD 插件。
