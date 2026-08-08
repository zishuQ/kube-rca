为 `ResourceSlice` 中的设备启用 list 类型属性字段（`bools`、`ints`、`strings`、`versions`），
允许设备为单个属性通告多个值。

启用时，`matchAttribute` 使用集合交集（set-intersection）语义（所有选定设备的属性值集合必须有非空交集），
`distinctAttribute` 使用成对不相交语义（集合不得共享值）。
标量属性保持向后兼容，被视为单例集合。

还为 CEL 设备选择器表达式添加了 `includes()` 辅助函数，
该函数可用于标量和列表类型属性。

有关更多信息，请参阅动态资源分配文档中的
[list 类型属性](/zh-cn/docs/concepts/scheduling-eviction/dynamic-resource-allocation/#list-type-attributes)。
