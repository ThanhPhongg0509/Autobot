"""
Tracks a content hash and OpenAI file_id per article across runs, so the daily
job can upload only what changed. The JSON file is committed to the repo by the
GitHub Actions workflow, because the container's own disk is thrown away.
"""
import hashlib
import json
import os

STATE_PATH = ".state/state.json"


def load_state(path: str = STATE_PATH) -> dict:
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(data: dict, path: str) -> None:
    """Writes via a temp file so a crash can't leave a half-written JSON."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp_path, path)


def content_hash(title: str, body_md: str) -> str:
    """Excludes the 'Last Updated' date: Zendesk bumps it without real edits."""
    return hashlib.sha256(f"{title}\n{body_md}".encode("utf-8")).hexdigest()


def classify(article_id: str, new_hash: str, state: dict) -> str:
    """Returns 'added', 'updated', or 'skipped' for a given article."""
    previous = state.get(article_id)
    if previous is None:
        return "added"
    return "skipped" if previous["hash"] == new_hash else "updated"
