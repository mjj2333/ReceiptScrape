import re
from urllib.parse import urlparse, urljoin

import requests
from bs4 import BeautifulSoup

# Common receipt/download link patterns
RECEIPT_LINK_PATTERNS = [
    re.compile(r"receipt", re.IGNORECASE),
    re.compile(r"invoice", re.IGNORECASE),
    re.compile(r"download", re.IGNORECASE),
    re.compile(r"statement", re.IGNORECASE),
    re.compile(r"bill", re.IGNORECASE),
    re.compile(r"order.*confirm", re.IGNORECASE),
    re.compile(r"view.*pdf", re.IGNORECASE),
    re.compile(r"get.*pdf", re.IGNORECASE),
    re.compile(r"\.pdf", re.IGNORECASE),
]

# Link text patterns that suggest a download
DOWNLOAD_TEXT_PATTERNS = [
    re.compile(r"download", re.IGNORECASE),
    re.compile(r"view\s*(your\s*)?receipt", re.IGNORECASE),
    re.compile(r"view\s*(your\s*)?invoice", re.IGNORECASE),
    re.compile(r"get\s*(your\s*)?receipt", re.IGNORECASE),
    re.compile(r"print\s*(your\s*)?receipt", re.IGNORECASE),
    re.compile(r"view\s*(your\s*)?statement", re.IGNORECASE),
    re.compile(r"view\s*pdf", re.IGNORECASE),
    re.compile(r"open\s*pdf", re.IGNORECASE),
]

# URLs to skip (tracking, unsubscribe, social media, etc.)
SKIP_DOMAINS = {
    "facebook.com", "twitter.com", "instagram.com", "linkedin.com",
    "youtube.com", "tiktok.com", "pinterest.com",
    "list-manage.com", "mailchimp.com",  # Email marketing
}

SKIP_URL_PATTERNS = [
    re.compile(r"unsubscribe", re.IGNORECASE),
    re.compile(r"optout", re.IGNORECASE),
    re.compile(r"opt-out", re.IGNORECASE),
    re.compile(r"manage.preferences", re.IGNORECASE),
    re.compile(r"email.preferences", re.IGNORECASE),
    re.compile(r"privacy.policy", re.IGNORECASE),
    re.compile(r"terms.of.service", re.IGNORECASE),
]

# Request timeout in seconds
TIMEOUT = 15

# Max response size to download (50MB)
MAX_DOWNLOAD_SIZE = 50 * 1024 * 1024


def extract_links(html_body: str) -> list[dict]:
    """
    Extract links from HTML email body that might be receipt/download links.
    Returns list of dicts with 'url', 'text', and 'score' keys.
    """
    if not html_body:
        return []

    soup = BeautifulSoup(html_body, "html.parser")
    candidates = []

    for tag in soup.find_all("a", href=True):
        url = tag["href"].strip()
        link_text = tag.get_text(strip=True)

        # Skip empty, mailto, tel, and javascript links
        if not url or url.startswith(("mailto:", "tel:", "javascript:")):
            continue

        # Skip social media and marketing links
        try:
            domain = urlparse(url).netloc.lower()
            if any(skip in domain for skip in SKIP_DOMAINS):
                continue
        except Exception:
            continue

        # Skip unsubscribe/opt-out links
        if any(pat.search(url) for pat in SKIP_URL_PATTERNS):
            continue

        # Score the link based on how likely it is to be a receipt
        score = _score_link(url, link_text)
        if score > 0:
            candidates.append({
                "url": url,
                "text": link_text,
                "score": score,
            })

    # Sort by score descending
    candidates.sort(key=lambda x: x["score"], reverse=True)
    return candidates


