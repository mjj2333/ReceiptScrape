import re
from pathlib import Path

from gmail_client import EmailDetail, Attachment
from link_extractor import extract_links, follow_link


def sanitize_filename(name: str) -> str:
    """Make a string safe for use as a filename."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name)
    name = name.strip(". ")
    return name[:100] if name else "unknown"


def build_filename(sender: str, date_str: str, original_name: str) -> str:
    """Build a structured filename: sender_date_originalname."""
    safe_sender = sanitize_filename(sender)
    safe_name = sanitize_filename(original_name)
    return f"{safe_sender}_{date_str}_{safe_name}"


def ensure_unique(filepath: Path) -> Path:
    """If file exists, append a counter to make it unique."""
    if not filepath.exists():
        return filepath
    stem = filepath.stem
    suffix = filepath.suffix
    parent = filepath.parent
    counter = 1
    while True:
        new_path = parent / f"{stem}_{counter}{suffix}"
        if not new_path.exists():
            return new_path
        counter += 1


def save_attachment(
    att: Attachment,
    email_detail: EmailDetail,
    output_dir: Path,
) -> Path | None:
    """Save an email attachment to disk with structured naming."""
    filename = build_filename(
        email_detail.safe_sender,
        email_detail.date_str,
        att.filename,
    )
    filepath = ensure_unique(output_dir / filename)
    filepath.write_bytes(att.data)
    return filepath


def download_pdf_attachments(
    email_detail: EmailDetail,
    output_dir: Path,
) -> list[Path]:
    """Download all PDF attachments from an email."""
    saved = []
    for att in email_detail.attachments:
        if att.mime_type and "pdf" in att.mime_type.lower():
            path = save_attachment(att, email_detail, output_dir)
            if path:
                saved.append(path)
        elif att.filename and att.filename.lower().endswith(".pdf"):
            path = save_attachment(att, email_detail, output_dir)
            if path:
                saved.append(path)
    return saved


def download_linked_pdfs(
    email_detail: EmailDetail,
    output_dir: Path,
    max_links: int = 5,
) -> list[Path]:
    """Find and follow receipt links in email body, download any PDFs found."""
    saved = []
    links = extract_links(email_detail.html_body)

    for link_info in links[:max_links]:
        url = link_info["url"]
        content, original_filename = follow_link(url)
        if content and original_filename:
            filename = build_filename(
                email_detail.safe_sender,
                email_detail.date_str,
                original_filename,
            )
            if not filename.lower().endswith(".pdf"):
                filename += ".pdf"
            filepath = ensure_unique(output_dir / filename)
            filepath.write_bytes(content)
            saved.append(filepath)

    return saved


def process_email(
    email_detail: EmailDetail,
    output_dir: Path,
    check_attachments: bool = True,
    check_links: bool = True,
) -> list[Path]:
    """Process a single email: download PDF attachments and follow links."""
    output_dir.mkdir(parents=True, exist_ok=True)
    saved = []

    if check_attachments:
        saved.extend(download_pdf_attachments(email_detail, output_dir))

    if check_links:
        saved.extend(download_linked_pdfs(email_detail, output_dir))

    return saved
