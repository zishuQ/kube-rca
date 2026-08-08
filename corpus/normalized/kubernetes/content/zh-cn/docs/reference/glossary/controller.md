在 Kubernetes 中，控制器通过监控
的公共状态，并致力于将当前状态转变为期望的状态。

 													   
												  

控制器（的一部分）
通过 监控你的集群中的公共状态。

其中一些控制器是运行在控制平面内部的，对 Kubernetes 来说，他们提供核心控制操作。
比如：部署控制器（deployment controller）、守护控制器（daemonset controller）、
命名空间控制器（namespace controller）、持久化数据卷控制器（persistent volume controller）（等）
都是运行在  中的。
