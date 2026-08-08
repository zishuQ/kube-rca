"""Cloud-native extension entry point for the pinned LightRAG server."""

from cloud_native_lightrag_ext.api import register

__all__ = ["register"]
__version__ = "0.2.0"
