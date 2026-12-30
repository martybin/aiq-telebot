import os
import re
import subprocess
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
from lxml import etree
from PIL import Image

MAX_FILE = 10 * 1024 * 1024
MAX_PAGES = 40
MAX_TEXT = 60000
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


class DocumentError(Exception):
    pass


def source_type(item):
    mime = item.get("mime_type", "")
    if mime.startswith("image/") or "width" in item:
        return "image"
    return Path(item.get("file_name", "")).suffix.lower() or {
        "application/pdf": ".pdf", DOCX: ".docx", "text/plain": ".txt"
    }.get(mime, "unknown")


def write_word(path, text):
    doc = Document()
    for style, size in (("Normal", 12), ("Title", 18), ("Heading 1", 15), ("Heading 2", 13)):
        fmt = doc.styles[style]
        fmt.font.name = "Times New Roman"
        fmt.font.size = Pt(size)
        fmt.font.color.rgb = RGBColor(0, 0, 0)
        fmt.paragraph_format.space_after = Pt(6)
        fmt.paragraph_format.line_spacing = 1.1
        props = fmt.element.get_or_add_rPr()
        fonts = props.rFonts
        fonts.set(qn("w:cs"), "DejaVu Sans")
        fonts.attrib.pop(qn("w:cstheme"), None)
        cs = OxmlElement("w:szCs")
        cs.set(qn("w:val"), str(size * 2))
        props.append(cs)
    title = doc.styles["Title"].element.get_or_add_pPr()
    for border in title.findall(qn("w:pBdr")):
        title.remove(border)
    for line in text.splitlines():
        if not line.strip():
            continue
        heading = re.match(r"^(#{1,3})\s+(.+)", line)
        style = ("Title", "Heading 1", "Heading 2")[len(heading[1])-1] if heading else "Normal"
        paragraph = doc.add_paragraph(heading[2] if heading else line, style)
        if re.search(r"[\u0600-\u06ff]", line):
            paragraph._p.get_or_add_pPr().append(OxmlElement("w:bidi"))
    doc.save(path)


