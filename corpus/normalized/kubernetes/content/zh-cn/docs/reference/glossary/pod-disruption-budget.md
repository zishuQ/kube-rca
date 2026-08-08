[Pod 干扰预算（Pod Disruption Budget，PDB）](/zh-cn/docs/concepts/workloads/pods/disruptions/)
使应用所有者能够为多实例应用创建一个对象，来确保一定数量的具有指定标签的
 在任何时候都不会被主动驱逐。

PDB 无法防止非主动的干扰，但是会计入预算（Budget）。
