import base64
import email.utils
import re
from dataclasses import dataclass, field
from datetime import datetime

from googleapiclient.discovery import Resource


@dataclass
class EmailSummary:
    msg_id: str
    subject: str
    sender: str
    sender_email: str
    date: datetime
    snippet: str
    has_attachments: bool = False

    @property
    def display_sender(self) -> str:
        return self.sender if self.sender else self.sender_email

    @property
    def date_str(self) -> str:
        return self.date.strftime("%Y-%m-%d")


@dataclass
class Attachment:
    filename: str
    mime_type: str
    data: bytes
    size: int = 0


@dataclass
class EmailDetail:
    msg_id: str
    subject: str
    sender: str
    sender_email: str
    date: datetime
    html_body: str = ""
    text_body: str = ""
    attachments: list[Attachment] = field(default_factory=list)

    @property
    def safe_sender(self) -> str:
        """Filesystem-safe sender name."""
        name = self.sender if self.sender else self.sender_email.split("@")[0]
        # Remove/replace characters not safe for filenames
        name = re.sub(r'[<>:"/\\|?*]', "", name)
        name = name.strip().replace(" ", "-")
        return name[:50]  # Truncate long names

    @property
    def date_str(self) -> str:
        return self.date.strftime("%Y-%m-%d")


def _parse_sender(from_header: str) -> tuple[str, str]:
    """Extract display name and email from a From header."""
    name, addr = email.utils.parseaddr(from_header)
    return name, addr


def _parse_date(date_header: str) -> datetime:
    """Parse email date header into datetime."""
    try:
        parsed = email.utils.parsedate_to_datetime(date_header)
        return parsed
    except Exception:
        return datetime.now()


def _get_header(headers: list[dict], name: str) -> str:
    """Get a header value by name."""
    for h in headers:
        if h["name"].lower() == name.lower():
            return h["value"]
    return ""


def _extract_parts(payload: dict, service: Resource, msg_id: str) -> tuple[str, str, list[Attachment]]:
    """Recursively extract body text and attachments from message payload."""
    html_body = ""
    text_body = ""
    attachments = []

    mime_type = payload.get("mimeType", "")
    parts = payload.get("parts", [])

    if parts:
        for part in parts:
            h, t, a = _extract_parts(part, service, msg_id)
            if h:
                html_body += h
            if t:
                text_body += t
            attachments.extend(a)
    else:
        body = payload.get("body", {})
        filename = payload.get("filename", "")

        if filename and body.get("attachmentId"):
            # This is an attachment
            att_id = body["attachmentId"]
            att = service.users().messages().attachments().get(
                userId="me", messageId=msg_id, id=att_id
            ).execute()
            data = base64.urlsafe_b64decode(att["data"])
            attachments.append(Attachment(
                filename=filename,
                mime_type=mime_type,
                data=data,
                size=len(data),
            ))
        elif mime_type == "text/html" and body.get("data"):
            html_body = base64.urlsafe_b64decode(body["data"]).decode("utf-8", errors="replace")
        elif mime_type == "text/plain" and body.get("data"):
            text_body = base64.urlsafe_b64decode(body["data"]).decode("utf-8", errors="replace")

    return html_body, text_body, attachments


def search_emails(service: Resource, query: str, max_results: int = 200) -> list[EmailSummary]:
    """Search Gmail with the given query string. Returns summaries."""
    results = []
    page_token = None

    while len(results) < max_results:
        resp = service.users().messages().list(
            userId="me",
            q=query,
            maxResults=min(100, max_results - len(results)),
            pageToken=page_token,
        ).execute()

        messages = resp.get("messages", [])
        if not messages:
            break

        # Batch fetch metadata for all messages on this page
        for msg_ref in messages:
            msg = service.users().messages().get(
                userId="me",
                id=msg_ref["id"],
                format="metadata",
                metadataHeaders=["From", "Subject", "Date"],
            ).execute()

            headers = msg.get("payload", {}).get("headers", [])
            sender_name, sender_email = _parse_sender(_get_header(headers, "From"))
            date = _parse_date(_get_header(headers, "Date"))
            subject = _get_header(headers, "Subject")

            # Check for attachments by looking at payload parts
            payload = msg.get("payload", {})
            has_attachments = _check_has_attachments(payload)

            results.append(EmailSummary(
                msg_id=msg_ref["id"],
                subject=subject,
                sender=sender_name,
                sender_email=sender_email,
                date=date,
                snippet=msg.get("snippet", ""),
                has_attachments=has_attachments,
            ))

        page_token = resp.get("nextPageToken")
        if not page_token:
            break

    return results


def _check_has_attachments(payload: dict) -> bool:
    """Check if a message payload has attachments."""
    parts = payload.get("parts", [])
    for part in parts:
        if part.get("filename"):
            return True
        if _check_has_attachments(part):
            return True
    return False


def get_email_detail(service: Resource, msg_id: str) -> EmailDetail:
    """Fetch full email content including body and attachments."""
    msg = service.users().messages().get(
        userId="me", id=msg_id, format="full"
    ).execute()

    headers = msg.get("payload", {}).get("headers", [])
    sender_name, sender_email = _parse_sender(_get_header(headers, "From"))
    date = _parse_date(_get_header(headers, "Date"))
    subject = _get_header(headers, "Subject")

    html_body, text_body, attachments = _extract_parts(
        msg["payload"], service, msg_id
    )

    return EmailDetail(
        msg_id=msg_id,
        subject=subject,
        sender=sender_name,
        sender_email=sender_email,
        date=date,
        html_body=html_body,
        text_body=text_body,
        attachments=attachments,
    )
