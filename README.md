# autobot

A small clone of OptiBot, a customer-support bot. A daily job scrapes help-center
articles, converts them to Markdown and keeps an OpenAI Vector Store in sync. The bot
answers from those articles only, and cites their URLs.

![The bot answering a sample question with its source URL](screenshot.png)

## Setup

```bash
cp .env.sample .env     # then set API_KEY (OpenAI)
```

## Run with Docker

```bash
docker build -t autobot .
docker run --rm -e API_KEY=sk-... autobot
```

It runs once and exits 0, or 1 if an upload failed or nothing was fetched. The first run
prints a `VECTOR_STORE_ID`: save it in `.env`. To upload only changes on later runs,
keep the state on your machine:

```bash
docker run --rm --env-file .env -v "$PWD/.state:/app/.state" -v "$PWD/logs:/app/logs" autobot
```

Ask a question:

```bash
docker run --rm --env-file .env autobot python test_assistant.py "How do I add a YouTube video?"
```

## Run without Docker (Python 3.11+)

```bash
python -m venv venv && source venv/bin/activate    # Windows: venv\Scripts\activate
pip install -r requirements-dev.txt
python main.py
python test_assistant.py "How do I add a YouTube video?"
pytest                  # OpenAI and Zendesk are mocked
```

## How it works

- **Scrape:** reads articles from the public Zendesk API and keeps headings, links, code
  blocks, tables and video links. It syncs 30 of the ~400 articles to keep the first
  upload short, YouTube ones first so the sample question has a source. Raise
  `ARTICLE_LIMIT` in `main.py` to cover more.
- **Delta:** hashes each title + content and compares it with `.state/state.json`. Only
  added and updated articles are uploaded, and an old version is deleted only after the
  new one is indexed.
- **Chunking:** static, 800 tokens with 400 overlap, so steps that cross a boundary stay
  together. The API doesn't report chunk counts, so the logged number is **estimated**
  with `tiktoken`. The first run embedded 30 files, about 191 chunks.
- **Answer:** uses the Responses API with `file_search`, since the Assistants API was shut
  down in August 2026. Each file stores its `article_url`, so cited URLs come from the
  files the answer used. The system prompt is set verbatim in `test_assistant.py`:

```text
You are OptiBot, the customer-support bot for OptiSigns.com.
• Tone: helpful, factual, concise.
• Only answer using the uploaded docs.
• Max 5 bullet points; else link to the doc.
• Cite up to 3 "Article URL:" lines per reply.
```

## Daily job

GitHub Actions runs the Docker image every day at 03:00 UTC, then commits the state and
run summary. It needs the repository secrets `API_KEY` and `VECTOR_STORE_ID`.

[Job logs](../../actions/workflows/daily-sync.yml) · [Last run summary](logs/last_run.json)
