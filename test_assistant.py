"""
Asks OptiBot a question through the Responses API and prints the cited sources.

Usage:
    python test_assistant.py "How do I add a YouTube video?"
"""
import os
import re
import sys

from dotenv import load_dotenv

from scraper.vector_store import create_client, get_api_key

MODEL = "gpt-6-luna"
MAX_CITED_URLS = 3
DEFAULT_QUESTION = "How do I add a YouTube video?"

SYSTEM_PROMPT = """You are OptiBot, the customer-support bot for OptiSigns.com.
• Tone: helpful, factual, concise.
• Only answer using the uploaded docs.
• Max 5 bullet points; else link to the doc.
• Cite up to 3 "Article URL:" lines per reply."""

URL_LINE = re.compile(r"Article URL:[*\s]*[\[<(]?(https?://[^\s\])>]+)")


def ask(client, vector_store_id: str, question: str) -> str:
    """Returns the reply, plus 'Article URL:' lines it cited but didn't write."""
    response = client.responses.create(
        model=MODEL,
        instructions=SYSTEM_PROMPT,
        input=question,
        tools=[{"type": "file_search", "vector_store_ids": [vector_store_id]}],
        tool_choice={"type": "file_search"},  # always search, never answer from memory
    )
    if response.status != "completed":
        raise RuntimeError(f"Response ended with status {response.status}: {response.error}")

    text = response.output_text
    already_written = set(URL_LINE.findall(text))
    slots = max(0, MAX_CITED_URLS - len(already_written))
    missing = [u for u in _cited_urls(client, vector_store_id, response) if u not in already_written]
    lines = [f"Article URL: {url}" for url in missing[:slots]]
    return "\n".join([text, "", *lines]) if lines else text


def _cited_urls(client, vector_store_id: str, response) -> list[str]:
    """URLs of the files the answer cites, read from their vector store attributes."""
    file_ids = dict.fromkeys(  # dedupes while keeping the order
        annotation.file_id
        for item in response.output if item.type == "message"
        for part in item.content if part.type == "output_text"
        for annotation in part.annotations if annotation.type == "file_citation"
    )
    files = (
        client.vector_stores.files.retrieve(file_id, vector_store_id=vector_store_id)
        for file_id in file_ids
    )
    urls = ((f.attributes or {}).get("article_url") for f in files)
    return list(dict.fromkeys(url for url in urls if url))


def main() -> None:
    load_dotenv()
    vector_store_id = os.environ.get("VECTOR_STORE_ID")
    if not get_api_key() or not vector_store_id:
        raise SystemExit("Set API_KEY and VECTOR_STORE_ID in .env (run main.py first).")
    sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles may default to cp1252
    question = " ".join(sys.argv[1:]) or DEFAULT_QUESTION
    print(ask(create_client(), vector_store_id, question))


if __name__ == "__main__":
    main()