def _score_link(url: str, text: str) -> int:
    """Score a link based on how likely it leads to a PDF receipt."""
    score = 0

    # Direct PDF link is highest signal
    if url.lower().endswith(".pdf"):
        score += 10

    # URL contains receipt-related keywords
    for pat in RECEIPT_LINK_PATTERNS:
        if pat.search(url):
            score += 3
            break

    # Link text suggests a download action
    for pat in DOWNLOAD_TEXT_PATTERNS:
        if pat.search(text):
            score += 5
            break

    # Link text contains receipt-related keywords
    for pat in RECEIPT_LINK_PATTERNS:
        if pat.search(text):
            score += 2
            break

    return score


def follow_link(url: str) -> tuple[bytes | None, str | None]:
    """
    Follow a link and return (content, filename) if it resolves to a PDF.
    Returns (None, None) if the link doesn't lead to a PDF.
    """
    try:
        # First, do a HEAD request to check content type
        head_resp = requests.head(
            url, allow_redirects=True, timeout=TIMEOUT,
            headers={"User-Agent": "Mozilla/5.0"}
        )

        content_type = head_resp.headers.get("Content-Type", "").lower()

        # If HEAD says it's a PDF, download it
        if "application/pdf" in content_type:
            return _download_pdf(head_resp.url)

        # If HEAD says it's HTML, fetch it and look for PDF links on the page
        if "text/html" in content_type:
            return _follow_html_page(head_resp.url)

        # If HEAD isn't conclusive, try GET
        if "pdf" in url.lower():
            return _download_pdf(url)

        return None, None

    except requests.RequestException:
        return None, None


def _download_pdf(url: str) -> tuple[bytes | None, str | None]:
    """Download a PDF from the given URL."""
    try:
        resp = requests.get(
            url, allow_redirects=True, timeout=TIMEOUT, stream=True,
            headers={"User-Agent": "Mozilla/5.0"}
        )
        resp.raise_for_status()

        content_type = resp.headers.get("Content-Type", "").lower()
        if "application/pdf" not in content_type and not url.lower().endswith(".pdf"):
            return None, None

        # Read content with size limit
        content = b""
        for chunk in resp.iter_content(chunk_size=8192):
            content += chunk
            if len(content) > MAX_DOWNLOAD_SIZE:
                return None, None

        if not content:
            return None, None

        # Try to get filename from Content-Disposition header
        filename = _extract_filename(resp) or _filename_from_url(url) or "receipt.pdf"
        if not filename.lower().endswith(".pdf"):
            filename += ".pdf"

        return content, filename

    except requests.RequestException:
        return None, None


def _follow_html_page(url: str) -> tuple[bytes | None, str | None]:
    """Fetch an HTML page and look for PDF download links on it."""
    try:
        resp = requests.get(
            url, allow_redirects=True, timeout=TIMEOUT,
            headers={"User-Agent": "Mozilla/5.0"}
        )
        resp.raise_for_status()

        soup = BeautifulSoup(resp.text, "html.parser")

        # Look for direct PDF links on the page
        for tag in soup.find_all("a", href=True):
            href = tag["href"].strip()
            full_url = urljoin(url, href)
            link_text = tag.get_text(strip=True).lower()

            is_pdf_url = href.lower().endswith(".pdf")
            is_download_text = any(
                pat.search(link_text) for pat in DOWNLOAD_TEXT_PATTERNS
            )

            if is_pdf_url or (is_download_text and _score_link(full_url, link_text) > 3):
                content, filename = _download_pdf(full_url)
                if content:
                    return content, filename

        return None, None

    except requests.RequestException:
        return None, None


def _extract_filename(resp: requests.Response) -> str | None:
    """Extract filename from Content-Disposition header."""
    cd = resp.headers.get("Content-Disposition", "")
    if not cd:
        return None
    # Try to find filename= or filename*= in the header
    match = re.search(r'filename[*]?=["\']?([^"\';]+)', cd)
    if match:
        return match.group(1).strip()
    return None


def _filename_from_url(url: str) -> str | None:
    """Extract a filename from the URL path."""
    path = urlparse(url).path
    if "/" in path:
        name = path.rsplit("/", 1)[-1]
        if "." in name:
            return name
    return None
