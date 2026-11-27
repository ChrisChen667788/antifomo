"""Parse user-supplied bytes without fetching mail resources or extracting attachments."""

import base64
import binascii
from email import policy
from email.parser import BytesParser
from hashlib import sha256
import re

from fastapi import HTTPException

MAX_BYTES = 131072
STAMP = r"(?:\d{2,5}:)?[0-5]\d:[0-5]\d\.\d{3}"
TIMES = re.compile(rf"^({STAMP})[ \t]+-->[ \t]+({STAMP})(?:[ \t].*)?$")


def invalid(detail):
    raise HTTPException(422, detail)


def paragraphs(text):
    return [
        p.strip()
        for p in re.split(
            r"\n[ \t]*\n+", text.replace("\r\n", "\n").replace("\r", "\n")
        )
        if p.strip()
    ]


def mail(raw):
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    if not msg.keys():
        invalid("邮件缺少可识别的邮件头")

    # Walk only into multipart containers, never into an attached message.
    def plain(part):
        if part.get_content_disposition() == "attachment" or part.get_filename():
            return []
        if part.get_content_maintype() == "multipart":
            parts = [plain(child) for child in part.iter_parts()]
            if part.get_content_subtype() == "alternative":
                return next((items for items in parts if items), [])
            return [p for group in parts for p in group]
        if part.get_content_type() != "text/plain":
            return []
        data = part.get_payload(decode=True)
        if not isinstance(data, bytes):
            invalid("无法解码邮件正文")
        try:
            body = data.decode(part.get_content_charset() or "utf-8", errors="strict")
        except (UnicodeDecodeError, LookupError):
            invalid("邮件正文编码无法识别")
        return paragraphs(body)

    try:
        sections = plain(msg)
    except RecursionError:
        invalid("邮件嵌套过深")
    metadata = {
        key: str(msg[key])[:500] for key in ("Subject", "From", "Date") if msg[key]
    }
    return metadata, [
        (f"邮件正文第 {i} 段", body) for i, body in enumerate(sections, 1)
    ]


def milliseconds(stamp):
    total = 0
    whole, fraction = stamp.split(".")
    for field in whole.split(":"):
        total = total * 60 + int(field)
    return total * 1000 + int(fraction)


def captions(raw):
    try:
        blocks = paragraphs(raw.decode("utf-8-sig"))
    except UnicodeDecodeError:
        invalid("字幕应使用 UTF-8 编码")
    if (
        not blocks
        or not re.match(r"^WEBVTT(?:[ \t]|$)", blocks[0].splitlines()[0])
        or "-->" in blocks[0]
    ):
        invalid("字幕需要 WEBVTT 标题及空行")
    out = []
    for block in blocks[1:]:
        lines = block.splitlines()
        if re.match(r"^NOTE(?:[ \t]|$)", lines[0]) or lines[0] in ("STYLE", "REGION"):
            continue
        offset = 0 if "-->" in lines[0] else 1
        match = TIMES.fullmatch(lines[offset]) if len(lines) > offset else None
        if (
            not match
            or len(lines) <= offset + 1
            or milliseconds(match[1]) >= milliseconds(match[2])
        ):
            invalid(f"第 {len(out) + 1} 条字幕时间或正文无效")
        out.append((f"{match[1]} → {match[2]}", "\n".join(lines[offset + 1 :])))
    return {}, out


def parse(filename, encoded):
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        invalid("无法解码文件")
    if not raw or len(raw) > MAX_BYTES:
        invalid("文件大小应在 1 字节至 128 KiB 之间")
    ext = filename.rsplit(".", 1)[-1].lower()
    if ext not in ("eml", "vtt"):
        invalid("仅支持 EML 邮件与 WebVTT 字幕")
    try:
        headers, parts = mail(raw) if ext == "eml" else captions(raw)
    except RecursionError:
        invalid("文件嵌套过深")
    if (
        not parts
        or len(parts) > 250
        or any(len(text) > 8000 or "\0" in text for _, text in parts)
    ):
        invalid("需要 1 至 250 条可读文本，每段最多 8000 字")
    return {
        "format": ext,
        "sha256": sha256(raw).hexdigest(),
        "headers": headers,
        "segments": [
            {"index": i, "locator": loc, "text": body}
            for i, (loc, body) in enumerate(parts, 1)
        ],
    }
