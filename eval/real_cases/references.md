# Real Kubernetes incidents: accepted answers

## 1. View log files of crashed pods in kubernetes
Accepted answer: https://stackoverflow.com/a/34097447

Assuming that your pod still exists:

`kubectl logs <podname> --previous`

$ kubectl logs -h
-p, --previous[=false]: If true, print the logs for the previous instance of the container in a pod if it exists.

## 2. How can I debug "ImagePullBackOff"?
Accepted answer: https://stackoverflow.com/a/44150759

You can use the 'describe pod' syntax

For OpenShift use:

```
oc describe pod <pod-id>
```

For vanilla Kubernetes:

```
kubectl describe pod <pod-id>
```

Examine the events of the output. In my case it shows `Back-off pulling image unreachableserver/nginx:1.14.22222`

In this case the image `unreachableserver/nginx:1.14.22222` can not be pulled from the Internet because there is no Docker registry unreachableserver and the image `nginx:1.14.22222` does not exist.

NB: If you do not see any events of interest and the pod has been in the 'ImagePullBackOff' status for a while (seems like more than 60 minutes), you need to delete the pod and look at the events from the new pod.

For OpenShift use:

```
oc delete pod <pod-id>
oc get pods
oc get pod <new-pod-id>
```

For vanilla Kubernetes:

```
kubectl delete pod <pod-id>
kubectl get pods
kubectl get pod <new-pod-id>
```

Sample output:

```
Type     Reason     Age                From               Message
----     ------     ----               ----               -------
Normal   Scheduled  32s                default-scheduler  Successfully assigned rk/nginx-deployment-6c879b5f64-2xrmt to aks-agentpool-x
Normal   Pulling    17s (x2 over 30s)  kubelet            Pulling image "unreachableserver/nginx:1.14.22222"
Warning  Failed     16s (x2 over 29s)  kubelet            Failed to pull image "unreachableserver/nginx:1.14.22222": rpc error: code = Unknown desc = Error response from daemon: pull access denied for unreachableserver/nginx, repository does not exist or may require 'docker login': denied: requested access to the resource is denied
Warning  Failed     16s (x2 over 29s)  kubelet            Error: ErrImagePull
Normal   BackOff    5s (x2 over 28s)   kubelet            Back-off pulling image "unreachableserver/nginx:1.14.22222"
Warning  Failed     5s (x2 over 28s)   kubelet            Error: ImagePullBackOff
```

Additional debugging steps

- try to pull the docker image and tag manually on your computer

- Identify the node by doing a 'kubectl/oc get pods -o wide'

- ssh into the node (if you can) that can not pull the docker image

- check that the node can resolve the DNS of the docker registry by performing a ping.

- try to pull the docker image manually on the node

- If you are using a private registry, check that your secret exists and the secret is correct. Your secret should also be in the same namespace. Thanks swenzel

- Some registries have firewalls that limit ip address access. The firewall may block the pull

- Some CIs create deployments with temporary docker secrets. So the secret expires after a few days (You are asking for production failures...)

## 3. Kubernetes (minikube) pod OOMKilled with apparently plenty of memory left in node
Accepted answer: https://stackoverflow.com/a/45275783

You must understand the way requests and limits work.

Requests are the requirements for the amount of allocatable resources required on the node for a pod to get scheduled on it. These will not cause OOMs, they will cause pod not to get scheduled.

Limits, on the other side, are hard limits for given pod. The pod will be capped at this level. So, even if you have 16GB RAM free, but have a 256MiB limit on it, as soon as your pod reaches this level, it will experience an OOM kill.

If you want, you can define only requests. Then, your pods will be able to grow to full node capacity, without being capped.

https://kubernetes.io/docs/concepts/configuration/manage-compute-resources-container/

## 4. kubernetes pod's probe failed - Client.Timeout exceeded while awaiting headers
Accepted answer: https://stackoverflow.com/a/73142284

Experienced this issue when deploying an app to Kubernetes.

Warning Unhealthy 10m (x3206 over 3d16h) kubelet Liveness probe failed: Get "http://10.2.0.97:80/": context deadline exceeded (Client.Timeout exceeded while awaiting headers)

I did an exec into the pod:

```
kubectl exec <pod-name> -it --namespace default /bin/bash
```

And then I ran a curl request to the IP and port of the pod:

```
curl 10.2.0.97:80
```

