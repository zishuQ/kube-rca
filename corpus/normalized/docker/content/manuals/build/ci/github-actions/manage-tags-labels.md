If you want an "automatic" tag management and [OCI Image Format Specification](https://github.com/opencontainers/image-spec/blob/master/annotations.md)
for labels, you can do it in a dedicated setup step. The following workflow
will use the [Docker Metadata Action](https://github.com/docker/metadata-action)
to handle tags and labels based on GitHub Actions events and Git metadata:

```yaml
name: ci

on:
  schedule:
    - cron: "0 10 * * *"
  push:
    branches:
      - "**"
    tags:
      - "v*.*.*"
  pull_request:

jobs:
  docker:
    runs-on: ubuntu-latest
    steps:
      - name: Docker meta
        id: meta
        uses: docker/metadata-action@
        with:
          # list of Docker images to use as base name for tags
          images: |
            name/app
            ghcr.io/username/app
          # generate Docker tags based on the following events/attributes
          tags: |
            type=schedule
            type=ref,event=branch
            type=ref,event=pr
            type=semver,pattern=
            type=semver,pattern=.
            type=semver,pattern=
            type=sha

      - name: Login to Docker Hub
        if: github.event_name != 'pull_request'
        uses: docker/login-action@
        with:
          username: $
          password: $

      - name: Login to GHCR
        if: github.event_name != 'pull_request'
        uses: docker/login-action@
        with:
          registry: ghcr.io
          username: $
          password: $

      - name: Set up QEMU
        uses: docker/setup-qemu-action@

      - name: Set up Docker Buildx
        uses: docker/setup-buildx-action@

      - name: Build and push
        uses: docker/build-push-action@
        with:
          push: $
          tags: $
          labels: $
```
