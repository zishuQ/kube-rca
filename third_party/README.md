# Vendored LightRAG baseline

`LightRAG/` contains the complete, unmodified upstream source checkout used by
this project. It is intentionally not a PyPI-only dependency.

- Upstream: `https://github.com/HKUDS/LightRAG`
- Tag: `v1.5.5`
- Commit: `22ea2d0cbfa2b7002aa118bd0bf1780a69d489bc`
- Git tree: `6965eff8e5b461b38920ae107d871375e10e625e`
- License: MIT (`LightRAG/LICENSE`)

The Docker image applies only the patches listed in
`patches/lightrag/series`. Product-specific code lives under
`extensions/cloud_native_lightrag` and `src/cloud_diag`.