And it returned a successful response. But the liveness probe was still failing to execute successfully.

Here's how I solved it:

All I had to do was to increase the `timeoutSeconds` to `10`:

```
livenessProbe:
httpGet:
path: /
port: http
initialDelaySeconds: 300
periodSeconds: 20
timeoutSeconds: 10
```

After which the liveness probe started executing successfully

Same can be done for the readiness probe:

```
ReadinessProbe:
httpGet:
path: /
port: http
initialDelaySeconds: 30
periodSeconds: 20
timeoutSeconds: 10
```

Reference: Sometime Liveness/Readiness Probes fail because of net/http: request canceled while waiting for connection (Client.Timeout exceeded while awaiting head

## 5. kubernetes liveness probe exec command environment variables in an if statement not working
Accepted answer: https://stackoverflow.com/a/69752043

It turns out that both answers by @Andrew McGuinness AND @OreOP were crucial to my final properly working solution which was:

```
livenessProbe:
exec:
command:
- /bin/bash
- -c
- |-
used=$(awk '{ print int($1/1.049e+6) }' /sys/fs/cgroup/memory/memory.usage_in_bytes);
thresh=$(awk '{ print int( $1 / 1.049e+6 * 0.9 ) }' /sys/fs/cgroup/memory/memory.limit_in_bytes);
health=$(curl -s -o /dev/null --write-out "%{http_code}" http://localhost:8080/health);
if [[ ${used} -gt ${thresh} || ${health} -ne 200 ]]; then exit 1; fi
initialDelaySeconds: 240
periodSeconds: 60
failureThreshold: 3
timeoutSeconds: 10
```

I crucially needed Andrews advice about removing the quotes because I was already instucting yaml parser that this was a multi-line string. I think that was actually what I was asking. But @OreOP was absolutely correct about my confusion between bash and sh and which one would accept a double bracket `[[ conditional ]]` statement.

By the way, I completely agree with both that this isn't ultimately the correct solution to the deeper problem at hand but for various other reasons my team has requested this patch as a temporary measure. The `memory.limit_in_bytes` in my script is actually referencing the resource limits set in my k8s deployment yaml.

## 6. Pods are not starting. NetworkPlugin cni failed to set up pod
Accepted answer: https://stackoverflow.com/a/44306557

You error message shows flanel subnet.evn file is missing. you need to fix flannel configuration first. What version of kubernetes your using?

network: open /run/flannel/subnet.env: no such file or directory"

if your using kubernetes 1.6 and above, we can use below yaml file to configure the flannel container process.

```
kubectl create -f https://raw.githubusercontent.com/coreos/flannel/master/Documentation/k8s-manifests/kube-flannel-rbac.yml
kubectl create -f https://raw.githubusercontent.com/coreos/flannel/master/Documentation/kube-flannel.yml
```

## 7. PersistentVolumeClaim is stuck 'waiting for a volume to be created, either by external provisioner "ebs.csi.aws.com"' on new AWS EKS cluster
Accepted answer: https://stackoverflow.com/a/75758116

From EKS 1.23 on a Container Storage Interface (CSI) driver is needed in order to get your PersisentVolumeClaims served by a PersistentVolume as you are used to from earlier EKS versions.

The docs tell us, what needs to be configured:

Solution: Configure Amazon EBS CSI driver for working PersistentVolumes in EKS

In essence we need to enable the AWS EBS CSI driver as an EKS addon. But beforehand we need to enable the IAM OIDC provider and create the IAM role for the EBS CSI driver. The easiest way to do both is to use eksctl (other ways like using plain `aws` cli or the AWS GUI are described in the docs).

1.) Install eksctl

We assume here that the aws cli is installed and configured - and you have access to your EKS cluster. To use `eksctl` we need to install it first. On a Mac use brew like:

```
brew tap weaveworks/tap
brew install weaveworks/tap/eksctl
```

or on Linux use:

```
curl --silent --location "https://github.com/weaveworks/eksctl/releases/latest/download/eksctl_$(uname -s)_amd64.tar.gz" | tar xz -C /tmp
sudo mv /tmp/eksctl /usr/local/bin
```

2.) Enable IAM OIDC provider

A prerequisite for the EBS CSI driver to work is to have an existing AWS Identity and Access Management (IAM) OpenID Connect (OIDC) provider for your cluster. This IAM OIDC provider can be enabled with the following command:

