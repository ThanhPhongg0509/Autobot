# autobot

Scrapes a Zendesk help center, converts the articles to Markdown and keeps an
OpenAI Vector Store in sync with a daily delta job. A support bot (OptiBot)
answers questions from it through the Responses API with `file_search`.

## Setup

```bash
python -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.sample .env           # then set API_KEY
```

## Run locally

```bash
python main.py                # first run prints VECTOR_STORE_ID: save it in .env
python test_assistant.py "How do I add a YouTube video?"
```

Tests (no network calls to OpenAI or Zendesk): `pip install -r requirements-dev.txt && pytest`

## Docker

```bash
docker build -t autobot .
docker run --rm -e API_KEY=sk-... autobot
```

It runs once and exits 0, or 1 if an upload failed or nothing was fetched. To keep
the delta between runs, add `-e VECTOR_STORE_ID=vs_...`,
`-v "$PWD/.state:/app/.state"` and `-v "$PWD/logs:/app/logs"`.

## How it works

- **Scope:** syncs 30 of the ~400 articles, to keep the first upload short. Articles
  about YouTube go first so the sample question can be answered, then the help center's
  own order. Raise `ARTICLE_LIMIT` in `main.py` to cover more.
- **Delta:** each article's title + content is hashed and compared with
  `.state/state.json` to decide added / updated / skipped. Only the first two are
  uploaded. An old version is deleted only after the new one is indexed.
- **Chunking:** static, 800 tokens with 400 overlap. Most articles cover one topic in
  a few chunks, and the overlap keeps steps that span a boundary together.
- **Chunk count:** the API doesn't report it, so the logged number is **estimated**
  with `tiktoken`. `files` and `chunks` count what was embedded in that run.
- **Citations:** each file stores its `article_url` as a vector store attribute, and
  `test_assistant.py` prints the URLs of the files the answer actually cites.

System prompt, set verbatim in `test_assistant.py`:

```text
You are OptiBot, the customer-support bot for OptiSigns.com.
• Tone: helpful, factual, concise.
• Only answer using the uploaded docs.
• Max 5 bullet points; else link to the doc.
• Cite up to 3 "Article URL:" lines per reply.
```

## Daily job

GitHub Actions runs the Docker image every day at 03:00 UTC, then commits the state
and the run summary. It needs the repository secrets `API_KEY` and `VECTOR_STORE_ID`.

- [Job logs](../../actions/workflows/daily-sync.yml)
- [Last run summary](logs/last_run.json)

## Screenshot

![OptiBot answering a sample question](screenshot.png)
