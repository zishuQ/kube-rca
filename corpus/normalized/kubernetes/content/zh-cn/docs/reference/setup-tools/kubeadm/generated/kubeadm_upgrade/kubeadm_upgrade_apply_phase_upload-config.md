### 概要

将 kubeadm 和 kubelet 配置上传到 ConfigMap。

```shell
kubeadm upgrade apply phase upload-config [flags]
```

### 选项

<table style="width: 100%; table-layout: fixed;">
<colgroup>
<col span="1" style="width: 10px;" />
<col span="1" />
</colgroup>
<tbody>

<tr>
<td colspan="2">-h, --help</td>
</tr>

<tr>
<td></td>
<td style="line-height: 130%; word-wrap: break-word;">
<p>

upload-config 操作的帮助命令。
</p>
</td>
</tr>

</tbody>
</table>

### 从父命令继承的选项

<table style="width: 100%; table-layout: fixed;">
<colgroup>
<col span="1" style="width: 10px;" />
<col span="1" />
</colgroup>
<tbody>

<tr>
<td colspan="2">--rootfs string</td>
</tr>

<tr>
<td></td>
<td style="line-height: 130%; word-wrap: break-word;">
<p>

“真实”主机根文件系统的路径。设置此参数将导致 kubeadm 切换到所提供的路径。
</p>
</td>
</tr>

</tbody>
</table>