```
eksctl utils associate-iam-oidc-provider --region=eu-central-1 --cluster=YourClusterNameHere --approve
```

3.) Create Amazon EBS CSI driver IAM role

Now having `eksctl` in place, create the IAM role:

```
eksctl create iamserviceaccount \
--region eu-central-1 \
--name ebs-csi-controller-sa \
--namespace kube-system \
--cluster YourClusterNameHere \
--attach-policy-arn arn:aws:iam::aws:policy/service-role/AmazonEBSCSIDriverPolicy \
--approve \
--role-only \
--role-name AmazonEKS_EBS_CSI_DriverRole
```

As you can see AWS maintains a managed policy for us we can simply use (`AWS maintains a managed policy, available at ARN arn:aws:iam::aws:policy/service-role/AmazonEBSCSIDriverPolicy`). Only if you use encrypted EBS drives you need to additionally add configuration to the policy.

The command...

...deploys an AWS CloudFormation stack that creates an IAM role, attaches the IAM policy to it, and annotates the existing ebs-csi-controller-sa service account with the Amazon Resource Name (ARN) of the IAM role.

4.) Add the Amazon EBS CSI add-on

Now we can finally add the EBS CSI add-on. Therefor we also need the AWS Account id which we can obtain by running `aws sts get-caller-identity --query Account --output text` (see Quick way to get AWS Account number from the AWS CLI tools?). Now the `eksctl create addon` command looks like this:

```
eksctl create addon --name aws-ebs-csi-driver --cluster YourClusterNameHere --service-account-role-arn arn:aws:iam::$(aws sts get-caller-identity --query Account --output text):role/AmazonEKS_EBS_CSI_DriverRole --force
```

Now your PersistentVolumeClaim should get the status `Bound` while a EBS volume got created for you - and the Tekton Pipeline should run again.

## 8. Unable to attach or mount volumes: timed out waiting for the condition
Accepted answer: https://stackoverflow.com/a/69549063

`...if I remove nats-data-volume and keep nats-initdb-volume, it's started successfully.`

This PVC cannot be mounted twice, that's where the condition cannot be met.

Looking at your spec, it seems you don't mind which worker node will run your postgress pod. In this case you don't need PV/PVC, you can mount hostPath directly like:

```
apiVersion: apps/v1
kind: Deployment
metadata:
name: deployment-nats-db
spec:
selector:
matchLabels:
app: nats-db
template:
metadata:
labels:
app: nats-db
spec:
containers:
- name: nats-db
image: postgres:latest
envFrom:
- secretRef:
name: nats-db-secrets
volumeMounts:
- name: nats-data-volume
mountPath: /var/lib/postgresql/data
- name: nats-data-volume
mountPath: /docker-entrypoint-initdb.d
resources:
requests:
cpu: 250m
memory: 128Mi
limits:
cpu: 1000m
memory: 256Mi
volumes:
- name: nats-data-volume
hostPath:
path: /mnt/wsl/nats-pv
type: DirectoryOrCreate
```

## 9. Kubernetes kubeadm init fails due to dial tcp 127.0.0.1:10248: connect: connection refused
Accepted answer: https://stackoverflow.com/a/69794366

In order to address the error (dial tcp 127.0.0.1:10248: connect: connection refused.), run the following:

```
sudo mkdir /etc/docker
cat <<EOF | sudo tee /etc/docker/daemon.json
{
"exec-opts": ["native.cgroupdriver=systemd"],
"log-driver": "json-file",
"log-opts": {
"max-size": "100m"
},
"storage-driver": "overlay2"
}
EOF
sudo systemctl enable docker
sudo systemctl daemon-reload
sudo systemctl restart docker
sudo kubeadm reset
sudo kubeadm init
```

Use the same commands if the same error occurs while configuring worker node.

## 10. Forbidden resource in API group at the cluster scope
Accepted answer: https://stackoverflow.com/a/67152716

User "system:serviceaccount:default:default" cannot list resource "endpoints" in API group "" at the cluster scope"

User "system:serviceaccount:default:default" cannot list resource "pods" in API group "" at the cluster scope"

User "system:serviceaccount:default:default" cannot list resource "services" in API group "" at the cluster scope"

Something running with ServiceAccount `default` in namespace `default` is doing things it does not have permissions for.

