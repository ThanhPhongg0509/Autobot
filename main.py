"""
Daily job entry point: scrape -> convert -> diff -> upload only the delta.

Exits 0 when everything synced, 1 if any upload failed or nothing was fetched.
"""
import logging
import os
import sys
from collections import Counter
from datetime import datetime, timezone

from dotenv import load_dotenv

from scraper.markdown_converter import article_to_markdown, body_to_markdown, slugify
from scraper.state import STATE_PATH, classify, content_hash, load_state, save_json
from scraper.vector_store import (
    create_client,
    delete_file,
    estimate_chunks,
    get_api_key,
    upload_file,
)
from scraper.zendesk_client import fetch_all_articles

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
for noisy_logger in ("httpx", "httpx2"):
    logging.getLogger(noisy_logger).setLevel(logging.WARNING)
log = logging.getLogger("kb-sync")

MARKDOWN_DIR = "data/markdown"
LAST_RUN_PATH = "logs/last_run.json"

# Sync a subset to keep the first upload short (about 15 seconds per article).
# Articles about the sample question's topic go first so it can be answered.
ARTICLE_LIMIT = 30
PRIORITY_TOPIC = "youtube"


def main() -> int:
    if not get_api_key():
        log.error("API_KEY is not set. Copy .env.sample to .env and fill it in.")
        return 1

    started_at = datetime.now(timezone.utc)
    counts = Counter()
    completed = False
    try:
        _sync(counts)
        completed = True
    except Exception:
        log.exception("Sync stopped early")
    finally:
        _report(counts, started_at)

    ok = completed and counts["failed"] == 0 and counts["fetched"] > 0
    return 0 if ok else 1


def _sync(counts: Counter) -> None:
    client = create_client()
    state = load_state()
    vector_store_id = _resolve_vector_store(client, state)
    os.makedirs(MARKDOWN_DIR, exist_ok=True)

    for article in select_articles(fetch_all_articles()):
        counts["fetched"] += 1
        try:
            state = _sync_article(client, vector_store_id, article, state, counts)
        except Exception as e:
            counts["failed"] += 1
            log.error("FAILED  %s: %s", article.get("title"), e)


def select_articles(articles) -> list[dict]:
    """Priority-topic articles first, then the help center's own order."""
    ranked = sorted(articles, key=lambda a: PRIORITY_TOPIC not in a.get("title", "").lower())
    return ranked[:ARTICLE_LIMIT]


def _resolve_vector_store(client, state: dict) -> str:
    existing = os.environ.get("VECTOR_STORE_ID")
    if existing:
        return existing
    if state:
        # A new empty store would stay empty: the state says "already uploaded".
        raise RuntimeError(f"VECTOR_STORE_ID is not set but {STATE_PATH} has entries. "
                           "Set the ID, or delete the state file to start over.")
    store = client.vector_stores.create(name=os.environ.get("VECTOR_STORE_NAME") or "optibot-kb")
    log.info("Created a vector store. Save this: VECTOR_STORE_ID=%s", store.id)
    return store.id


def _sync_article(client, vector_store_id: str, article: dict, state: dict, counts: Counter) -> dict:
    """Uploads the article if it changed and returns the new state."""
    article_id = str(article["id"])
    title = article.get("title", "untitled")
    digest = content_hash(title, body_to_markdown(article.get("body") or ""))
    status = classify(article_id, digest, state)

    markdown = article_to_markdown(article)
    filepath = os.path.join(MARKDOWN_DIR, f"{slugify(title, article['id'])}.md")
    with open(filepath, "w", encoding="utf-8", newline="\n") as f:
        f.write(markdown)

    if status == "skipped":
        counts["skipped"] += 1
        return state

    file_id = upload_file(client, vector_store_id, filepath, article["html_url"])
    new_state = {**state, article_id: {"hash": digest, "file_id": file_id}}
    save_json(new_state, STATE_PATH)  # after every upload, so a crash loses nothing
    if status == "updated":
        # Only remove the old version once the new one is live.
        delete_file(client, vector_store_id, state[article_id]["file_id"])

    counts[status] += 1
    counts["files"] += 1
    counts["chunks"] += estimate_chunks(markdown)
    log.info("%-7s %s", status.upper(), title)
    return new_state


def _report(counts: Counter, started_at: datetime) -> None:
    fields = ("fetched", "added", "updated", "skipped", "failed", "files", "chunks")
    summary = {field: counts[field] for field in fields}
    log.info(
        "Done. fetched=%(fetched)d added=%(added)d updated=%(updated)d "
        "skipped=%(skipped)d failed=%(failed)d",
        summary,
    )
    log.info("Embedded this run: files=%(files)d chunks=%(chunks)d (estimated)", summary)
    save_json(
        {
            "started_at": started_at.isoformat(timespec="seconds"),
            "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            **summary,
            "chunks_note": "estimated with tiktoken; the API does not report chunk counts",
        },
        LAST_RUN_PATH,
    )


if __name__ == "__main__":
    load_dotenv()
    sys.exit(main())
