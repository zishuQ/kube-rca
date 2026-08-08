停止在 kubelet 和卷控制器中注册 vSphere 内嵌插件，
并启用封装和转换逻辑，将卷操作从 vSphere 内嵌插件路由到 vSphere CSI 插件。
这需要启用 CSIMigration 和 CSIMigrationvSphere 特性标志，
并在集群中的所有节点上安装和配置 vSphere CSI 插件。
该特性标志已被废弃，取而代之的是能防止注册内嵌 vSphere 插件的
`InTreePluginvSphereUnregister` 特性标志。
