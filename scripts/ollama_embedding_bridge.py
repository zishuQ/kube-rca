#!/usr/bin/env python3
"""Forward Docker-private embedding traffic to Windows Ollama loopback."""

from __future__ import annotations

import asyncio
import os

BUFFER_SIZE = 64 * 1024


async def _copy(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while data := await reader.read(BUFFER_SIZE):
            writer.write(data)
            await writer.drain()
    finally:
        writer.close()
        await writer.wait_closed()


async def _handle(client_reader: asyncio.StreamReader, client_writer: asyncio.StreamWriter) -> None:
    upstream_host = os.getenv("OLLAMA_UPSTREAM_HOST", "127.0.0.1")
    upstream_port = int(os.getenv("OLLAMA_UPSTREAM_PORT", "11434"))
    try:
        upstream_reader, upstream_writer = await asyncio.open_connection(
            upstream_host, upstream_port
        )
    except OSError:
        client_writer.close()
        await client_writer.wait_closed()
        return
    await asyncio.gather(
        _copy(client_reader, upstream_writer),
        _copy(upstream_reader, client_writer),
    )


async def main() -> None:
    bind_host = os.getenv("OLLAMA_BRIDGE_HOST", "172.17.0.1")
    bind_port = int(os.getenv("OLLAMA_BRIDGE_PORT", "11435"))
    server = await asyncio.start_server(_handle, bind_host, bind_port)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
