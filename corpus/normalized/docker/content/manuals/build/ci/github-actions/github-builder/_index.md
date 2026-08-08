Docker GitHub Builder is a set of [reusable workflows](https://docs.github.com/en/actions/how-tos/reuse-automations/reuse-workflows)
in the [`docker/github-builder` repository](https://github.com/docker/github-builder)
for building container images and local artifacts with [BuildKit](https://docs.docker.com/manuals/build/ci/buildkit/_index/).
This section explains what the workflows solve, how they differ from wiring
together individual GitHub Actions in each repository, and when to use
[`build.yml`](https://docs.docker.com/manuals/build/ci/github-actions/github-builder/_index/build/) or [`bake.yml`](https://docs.docker.com/manuals/build/ci/github-actions/github-builder/_index/bake/).

If you compose a build job from `docker/login-action`, `docker/setup-buildx-action`,
`docker/metadata-action`, and either `docker/build-push-action` or
`docker/bake-action`, your repository owns every detail of how the build runs.
That approach works, but it also means every repository has to maintain its own
runner selection, [cache setup](https://docs.docker.com/manuals/build/ci/github-actions/github-builder/cache/), [Provenance settings](https://docs.docker.com/manuals/build/ci/github-actions/github-builder/attestations/),
signing behavior, and [multi-platform manifest handling](https://docs.docker.com/manuals/build/ci/github-actions/github-builder/multi-platform/).
Docker GitHub Builder moves that implementation into Docker-maintained reusable
workflows, so your workflow only decides when to build and which inputs to pass.

The difference is easiest to see in the job definition. A conventional workflow
spells out each action step:

```yaml
jobs:
  docker:
    runs-on: ubuntu-latest
    steps:
      - name: Login to Docker Hub
        uses: docker/login-action@
        with:
          username: $
          password: $

      - name: Set up QEMU
        uses: docker/setup-qemu-action@
      
      - name: Set up Docker Buildx
        uses: docker/setup-buildx-action@
        
      - name: Docker meta
        uses: docker/metadata-action@
        id: meta
        with:
          images: name/app

      - name: Build and push
        uses: docker/build-push-action@
        with:
          push: $
          tags: $
          labels: $
          cache-from: type=gha
          cache-to: type=gha
```

With Docker GitHub Builder, the same build is a reusable workflow call:

```yaml
jobs:
  build:
    uses: docker/github-builder/.github/workflows/build.yml@
    permissions:
      contents: read # to fetch the repository content
      id-token: write # for signing attestation(s) with GitHub OIDC Token
    with:
      output: image
      push: $
      meta-images: name/app
    secrets:
      registry-auths: |
        - registry: docker.io
          username: $
          password: $
```

This model gives you a build pipeline that is maintained in the Docker
organization, uses a pinned [BuildKit](https://docs.docker.com/manuals/build/ci/buildkit/_index/) environment,
distributes [multi-platform builds](https://docs.docker.com/manuals/build/ci/building/multi-platform/) across
runners when that helps, and emits signed [SLSA provenance](https://docs.docker.com/manuals/build/ci/metadata/attestations/slsa-provenance/)
that records both the source commit and the builder identity.

That tradeoff is intentional. You keep control of when the build runs and which
inputs it uses, but the build implementation itself lives in the
Docker-maintained workflow rather than in per-repository job steps.

Use [`build.yml`](https://docs.docker.com/manuals/build/ci/github-actions/github-builder/_index/build/) when your repository builds from a Dockerfile and
the familiar `build-push-action` inputs map cleanly to your workflow. Use
[`bake.yml`](https://docs.docker.com/manuals/build/ci/github-actions/github-builder/_index/bake/) when your repository already describes builds in a
[Bake definition](https://docs.docker.com/manuals/build/ci/bake/_index/), or when you want Bake targets,
overrides, and variables to stay as the source of truth.

Both workflows support image output, local output, cache export to the
[GitHub Actions cache backend](https://docs.docker.com/manuals/build/ci/cache/backends/gha/),
[SBOM generation](https://docs.docker.com/manuals/build/ci/metadata/attestations/sbom/), and signing. The
Bake workflow adds Bake definition validation and builds one target per workflow
call.