```
apiVersion: v1
kind: ServiceAccount
metadata:
name: monitoring-service-account
```

Here you create a specific ServiceAccount. You also give it some Cluster-wide permissions.

```
apiVersion: apps/v1
kind: Deployment
metadata:
name: prometheus-deployment
namespace: default
```

You run Prometheus in namespace `default` but do not specify a specific ServiceAccount, so it will run with ServiceAccount `default`.

I think your problem is that you are supposed to set the ServiceAccount that you create in the Deployment-manifest for Prometheus.

## 11. How to get into CoreDNS pod kuberrnetes?
Accepted answer: https://stackoverflow.com/a/67237802

You can use the sidecar pattern following the instructions here: https://support.rancher.com/hc/en-us/articles/360041568712-How-to-troubleshoot-using-the-namespace-of-a-container#sidecar-container-0-2

In short, do this to find a node where a coredns pod is running:

```
kubectl -n kube-system get po -o wide | grep coredns
```

ssh to one of those nodes, then:

```
docker ps -a | grep coredns
```

Copy the Container ID to clipboard and run:

```
ID=<paste ID here>
docker run -it --net=container:$ID --pid=container:$ID --volumes-from=$ID alpine sh
```

You will now be inside the "sidecar" container and can poke around. I.e.

```
cat /etc/coredns/Corefile
```

## 12. NetworkPolicy in kubernetes doesn't match on podSelector
Accepted answer: https://stackoverflow.com/a/66782737

This is happening because you omit placing the `namespaceSelector` in your manifest and by default when `namespaceSelector` is not preset the system will select the Pods matching `PodSelector` in the policy's own namespace.

See here:

podSelector
This is a label selector which selects Pods. This field follows standard label selector semantics; if present but empty, it selects all pods. If NamespaceSelector is also set, then the NetworkPolicyPeer as a whole selects the Pods matching PodSelector in the Namespaces selected by NamespaceSelector. Otherwise it selects the Pods matching PodSelector in the policy's own Namespace.

What can you do solve it? You could set empty namespace selector as per documents:

namespaceSelector
Selects Namespaces using cluster-scoped labels. This field follows standard label selector semantics; if present but empty, it selects all namespaces. If PodSelector is also set, then the NetworkPolicyPeer as a whole selects the Pods matching PodSelector in the Namespaces selected by NamespaceSelector. Otherwise it selects all Pods in the Namespaces selected by NamespaceSelector.

Reference NetworkPolicyPeer

I reproduce this issue and the documentation is correct but a bit misleading about place which should be in fact empty. So the parenthesis should be placed after the `matchLabels`:

```
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
name: monitoring-network-policy-prometheus-jbn
namespace: monitoring
spec:
podSelector:
matchLabels:
app: prometheus
policyTypes:
- Egress
egress:
- to:
- podSelector:
matchLabels:
k8s-app: aws-node
namespaceSelector:
matchLabels: {}
```

To answer your concerns about whether calico might be causing some issues. Well in fact it is, but it is suppose to. For network policies to take effect you need to run network plugin that will enforce them.

## 13. exec /usr/local/bin/docker-entrypoint.sh: exec format error
Accepted answer: https://stackoverflow.com/a/77413376

By and large, the error `exec /usr/local/bin/docker-entrypoint.sh: exec format error` commonly arises due to a CPU/architecture mismatch between the machine that builds the image and the host machine that runs the container.

In this particular case, the error persisted because the `imagePullPolicy` was not explicitly set in the `deployment.yaml` file. When not set, Kubernetes defaults to the `IfNotPresent` policy, which means it will only pull the image if it isn't already present on the node. Thus, even if an updated image is pushed to the repository of the container registry, a pod could still use the cached old version of the image.

To ensure the latest version of the image is always used, set the `imagePullPolicy` to `Always`:

```
spec:
containers:
- name: <container_name>
image: <image_url>:<version_tag>
imagePullPolicy: Always
```

Specifically in Azure Kubernetes Service (AKS), if the image is not set to be pulled every time, the node will cache the image. This means that if the pod is deleted and recreated, it will use the cached image rather than fetching it again from the container registry.

## 14. ImagePullBackOff local repository with Minikube
Accepted answer: https://stackoverflow.com/a/39331429

I think I solved by doing

```
minikube start --vm-driver="virtualbox" --insecure-registry="$REG_IP":80
```

