"""
Converts a Zendesk article (HTML body) into clean Markdown.

Zendesk's `body` field holds only the article content (nav, sidebar and ads
live in the theme template), so there is no page chrome to strip here.

Every file starts with an "Article URL: <url>" line because the system prompt
asks the model to cite exactly that.
"""
import re

from bs4 import BeautifulSoup
from markdownify import markdownify as html_to_md

NBSP = "\xa0"


def article_to_markdown(article: dict) -> str:
    title = article.get("title", "").strip()
    url = article.get("html_url", "")
    updated_at = article.get("updated_at", "")
    return (
        f"# {title}\n\n"
        f"Article URL: {url}\n"
        f"Last Updated: {updated_at}\n\n"
        f"---\n\n"
        f"{body_to_markdown(article.get('body') or '')}\n"
    )


def body_to_markdown(html: str) -> str:
    md = html_to_md(
        _clean_html(html),
        heading_style="ATX",
        bullets="-",
        code_language_callback=_code_language,
        escape_misc=False,  # no needless backslashes in plain text
    )
    md = re.sub(r"[ \t]+\n", "\n", md)
    md = re.sub(r"\n{3,}", "\n\n", md)
    return md.strip()


def slugify(title: str, article_id: int) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return f"{slug}-{article_id}"


def _clean_html(html: str) -> str:
    soup = BeautifulSoup(html.replace("&nbsp;", " ").replace(NBSP, " "), "html.parser")

    for tag in soup(["script", "style"]):
        tag.decompose()

    # Embedded players can't be rendered in Markdown, so keep them as links.
    for tag in soup(["iframe", "video"]):
        _replace_with_video_link(soup, tag)

    for heading in soup(["h1", "h2", "h3", "h4", "h5", "h6"]):
        if not heading.get_text(strip=True) and not heading.find(["img", "a"]):
            heading.decompose()

    # Flatten <pre> to plain text: syntax-highlighting spans and links inside
    # code would otherwise leak Markdown syntax into the code block.
    for pre in soup("pre"):
        for br in pre("br"):
            br.replace_with("\n")
        language = _find_language(pre)
        pre.string = pre.get_text()
        pre["data-language"] = language

    return str(soup)


def _replace_with_video_link(soup: BeautifulSoup, tag) -> None:
    source = tag.find("source")
    src = tag.get("src") or (source.get("src") if source else None)
    if not src:
        tag.decompose()
        return
    link = soup.new_tag("a", href=f"https:{src}" if src.startswith("//") else src)
    link.string = "Video"
    paragraph = soup.new_tag("p")
    paragraph.append(link)
    tag.replace_with(paragraph)


def _find_language(pre) -> str:
    """Reads `language-xxx` from <pre> or its <code>. 'auto' means unknown."""
    for tag in [pre, *pre("code")]:
        for css_class in tag.get("class", []):
            if css_class.startswith("language-"):
                language = css_class.removeprefix("language-")
                return "" if language == "auto" else language
    return ""


def _code_language(pre) -> str:
    return pre.get("data-language", "")
