"""HTTP and form protocol shared with the Django web client (no GUI dependencies)."""
from __future__ import annotations

import mimetypes
import re
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from pathlib import Path

MAX_PHOTO_UPLOAD_BYTES = 10 * 1024 * 1024


@dataclass
class Node:
    tag: str
    attrs: dict[str, str] = field(default_factory=dict)
    children: list[Node | str] = field(default_factory=list)

    def find(self, tag):
        return next((node for node in self.walk() if node.tag == tag), None)

    def walk(self):
        yield self
        for child in self.children:
            if isinstance(child, Node):
                yield from child.walk()

    def text(self):
        return "".join(child if isinstance(child, str) else child.text() for child in self.children)


class DocumentParser(HTMLParser):
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("document")
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = Node(tag, {key: value or "" for key, value in attrs})
        self.stack[-1].children.append(node)
        if tag not in self.VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                return

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def parse_document(html):
    parser = DocumentParser()
    parser.feed(html)
    parser.close()
    return parser.root


def clean_text(text):
    return " ".join(text.split())


def normalize_number_fields(form, fields):
    numbers = {node.attrs.get("name") for node in form.walk()
               if node.tag == "input" and node.attrs.get("type") == "number"}
    return [(name, value.strip().replace(",", ".") if name in numbers else value) for name, value in fields]


def form_errors(form, fields, files):
    if "novalidate" in form.attrs:
        return []
    values = dict(fields)
    values.update(files)
    labels = {node.attrs["for"]: clean_text(node.text()) for node in form.walk()
              if node.tag == "label" and "for" in node.attrs}
    errors = []
    for node in form.walk():
        attrs = node.attrs
        name = attrs.get("name")
        kind = attrs.get("type", "text").lower()
        if node.tag not in {"input", "select", "textarea"} or not name or kind in {"hidden", "submit", "button"}:
            continue
        if "disabled" in attrs or "readonly" in attrs:
            continue
        label = labels.get(attrs.get("id"), name).rstrip(":")
        value = values.get(name, "").strip()
        if not value:
            if "required" in attrs:
                errors.append(f"{label}. Заполните поле.")
            continue
        if kind == "file":
            path = Path(value)
            if not path.is_file():
                errors.append(f"{label}. Выбранный файл недоступен.")
            elif "data-max-bytes" in attrs and path.stat().st_size > int(attrs["data-max-bytes"]):
                errors.append(f"{label}. {attrs['data-max-error']}")
        elif kind == "date":
            try:
                if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
                    raise ValueError
                parsed = date.fromisoformat(value)
            except ValueError:
                errors.append(f"{label}. Укажите существующую дату в формате ГГГГ-ММ-ДД.")
                continue
            minimum = attrs.get("min")
            maximum = attrs.get("max")
            if minimum and parsed.isoformat() < minimum:
                errors.append(f"{label}. Дата должна быть не раньше {minimum}.")
            if maximum and parsed.isoformat() > maximum:
                errors.append(f"{label}. Дата должна быть не позже {maximum}.")
        elif kind == "number":
            try:
                number = Decimal(value.replace(",", "."))
                if not number.is_finite():
                    raise InvalidOperation
                if "min" in attrs and number < Decimal(attrs["min"]):
                    errors.append(f"{label}. Введите число не меньше {attrs['min']}.")
                if "max" in attrs and number > Decimal(attrs["max"]):
                    errors.append(f"{label}. Введите число не больше {attrs['max']}.")
                step = attrs.get("step", "1")
                if step != "any":
                    base = Decimal(attrs.get("min") or attrs.get("value") or "0")
                    increment = Decimal(step)
                    if increment > 0 and (number - base) % increment:
                        errors.append(f"{label}. Используйте шаг {step} от {base}.")
            except InvalidOperation:
                errors.append(f"{label}. Введите число.")
        elif kind in {"text", "password", "search", "tel", "url", "email"}:
            length = len(values[name].encode("utf-16-le")) // 2
            if attrs.get("minlength") and length < int(attrs["minlength"]):
                errors.append(f"{label}. Минимум {attrs['minlength']} символов.")
            if attrs.get("maxlength") and length > int(attrs["maxlength"]):
                errors.append(f"{label}. Максимум {attrs['maxlength']} символов.")
    return errors


def local_url(base, current, target):
    url = urllib.parse.urljoin(current, target)
    actual = urllib.parse.urlsplit(url)
    expected = urllib.parse.urlsplit(base)
    if actual.scheme not in ("http", "https") or actual.netloc != expected.netloc or actual.scheme != expected.scheme:
        raise ValueError("Разрешены только адреса сервера EnergoCheck.")
    return urllib.parse.urldefrag(url)[0]


def form_request(url, method, fields, files=()):
    """Build a standard HTML form request; preserve duplicate names and CSRF."""
    method = method.upper()
    if method == "GET":
        parts = urllib.parse.urlsplit(url)
        query = urllib.parse.urlencode(fields)
        return urllib.request.Request(urllib.parse.urlunsplit(parts._replace(query=query)), method="GET")
    if method != "POST":
        raise ValueError("Неподдерживаемый метод формы.")
    headers = {"Referer": url}
    if not files:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        return urllib.request.Request(url, data=urllib.parse.urlencode(fields).encode(), headers=headers, method="POST")

    boundary = "EnergoCheck" + uuid.uuid4().hex
    chunks = []

    def safe_name(value):
        return re.sub(r'[\r\n"\\]', "_", str(value))

    def append_part(disposition, data, content_type=None):
        header = f"--{boundary}\r\nContent-Disposition: form-data; {disposition}\r\n"
        if content_type:
            header += f"Content-Type: {content_type}\r\n"
        chunks.extend([header.encode("utf-8"), b"\r\n", data, b"\r\n"])

    for name, value in fields:
        append_part(f'name="{safe_name(name)}"', str(value).encode("utf-8"))
    for name, filename in files:
        path = Path(filename)
        if path.stat().st_size > MAX_PHOTO_UPLOAD_BYTES:
            raise ValueError("Выберите фотографию размером до 10 МБ.")
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        append_part(
            f'name="{safe_name(name)}"; filename="{safe_name(path.name)}"',
            path.read_bytes(),
            mime,
        )
    chunks.append(f"--{boundary}--\r\n".encode())
    headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
    return urllib.request.Request(url, data=b"".join(chunks), headers=headers, method="POST")


@dataclass
class Page:
    url: str
    status: int
    content_type: str
    data: bytes


def fetch_page(opener, base, request):
    local_url(base, base, request.full_url)
    try:
        response = opener.open(request, timeout=180)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        url = local_url(base, base, response.geturl())
        return Page(url, response.status, response.headers.get_content_type(), response.read())