instead of just

```
minikube start
```

$REG_IP is :

```
REG_IP=docker-machine ip registry
```

Source

## 15. Kubernetes, simple SpringBoot app OOMKilled
Accepted answer: https://stackoverflow.com/a/54967971

I finally found my issue and I want to share it so others can benefit in some way from this.

As I found on my last edit I had a thread problem that was causing all the memory consumption over time, specifically we was using an asynchronous method from a third party library without properly taking care those resources (ensure those calls was ending correctly in this case).

I was able to detect the issue because I used a memory limit on my kubernete deployment from the beginning (which is a good practice on production environments) and then I monitored very closely my app memory consumption using tools like `jstat, jcmd, visualvm, kill -3` and most importantly the `-XX:NativeMemoryTracking=summary` flag that gave me so much detail in this regard.

## 16. k8s readiness and liveness probes failing even though the endpoints are working
Accepted answer: https://stackoverflow.com/a/68008718

Error tells you: `Client.Timeout exceeded while awaiting headers`. Meaning the TCP connection is established (not refused, nor timing out).

Your liveness/readiness probe timeout is too low. Your application doesn't have enough time to respond.

Could be due to CPU or memory allocations being smaller than when using your laptop, due to higher concurrency, maybe a LimitRange that sets some defaults when you did not.

Check with:

```
time kubectl exec -t [healthy pod name] -- curl -l 127.0.0.1:8080/stats/api/readiness
```

If you can't allocate more CPU, double that time, round it up, and fix your probes:

```
livenessProbe:
...
timeoutSeconds: 10

readinessProbe:
...
timeoutSeconds: 10
```

Alternatively, though probably less in the spirit, you could replace those httpGet checks with tcpSocket ones. They would be faster, though may miss actual issues.

## 17. Airflow Scheduler liveness probe crashing (version 2.0)
Accepted answer: https://stackoverflow.com/a/66936449

I managed to fix my restart by setting up the following configs:

```
[kubernetes]
...
delete_option_kwargs = {"grace_period_seconds": 10}
enable_tcp_keepalive = True
tcp_keep_idle = 30
tcp_keep_intvl = 30
tcp_keep_cnt = 30
```

I have another Airflow instance running in AWS - Kubernetes. That one runs fine with any version, I realized the problem is with Azure Kubernetes, the rest api calls to the api server.

Just in case this helps someone else....

## 18. 0/1 nodes are available: 1 pod has unbound immediate PersistentVolumeClaims
Accepted answer: https://stackoverflow.com/a/74846846

K3s when installed, also downloads a storage class which makes it as default.

Check with `kubectl get storageclass`:

```
NAME        PROVISIONER             RECLAIMPOLICY   VOLUMEBINDINGMODE       ALLOWVOLUMEEXPANSION   AGE
local-path  rancher.io/local-path   Delete          WaitForFirstConsumer    false                  8s
```

K8s cluster on the other hand, does not download also a default storage class.

In order to solve the problem:

-
Download rancher.io/local-path storage class:

kubectl apply -f https://raw.githubusercontent.com/rancher/local-path-provisioner/master/deploy/local-path-storage.yaml

-
Check with `kubectl get storageclass`

-
Make this storage class (local-path) the default:

kubectl patch storageclass local-path -p '{"metadata": {"annotations":{"storageclass.kubernetes.io/is-default-class":"true"}}}'

## 19. pod has unbound immediate PersistentVolumeClaims (repeated 3 times)
Accepted answer: https://stackoverflow.com/a/62217530

It looks like there is some issue with your PVC.

```
NAME                                                         STATUS    VOLUME   CAPACITY   ACCESS MODES   STORAGECLASS   AGE
elasticsearch-data-persistent-storage-elasticsearch-data-0   Pending                                      gp2            8h

```

As you can see your PV is also not created.I think there is an issue with your storage class.Looks like gp2 storage class is not available in your cluster.

Either run this yaml file if you are in AWS EKS

```
kind: StorageClass
apiVersion: storage.k8s.io/v1
metadata:
name: gp2
annotations:
storageclass.kubernetes.io/is-default-class: "true"
provisioner: kubernetes.io/aws-ebs
parameters:
type: gp2
fsType: ext4
```

or simply change the storage class to standard in GCP GKE

