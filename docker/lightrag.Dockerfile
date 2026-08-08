FROM python:3.11.13-slim-bookworm

ARG LIGHTRAG_VERSION=1.5.5
ARG LIGHTRAG_COMMIT=22ea2d0cbfa2b7002aa118bd0bf1780a69d489bc
ARG LIGHTRAG_VENDOR_SHA256
ARG LIGHTRAG_PATCH_SHA256
ARG LIGHTRAG_OLLAMA_PATCH_SHA256
LABEL org.opencontainers.image.version="${LIGHTRAG_VERSION}" \
      org.opencontainers.image.revision="${LIGHTRAG_COMMIT}" \
      org.opencontainers.image.source="https://github.com/HKUDS/LightRAG"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    LIGHTRAG_UPSTREAM_COMMIT=${LIGHTRAG_COMMIT}

RUN addgroup --system lightrag && adduser --system --ingroup lightrag lightrag
RUN apt-get update && \
    apt-get install --yes --no-install-recommends patch && \
    rm -rf /var/lib/apt/lists/*

COPY third_party/LightRAG /opt/lightrag
COPY patches/lightrag /opt/lightrag-patches
COPY extensions/cloud_native_lightrag /opt/cloud-native-lightrag-extension
COPY scripts/verify_lightrag_vendor.py /opt/build-tools/verify_lightrag_vendor.py

RUN test -n "${LIGHTRAG_VENDOR_SHA256}" && \
    test -n "${LIGHTRAG_PATCH_SHA256}" && \
    python /opt/build-tools/verify_lightrag_vendor.py \
      /opt/lightrag --expected "${LIGHTRAG_VENDOR_SHA256}" && \
    echo "${LIGHTRAG_PATCH_SHA256}  /opt/lightrag-patches/0001-api-extension-entrypoints.patch" \
      | sha256sum --check --strict && \
    echo "${LIGHTRAG_OLLAMA_PATCH_SHA256}  /opt/lightrag-patches/0002-ollama-qwen-thinking.patch" \
      | sha256sum --check --strict && \
    while IFS= read -r patch_name; do \
      patch --batch --fuzz=0 -d /opt/lightrag -p1 \
        < "/opt/lightrag-patches/${patch_name}"; \
    done < /opt/lightrag-patches/series && \
    python -m pip install --upgrade "pip==25.1.1" && \
    python -m pip install "/opt/lightrag[api]" /opt/cloud-native-lightrag-extension \
      "ollama>=0.1.0,<1.0.0" "faiss-cpu>=1.7.0,<2.0.0" && \
    python -c "import importlib.metadata as m; assert m.version('lightrag-hku') == '${LIGHTRAG_VERSION}'; assert any(ep.name == 'cloud_native' for ep in m.entry_points(group='lightrag.api_extensions'))" && \
    apt-get purge --yes --auto-remove patch

# LightRAG constructs its tokenizer before binding the HTTP socket. Prewarm the
# encodings in the image so a cold container never blocks startup on tiktoken's
# remote blob download (the default gpt-4o-mini uses o200k_base).
ENV TIKTOKEN_CACHE_DIR=/opt/tiktoken-cache
COPY docker/tiktoken-cache/ /opt/tiktoken-cache/
RUN test -s "${TIKTOKEN_CACHE_DIR}/fb374d419588a4632f3f557e76b4b70aebbca790" && \
    test -s "${TIKTOKEN_CACHE_DIR}/9b5ad71b2ce5302211f9c61530b329a4922fc6a4" && \
    python -c "import tiktoken; assert tiktoken.get_encoding('o200k_base').name == 'o200k_base'; assert tiktoken.get_encoding('cl100k_base').name == 'cl100k_base'" && \
    chown -R lightrag:lightrag "${TIKTOKEN_CACHE_DIR}"

WORKDIR /app
RUN mkdir -p /app/data/rag_storage /app/data/inputs && chown -R lightrag:lightrag /app

USER lightrag
EXPOSE 9621
CMD ["lightrag-server", "--host", "0.0.0.0", "--port", "9621"]
