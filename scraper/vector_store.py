"""
Pushes Markdown files into an OpenAI Vector Store.

Chunking is set explicitly (static, 800 tokens with 400 overlap) so the chunk
count can be estimated locally: the API does not report it.
"""
import logging
import math
import os
import time

import tiktoken
from openai import NotFoundError, OpenAI

log = logging.getLogger("kb-sync")

MAX_CHUNK_TOKENS = 800
CHUNK_OVERLAP_TOKENS = 400
CHUNKING_STRATEGY = {
    "type": "static",
    "static": {
        "max_chunk_size_tokens": MAX_CHUNK_TOKENS,
        "chunk_overlap_tokens": CHUNK_OVERLAP_TOKENS,
    },
}
INDEX_TIMEOUT_SEC = 60
POLL_INTERVAL_SEC = 1
REQUEST_TIMEOUT_SEC = 60


def get_api_key() -> str | None:
    return os.environ.get("API_KEY") or os.environ.get("OPENAI_API_KEY")


def create_client() -> OpenAI:
    return OpenAI(api_key=get_api_key(), timeout=REQUEST_TIMEOUT_SEC)


def upload_file(client: OpenAI, vector_store_id: str, filepath: str, article_url: str) -> str:
    """Uploads one file, waits until it is indexed, and returns its file_id.

    If indexing fails or times out, the uploaded file is removed again so it
    doesn't linger as an orphan.
    """
    with open(filepath, "rb") as f:
        file_id = client.files.create(file=f, purpose="assistants").id
    try:
        client.vector_stores.files.create(
            vector_store_id=vector_store_id,
            file_id=file_id,
            attributes={"article_url": article_url},
            chunking_strategy=CHUNKING_STRATEGY,
        )
        _wait_until_indexed(client, vector_store_id, file_id)
    except BaseException:  # also clean up on Ctrl+C
        delete_file(client, vector_store_id, file_id)
        raise
    return file_id


def delete_file(client: OpenAI, vector_store_id: str, file_id: str) -> None:
    """Best effort: a failed delete is logged but never fails the sync."""
    steps = (
        lambda: client.vector_stores.files.delete(file_id, vector_store_id=vector_store_id),
        lambda: client.files.delete(file_id),
    )
    for step in steps:
        try:
            step()
        except NotFoundError:
            pass  # already gone
        except Exception as e:
            log.warning("Could not fully delete file %s: %s", file_id, e)


def estimate_chunks(text: str) -> int:
    """Estimates how many chunks the static strategy above produces."""
    tokens = len(tiktoken.get_encoding("cl100k_base").encode(text, disallowed_special=()))
    if tokens <= MAX_CHUNK_TOKENS:
        return 1
    step = MAX_CHUNK_TOKENS - CHUNK_OVERLAP_TOKENS
    return 1 + math.ceil((tokens - MAX_CHUNK_TOKENS) / step)


def _wait_until_indexed(client: OpenAI, vector_store_id: str, file_id: str) -> None:
    deadline = time.monotonic() + INDEX_TIMEOUT_SEC
    while time.monotonic() < deadline:
        vs_file = client.vector_stores.files.retrieve(file_id, vector_store_id=vector_store_id)
        if vs_file.status == "completed":
            return
        if vs_file.status in ("failed", "cancelled"):
            raise RuntimeError(f"indexing {vs_file.status}: {vs_file.last_error}")
        time.sleep(POLL_INTERVAL_SEC)
    raise TimeoutError(f"indexing did not finish within {INDEX_TIMEOUT_SEC}s")
