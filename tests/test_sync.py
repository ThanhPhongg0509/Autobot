import json
from types import SimpleNamespace

import pytest

import main
from scraper import vector_store


class FakeOpenAI:
    """Records calls in memory; stands in for the real OpenAI client."""

    def __init__(self):
        self.calls = []
        self.attached = {}
        self.index_status = "completed"
        self.files = SimpleNamespace(create=self._upload, delete=self._delete)
        self.vector_stores = SimpleNamespace(
            create=lambda name: SimpleNamespace(id="vs_new"),
            files=SimpleNamespace(create=self._attach, retrieve=self._retrieve, delete=self._detach),
        )

    def uploads(self):
        return [file_id for action, file_id in self.calls if action == "upload"]

    def _upload(self, file, purpose):
        file_id = f"file-{len(self.calls)}"
        self.calls.append(("upload", file_id))
        return SimpleNamespace(id=file_id)

    def _attach(self, vector_store_id, file_id, attributes, chunking_strategy):
        self.attached[file_id] = attributes

    def _retrieve(self, file_id, vector_store_id):
        return SimpleNamespace(status=self.index_status, last_error=None)

    def _detach(self, file_id, vector_store_id):
        self.attached.pop(file_id)

    def _delete(self, file_id):
        self.calls.append(("delete", file_id))


def make_article(number, body="<p>text</p>", updated_at="2026-01-01"):
    return {"id": number, "title": f"Article {number}", "body": body,
            "html_url": f"https://x/{number}", "updated_at": updated_at}


@pytest.fixture
def env(tmp_path, monkeypatch):
    """A temp working directory with Zendesk and OpenAI both faked."""
    fake = SimpleNamespace(openai=FakeOpenAI(), articles=[make_article(n) for n in (1, 2, 3)])
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("API_KEY", "test")
    monkeypatch.setenv("VECTOR_STORE_ID", "vs_test")
    monkeypatch.setattr(main, "create_client", lambda: fake.openai)
    monkeypatch.setattr(main, "fetch_all_articles", lambda: iter(fake.articles))
    return fake


def last_run():
    with open("logs/last_run.json", encoding="utf-8") as f:
        return json.load(f)


def saved_state():
    with open(".state/state.json", encoding="utf-8") as f:
        return json.load(f)


def test_second_run_skips_everything(env):
    assert main.main() == 0
    assert last_run()["added"] == 3
    assert last_run()["files"] == 3
    assert last_run()["chunks"] == 3

    assert main.main() == 0
    assert last_run()["added"] == 0
    assert last_run()["skipped"] == 3
    assert len(env.openai.uploads()) == 3


def test_edited_article_uploads_one_file_then_deletes_the_old_one(env):
    main.main()
    old_file_id = saved_state()["2"]["file_id"]
    env.openai.calls.clear()
    env.articles[1] = make_article(2, body="<p>edited</p>")

    assert main.main() == 0

    assert last_run()["updated"] == 1
    assert last_run()["skipped"] == 2
    assert env.openai.calls == [("upload", saved_state()["2"]["file_id"]), ("delete", old_file_id)]


def test_new_last_updated_date_alone_is_skipped(env):
    main.main()
    env.articles[0] = make_article(1, updated_at="2026-12-31")
    main.main()
    assert last_run()["skipped"] == 3


def test_failed_upload_exits_1_and_is_not_saved(env):
    env.openai.index_status = "failed"
    assert main.main() == 1
    assert last_run()["failed"] == 3
    assert main.load_state() == {}
    assert env.openai.attached == {}  # orphans were cleaned up


def test_failed_update_keeps_the_old_version(env):
    main.main()
    before = saved_state()
    env.articles[0] = make_article(1, body="<p>edited</p>")
    env.openai.index_status = "failed"

    assert main.main() == 1

    assert saved_state() == before
    assert before["1"]["file_id"] in env.openai.attached


def test_indexing_timeout_cleans_up_the_orphan(env, monkeypatch):
    monkeypatch.setattr(vector_store, "INDEX_TIMEOUT_SEC", 0)
    assert main.main() == 1
    assert env.openai.attached == {}


def test_no_articles_exits_1(env):
    env.articles.clear()
    assert main.main() == 1


def test_zendesk_failure_exits_1_and_keeps_the_state(env, monkeypatch):
    def broken_feed():
        yield env.articles[0]
        raise RuntimeError("Zendesk is down")

    main.main()
    before = saved_state()
    monkeypatch.setattr(main, "fetch_all_articles", broken_feed)
    assert main.main() == 1
    assert saved_state() == before


def test_interrupted_run_keeps_finished_uploads(env, monkeypatch):
    upload_file = main.upload_file

    def interrupted_on_second(client, store_id, filepath, article_url):
        if article_url == "https://x/2":
            raise KeyboardInterrupt
        return upload_file(client, store_id, filepath, article_url)

    monkeypatch.setattr(main, "upload_file", interrupted_on_second)
    with pytest.raises(KeyboardInterrupt):
        main.main()
    assert list(saved_state()) == ["1"]
    assert last_run()["added"] == 1


def test_selects_30_articles_with_the_priority_topic_first():
    articles = [make_article(n) for n in range(1, 50)]
    articles[-1]["title"] = "How to Use YouTube with OptiSigns"
    selected = main.select_articles(iter(articles))
    assert [a["id"] for a in selected] == [49, *range(1, 30)]


def test_existing_state_without_store_id_exits_1(env, monkeypatch):
    main.main()
    monkeypatch.setenv("VECTOR_STORE_ID", "")
    assert main.main() == 1
    assert len(env.openai.uploads()) == 3


def test_article_url_is_stored_and_no_ids_leak_into_the_log_files(env):
    main.main()
    assert {"article_url": "https://x/1"} in env.openai.attached.values()
    assert "vs_test" not in json.dumps([saved_state(), last_run()])


@pytest.mark.parametrize("tokens, chunks", [(1, 1), (800, 1), (801, 2), (1200, 2), (1201, 3)])
def test_estimate_chunks(monkeypatch, tokens, chunks):
    encoding = SimpleNamespace(encode=lambda text, disallowed_special: [0] * tokens)
    monkeypatch.setattr(vector_store.tiktoken, "get_encoding", lambda name: encoding)
    assert vector_store.estimate_chunks("any") == chunks
