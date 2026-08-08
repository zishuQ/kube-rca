Kubernetes 有两个官方博客，同时 CNCF 也有[其自己的博客](https://www.cncf.io/blog/)，
你也可以在 CNCF 博客上面撰写 Kubernetes 相关内容。对于 Kubernetes 主博客，
我们（Kubernetes 项目）希望发布具有不同视角和特定关注点的文章，这些文章需与 Kubernetes 有所关联。

除极少数特殊情况外，我们只发布未在其他任何地方提交过或发表过的内容。

参阅[博客指南](/zh-cn/docs/contribute/blog/guidelines/#what-we-publish)了解更多相关要求。

## Kubernetes 官方博客   {#official-kubernetes-blogs}

### 主博客   {#main-blog}

[Kubernetes 主博客](/zh-cn/blog/)由 Kubernetes 项目组发布新特性、社区报告以及可能与
Kubernetes 社区相关的所有新闻。这些内容面向终端用户和开发者。
大部分博客的内容围绕核心项目展开，但 Kubernetes 作为一个开源项目，也鼓励大家提交关于生态系统中其他方面的内容！

任何人都可以撰写博文并提交发布。除极少数特殊情况外，我们仅发布未在其他任何地方提交过或发表过的内容。

### 贡献者博客    {#contributor-blog}

[Kubernetes 贡献者博客](https://k8s.dev/blog/)面向的是**参与 Kubernetes 的开发者**，
而非**使用 Kubernetes 的用户**。Kubernetes 项目会有意同时在两个博客上都发布某些文章。

任何人都可以撰写博文并提交审核。

## 文章更新与维护   {#maintenance}  

Kubernetes 项目不维护博客中较旧的文章。这意味着，
任何发布超过一年的文章通常**不**接受提交要求修改的 Issue 或 PR。
为了避免形成惯例，这种即使从技术角度看正确的 PR 也可能会被拒绝。

但以下情况是例外：

* （更新）标记为 [Evergreen](#maintenance-evergreen) 的文章
* 移除或更正已被证明错误且可能导致危险操作的文章
* 一些修复工作，确保现有文章的渲染仍然正确

对于超过一年且未标记为 **Evergreen** 的文章，网站会自动显示一条通知，提醒读者内容可能已经过时。

### Evergreen 文章   {#maintenance-evergreen}  

你可以在文章的 front matter 中添加 `evergreen: true` 将某篇文章标记为 Evergreen（长期维护）。

只有当 Kubernetes 项目承诺长期维护某篇博文时，我们才会将其标记为长期维护
（即在 front matter 中设置 `evergreen: true`）。
有些博文确实值得长期维护，例如 Kubernetes 发布公告通常都会由 Release Comms Team（发布沟通团队）标记为 Evergreen。

## 

* 了解官方博客：  
  * [Kubernetes 主博客](/zh-cn/blog/)  
  * [Kubernetes 贡献者博客](https://k8s.dev/blog/)
* 阅读[评审博客 PR](/zh-cn/docs/contribute/review/reviewing-prs/#blog)
