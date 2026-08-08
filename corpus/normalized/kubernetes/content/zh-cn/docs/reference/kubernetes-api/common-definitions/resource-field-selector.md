`import "k8s.io/api/core/v1"`

ResourceFieldSelector 表示容器资源（CPU，内存）及其输出格式。

<hr>

- **resource** (string)，必需

  
  必需：选择的资源。

- **containerName** (string)

  
  容器名称：对卷必需，对环境变量可选。

- **divisor** (<a href="">Quantity</a>)

  
  指定所公开的资源的输出格式，默认值为 “1”。