## 20. Kubernetes - MountVolume.NewMounter initialization failed for volume "<volume-name>" : path does not exist
Accepted answer: https://stackoverflow.com/a/68503572

You are using `nodeSelector` for the `pv`, telling it to use `node1` for the volume , chances are 1. `node1` does not have `/mnt/data` directory present, which is `hostPath` for the volume. OR 2. `node1` may be having `/mnt/data`, but the `pod` is getting scheduled on some other node which does not have `/mnt/data` directory:

```
apiVersion : v1
kind : PersistentVolume
metadata :
name : pv1
spec :
capacity :
storage : 2Gi
accessModes :
- ReadWriteOnce
persistentVolumeReclaimPolicy : Retain
storageClassName : local-storage
local :
fsType : ext4
path : /mnt/data
nodeAffinity:
required:
nodeSelectorTerms:
- matchExpressions:
- key: kubernetes.io/hostname
operator: In
values:
- node1
```

Solution: Make sure `/mnt/data` is present on all schedulable nodes

OR

Try modifying your file to add, `nodeName` or `nodeSelector` or `nodeAffinity` to force it to get scheduled on the same node which have proper hostPath. In below example, it is assumed that `node1` have `/mnt/data` directory present.

```
apiVersion : v1
kind : Pod
metadata :
name : pod1
spec :
nodeName: node1 #<------------this
containers:
- name: www
image: nginx:alpine
ports:
- containerPort: 80
name: www
volumeMounts:
- name: www-store
mountPath: /usr/share/nginx/html
volumes :
- name : www-store
persistentVolumeClaim :
claimName : pvc1
```

## 21. Connection refused to GCP LoadBalancer in Kubernetes
Accepted answer: https://stackoverflow.com/a/47436745

This turned out to be a dumb mistake on my part. The gunicorn server was using a bind to `127.0.0.1` instead of `0.0.0.0`, so it wasn't accessible from outside of the pod, but worked when I `exec`-ed into the pod.

The fix in my case was changing the entrypoint of the Dockerfile to

```
CMD [ "gunicorn", "server:app", "-b", "0.0.0.0:8000", "-w", "3" ]
```

rebuilding the image and updating the deployment.

## 22. roles.rbac.authorization.k8s.io is forbidden even added in apiGroups
Accepted answer: https://stackoverflow.com/a/54049304

This is due to permission escalation prevention in RBAC. See https://kubernetes.io/docs/reference/access-authn-authz/rbac/#privilege-escalation-prevention-and-bootstrapping for details.

Permission to create a role object is necessary, but not sufficient.

A user can only create/update a role if at least one of the following things is true:

-
they already have all the permissions contained in the role, at the same scope as the object being modified (cluster-wide for a ClusterRole, within the same namespace or cluster-wide for a Role). In your case, that would mean the user attempting to create the role must already have `apiGroups=*, resources=*, verbs=*` permissions within the namespace where it is attempting to create the role. You can grant this by granting the cluster-admin clusterrole to the serviceaccount within that namespace with a rolebinding.

-
they are given explicit permission to perform the "escalate" verb on the roles or clusterroles resource in the rbac.authorization.k8s.io API group (Kubernetes 1.12 and newer)

## 23. Kubernetes NetworkPolicy allow loadbalancer
Accepted answer: https://stackoverflow.com/a/47642403

I talked about this in my Network Policy recipes repository.

"Allowing EXTERNAL load balancers while DENYING local traffic" is not a use case that makes sense, therefore it's not possible to using network policy.

For `Service` type=LoadBalancer and `Ingress` resources to work, you must allow ALL traffic to the pods selected by these resources.

If you REALLY want you can use the `from.ipBlock.cidr` and `from.ipBlock.cidr.except` resources to allow traffic from `0.0.0.0/0` (all IPv4) and then excluding `10.0.0.0/8` (or whatever private IP range GKE uses).

## 24. Error pulling docker image from GCR into GKE "Failed to pull image .... 403 Forbidden"
Accepted answer: https://stackoverflow.com/a/68500774

Have now solved this.

The service account had the correct roles/permissions, but for whatever reason stopped working.

I manually created a key for that service account, added that secret into the kube cluster, and set the service account to use that key.

Still at a loss as to why it wasn't already doing this, or why it stopped working in the first place all of a sudden, but it's working...

Fix was from this guide, from the section starting 'Create & use GCR credentials'.
