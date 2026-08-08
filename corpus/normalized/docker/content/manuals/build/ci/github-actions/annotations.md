Annotations let you specify arbitrary metadata for OCI image components, such
as manifests, indexes, and descriptors.

To add annotations when building images with GitHub Actions, use the
[metadata-action] to automatically create OCI-compliant annotations. The
metadata action creates an `annotations` output that you can reference, both
with [build-push-action] and [bake-action].

[metadata-action]: https://github.com/docker/metadata-action#overwrite-labels-and-annotations
[build-push-action]: https://github.com/docker/build-push-action/
[bake-action]: https://github.com/docker/bake-action/

```yaml {hl_lines=32}
name: ci

on:
  push:

env:
  IMAGE_NAME: user/app

jobs:
  docker:
    runs-on: ubuntu-latest
    steps:
      - name: Login to Docker Hub
        uses: docker/login-action@
        with:
          username: $
          password: $

      - name: Set up Docker Buildx
        uses: docker/setup-buildx-action@

      - name: Extract metadata
        id: meta
        uses: docker/metadata-action@
        with:
          images: $

      - name: Build and push
        uses: docker/build-push-action@
        with:
          tags: $
          annotations: $
          push: true
```

```yaml {hl_lines=37}
name: ci

on:
  push:

env:
  IMAGE_NAME: user/app

jobs:
  docker:
    runs-on: ubuntu-latest
    steps:
      - name: Login to Docker Hub
        uses: docker/login-action@
        with:
          username: $
          password: $
      
      - name: Set up Docker Buildx
        uses: docker/setup-buildx-action@

      - name: Extract metadata
        id: meta
        uses: docker/metadata-action@
        with:
          images: $

      - name: Build
        uses: docker/bake-action@
        with:
          files: |
            ./docker-bake.hcl
            cwd://$
            cwd://$
          push: true
```

## Configure annotation level

By default, annotations are placed on image manifests. To configure the
[annotation level](https://docs.docker.com/manuals/build/ci/metadata/annotations/#specify-annotation-level), set
the `DOCKER_METADATA_ANNOTATIONS_LEVELS` environment variable on the
`metadata-action` step to a comma-separated list of all the levels that you
want to annotate. For example, setting `DOCKER_METADATA_ANNOTATIONS_LEVELS` to
`index` results in annotations on the image index instead of the manifests.

The following example creates annotations on both the image index and
manifests.

```yaml {hl_lines=28}
name: ci

on:
  push:

env:
  IMAGE_NAME: user/app

jobs:
  docker:
    runs-on: ubuntu-latest
    steps:
      - name: Login to Docker Hub
        uses: docker/login-action@
        with:
          username: $
          password: $
      
      - name: Set up Docker Buildx
        uses: docker/setup-buildx-action@

      - name: Extract metadata
        id: meta
        uses: docker/metadata-action@
        with:
          images: $
        env:
          DOCKER_METADATA_ANNOTATIONS_LEVELS: manifest,index

      - name: Build and push
        uses: docker/build-push-action@
        with:
          tags: $
          annotations: $
          push: true
```

> [!NOTE]
>
> The build must produce the components that you want to annotate. For example,
> to annotate an image index, the build must produce an index. If the build
> produces only a manifest and you specify `index` or `index-descriptor`, the
> build fails.
