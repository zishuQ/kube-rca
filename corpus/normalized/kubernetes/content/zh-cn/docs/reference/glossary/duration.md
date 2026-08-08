表示时间量的字符串值。

（Kubernetes 中）持续时间的格式基于 Go 编程语言中的 [`time.Duration`](https://pkg.go.dev/time#Duration) 类型。

在使用持续时间的 Kubernetes API 中，该值表示为一系列非负整数与时间单位后缀的组合。
你可以设置多个时间量，并且持续时间是这些时间量的总和。
有效的时间单位为 "ns"、"µs"（或 "us"）、"ms"、"s"、"m" 和 "h"。

例如：`5s` 代表时长为五秒，`1m30s` 代表时长为一分三十秒。