def run(folder, *args):
    # Do not pass Telegram or provider credentials to file parsers.
    env = {"HOME": str(folder), "PATH": os.defpath, "LANG": "C.UTF-8"}
    try:
        subprocess.run(args, cwd=folder, env=env, timeout=35, check=True,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
    except subprocess.SubprocessError as error:
        raise DocumentError("فایل خوانده نشد. فایل سالم و بدون رمز بفرست.") from error


def validate_word(data):
    try:
        with ZipFile(BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > 1500 or sum(e.file_size for e in entries) > 50000000:
                raise DocumentError("حجم بازشدهٔ فایل ورد زیاد است.")
            if "word/document.xml" not in archive.namelist():
                raise DocumentError("فایل ورد معتبر نیست.")
            for entry in entries:
                name = entry.filename.lower()
                if "vbaproject" in name or "/embeddings/" in name or "/activex/" in name:
                    raise DocumentError("فایل دارای ماکرو یا شیء جاسازی‌شده پشتیبانی نمی‌شود.")
                if name.endswith((".rels", ".xml")):
                    root = etree.fromstring(archive.read(entry), etree.XMLParser(
                        resolve_entities=False, no_network=True))
                    for node in root.iter():
                        if node.get("TargetMode") == "External" and not node.get("Type", "").endswith("/hyperlink"):
                            raise DocumentError("سند با منابع خارجی پشتیبانی نمی‌شود.")
                        if node.tag in (qn("w:instrText"), qn("w:fldSimple")):
                            code = node.text or node.get(qn("w:instr"), "")
                            if re.search(r"INCLUDE|DDE|DATABASE|LINK\s", code, re.I) and "HYPERLINK" not in code.upper():
                                raise DocumentError("سند دارای فیلد خارجی است.")
    except (BadZipFile, etree.XMLSyntaxError, RuntimeError) as error:
        raise DocumentError("فایل DOCX معتبر نیست.") from error


def convert(folder, source):
    run(folder, "libreoffice", "-env:UserInstallation=" + (folder / "profile").as_uri(),
        "--headless", "--norestore", "--convert-to", "pdf", "--outdir", str(folder), str(source))
    pdf = source.with_suffix(".pdf")
    if not pdf.exists() or not 0 < pdf.stat().st_size <= MAX_FILE:
        raise DocumentError("تبدیل به PDF انجام نشد یا حجم خروجی بیش از ۱۰ مگابایت بود.")
    return pdf


def create(text, formats):
    with TemporaryDirectory() as temp:
        folder = Path(temp)
        word = folder / "AIQ.docx"
        write_word(word, text)
        files = []
        if "pdf" in formats:
            files.append(("AIQ.pdf", convert(folder, word).read_bytes()))
        if "docx" in formats:
            files.append(("AIQ.docx", word.read_bytes()))
        return files


def image_pdf(images):
    pages = []
    for data in images:
        with Image.open(BytesIO(data)) as image:
            image.thumbnail((1600, 1600))
            pages.append(image.convert("RGB"))
    output = BytesIO()
    pages[0].save(output, "PDF", save_all=True, append_images=pages[1:], resolution=150)
    return output.getvalue()


def to_pdf(data, kind):
    if kind == ".pdf":
        if not data.startswith(b"%PDF-"):
            raise DocumentError("فایل PDF معتبر نیست.")
        return data
    with TemporaryDirectory() as temp:
        folder = Path(temp)
        word = folder / "source.docx"
        if kind == ".docx":
            validate_word(data)
            word.write_bytes(data)
        elif kind == ".txt":
            try:
                content = data.decode("utf-8-sig")
                if len(content) > MAX_TEXT:
                    raise DocumentError("متن طولانی است. حداکثر ۶۰ هزار نویسه بفرست.")
                write_word(word, content)
            except ValueError as error:
                raise DocumentError("فایل متنی باید UTF-8 باشد.") from error
        else:
            raise DocumentError("فعلاً PDF، DOCX، متن UTF-8 و عکس پشتیبانی می‌شن.")
        return convert(folder, word).read_bytes()


def extract(data, question, max_images):
    match = re.search(r"(?:صفحه(?:‌های|‌ی| ی)?|pages?)\s*(\d+)(?:\s*(?:تا|[-–])\s*(\d+))?", question, re.I)
    if match and any(v and len(v) > 6 for v in match.groups()):
        raise DocumentError("شمارهٔ صفحه معتبر نیست.")
    first = int(match[1]) if match else 1
    last = int(match[2] or first) if match else MAX_PAGES + 1
    if first < 1 or first > last or (match and last - first >= MAX_PAGES):
        raise DocumentError("شمارهٔ صفحه یا بازه را بررسی کن. حداکثر ۴۰ صفحه انتخاب کن.")
    with TemporaryDirectory() as temp:
        folder = Path(temp)
        path = folder / "source.pdf"
        path.write_bytes(data)
        run(folder, "pdftotext", "-f", str(first), "-l", str(last), str(path), "pages.txt")
        output = folder / "pages.txt"
        if output.stat().st_size > MAX_TEXT * 4:
            raise DocumentError("متن زیاد است. بازهٔ کوچک‌تری از صفحات را مشخص کن.")
        pages = output.read_text().removesuffix("\f").split("\f")
        if len(pages) > MAX_PAGES or sum(map(len, pages)) > MAX_TEXT:
            raise DocumentError("بازهٔ کوچک‌تری مشخص کن، مثلاً صفحه ۱ تا ۵.")
        visual = re.search(r"نمودار|تصویر|عکس|شکل|جدول|chart|diagram|figure|table", question, re.I)
        parts, scans = [], []
        for number, page in enumerate(pages, first):
            if page.strip():
                parts.append(f"[page {number}] {page.strip()}")
            if not page.strip() or visual:
                if len(scans) >= max_images:
                    raise DocumentError("برای بررسی تصویری بازهٔ کوچک‌تری از صفحات را انتخاب کن.")
                run(folder, "pdftoppm", "-f", str(number), "-l", str(number), "-singlefile",
                    "-scale-to", "1500", "-jpeg", str(path), "scan")
                scans.append((folder / "scan.jpg").read_bytes())
                parts.append(f"[page {number}] image {len(scans)}")
        return "\n".join(parts), scans
