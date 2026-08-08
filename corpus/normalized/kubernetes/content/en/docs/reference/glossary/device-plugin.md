Device plugins run on worker
 and provide
 with access to
infrastructure ,
such as local hardware, that require vendor-specific initialization or setup
steps.

Device plugins advertise resources to the
, so that workload
Pods can access hardware features that relate to the Node where that Pod is running.
You can deploy a device plugin as a ,
or install the device plugin software directly on each target Node.

See
[Device Plugins](/docs/concepts/extend-kubernetes/compute-storage-net/device-plugins/)
for more information.
