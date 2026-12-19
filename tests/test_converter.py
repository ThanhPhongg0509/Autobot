from scraper.markdown_converter import article_to_markdown, body_to_markdown


def test_article_starts_with_title_and_article_url():
    md = article_to_markdown(
        {"title": "Hello", "html_url": "https://x/1", "updated_at": "2026-01-01", "body": "<p>Hi</p>"}
    )
    assert md.startswith("# Hello\n\nArticle URL: https://x/1\n")


def test_keeps_headings_and_relative_links():
    md = body_to_markdown('<h2>Setup</h2><p>See <a href="/hc/en-us/articles/1">this</a></p>')
    assert "## Setup" in md
    assert "[this](/hc/en-us/articles/1)" in md


def test_keeps_code_block_with_language_and_line_breaks():
    md = body_to_markdown(
        '<pre><code class="language-json">{<br/>  <span class="token">"a"</span>: 1<br/>}</code></pre>'
    )
    assert '```json\n{\n  "a": 1\n}\n```' in md


def test_unknown_code_language_is_left_blank():
    assert "```\nls\n```" in body_to_markdown('<pre><code class="language-auto">ls</code></pre>')


def test_keeps_table():
    md = body_to_markdown("<table><tr><th>A</th><th>B</th></tr><tr><td>1</td><td>2</td></tr></table>")
    assert "| A | B |" in md
    assert "| 1 | 2 |" in md


def test_embedded_videos_become_links():
    md = body_to_markdown(
        '<iframe src="//www.youtube.com/embed/abc"></iframe><video src="https://x/v.mp4"></video>'
    )
    assert "[Video](https://www.youtube.com/embed/abc)" in md
    assert "[Video](https://x/v.mp4)" in md


def test_removes_nbsp_scripts_and_empty_headings():
    md = body_to_markdown("<h2>&nbsp;</h2><script>bad()</script><p>a&nbsp;&nbsp;b</p>")
    assert md == "a b"
