import re

from bs4 import BeautifulSoup


def parse_html_to_text(html: str) -> str:
    """Strip an SEC filing's HTML/inline-XBRL down to clean plain text.

    Tables collapse into flattened prose for now - by design, per V1 scope.
    Table-aware parsing is V3's job.
    """
    soup = BeautifulSoup(html, "html.parser")

    # Inline XBRL filings embed a hidden metadata block (display:none) full of
    # duplicate/irrelevant tag data - strip it along with scripts/styles so it
    # doesn't pollute the extracted text.
    for tag in soup(["script", "style"]):
        tag.decompose()
    for tag in soup.select('[style*="display:none"], [style*="display: none"]'):
        tag.decompose()

    text = soup.get_text(separator="\n")
    # Collapse runs of blank lines and trailing whitespace left by get_text().
    lines = [line.strip() for line in text.splitlines()]
    lines = [line for line in lines if line]
    return "\n".join(lines)


def parse_filing(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        html = f.read()
    return parse_html_to_text(html)
