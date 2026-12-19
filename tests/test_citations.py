from types import SimpleNamespace as NS

import pytest

from test_assistant import ask


def fake_client(text, cited, status="completed"):
    annotations = [NS(type="file_citation", file_id=file_id) for file_id in cited]
    message = NS(type="message", content=[NS(type="output_text", annotations=annotations)])
    response = NS(status=status, error=None, output_text=text,
                  output=[NS(type="file_search_call"), message])
    return NS(
        responses=NS(create=lambda **kwargs: response),
        vector_stores=NS(files=NS(retrieve=lambda file_id, vector_store_id: NS(
            attributes={"article_url": f"https://x/{file_id}"}))),
    )


def test_appends_cited_urls_without_duplicates():
    reply = ask(fake_client("Answer", ["a", "a", "b"]), "vs", "q")
    assert reply == "Answer\n\nArticle URL: https://x/a\nArticle URL: https://x/b"


def test_prints_at_most_three_urls():
    assert ask(fake_client("Answer", list("abcde")), "vs", "q").count("Article URL:") == 3


def test_does_not_repeat_lines_the_model_wrote():
    text = "Answer\nArticle URL: https://x/a"
    assert ask(fake_client(text, ["a"]), "vs", "q") == text


def test_no_citations_means_no_made_up_url():
    assert ask(fake_client("I don't know", []), "vs", "q") == "I don't know"


def test_incomplete_response_raises():
    with pytest.raises(RuntimeError):
        ask(fake_client("", [], status="incomplete"), "vs", "q")
