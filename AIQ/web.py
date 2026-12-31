import re
from datetime import date, datetime, timezone
from urllib.parse import urlsplit


class SearchError(Exception):
    pass


def opted_out(question):
    return re.search(r"بدون (?:جست\s*و?\s*جو|سرچ|وب)|(?:سرچ|جست\s*و?\s*جو) نکن|don't search|no web",
                     question.replace("‌", " "), re.I)


def followup_query(question, history):
    if not history or opted_out(question):
        return None
    previous, answer = history[-1]
    if re.search(r"منبعش|منابعش|همین موضوع|همون موضوع|sources?\?", question, re.I):
        return previous
    if "تاریخ جست‌وجو (UTC):" in answer and re.search(
            r"چطور|چی میشه|فردا|دیروز|پس فردا|هفته بعد|what about|tomorrow", question, re.I):
        return previous
    return None


def needs_search(question):
    value = question.casefold().translate(str.maketrans("يك", "یک")).replace("‌", " ")
    if opted_out(value):
        return False
    return bool(re.search(
        r"(?:سرچ|جست\s*و?\s*جو|گوگل)\s*(?:کن|بزن|بگیر)|(?:در|توی|از) (?:وب|اینترنت|گوگل) "
        r"|(?:دلار|طلا|سکه|یورو|بیت کوین|تتر).{0,18}(?:چند|چقد)|(?:آب و هوا|هوای) .{1,40}(?:چطور|چجور|چنده|چطوره)"
        r"|(?:الان|این روزها).*(?:کیست|کجاست|چقدر|کی هست)|(?:رئیس جمهور|رییس جمهور|وزیر|مدیرعامل).*(?:کیه|کیست)"
        r"|وب رو بگرد|هواشناسی|قیمت\s+.{1,45}(?:چند|چقد|بگو)|چه خبر از|خبر روز|به روزترین"
        r"|با (?:لینک|ذکر منبع|منبع)|منبعش|منابعش|آخرین (?:خبر|نسخه|قیمت|وضعیت|نتیجه|تغییر)"
        r"|جدیدترین|اخبار|خبرهای|نرخ روز|قیمت (?:روز|لحظه|دلار|طلا|بیت)|وضعیت فعلی"
        r"|(?:امروز|دیروز|فردا|همین الان|این هفته|الان).*(?:چه روز|چند|چیه|کیه|خبر|قیمت|نتیجه|هوا|بازی|نرخ|ساعت|وضعیت|شد)"
        r"|(?:قیمت|نتیجه|هوا|خبر|نرخ|وضعیت|کیه|ساعت).*(?:امروز|دیروز|فردا|الان)"
        r"|\b(?:search (?:the )?web|web search|look up|latest|today|current|breaking news|with sources)\b",
        value))


def valid_url(url):
    if not isinstance(url, str) or len(url) > 1000 or re.search(r"[\s<>\x00-\x1f]", url):
        return False
    try:
        parsed = urlsplit(url)
        return parsed.scheme in ("https", "http") and parsed.hostname and not parsed.username
    except ValueError:
        return False


def format_result(result, checked):
    if result.get("status") != "completed":
        raise SearchError
    urls = []
    blocks = []
    for entry in result.get("output", []):
        if entry.get("type") != "message":
            continue
        for block in entry.get("content", []):
            if block.get("type") != "output_text":
                continue
            blocks.append(block["text"])
            for annotation in block.get("annotations", []):
                url = annotation.get("url")
                if annotation.get("type") == "url_citation" and valid_url(url) and url not in urls:
                    urls.append(url)
    if not urls:
        raise SearchError
    dates = {}
    lines = []
    cited = []

    def reference(url):
        if url not in urls or (url not in cited and len(cited) >= 4):
            return ""
        if url not in cited:
            cited.append(url)
        return f"[{cited.index(url) + 1}]"

    for line in "\n".join(blocks).splitlines():
        # Grok sometimes turns the URL in a DATE row into another native citation.
        stamp = re.fullmatch(
            r"(?:DATE[: ]+)?(\d{4}-\d{2}-\d{2})\s+(?:\[\[?\d+\]\]?\()?(.+)", line.strip().strip("`"))
        if stamp:
            link = stamp[2] if stamp[2] in urls else stamp[2].removesuffix(")")
            if link in urls:
                try:
                    published = date.fromisoformat(stamp[1])
                    if published <= checked:
                        dates[link] = published.isoformat()
                except ValueError:
                    pass
                continue
        if line.strip().startswith("DATE "):
            continue
        line = re.sub(r"\[\[?[^\]\n]*\]\]?\((https?://[^\s)]+)\)", lambda m: reference(m[1]), line)
        line = re.sub(r"https?://\S+", lambda m: reference(m[0]), line)
        lines.append(line)
    answer = "\n".join(lines).strip()
    if not answer or not cited:
        raise SearchError
    sources = [f"[{i}] تاریخ انتشار: {dates.get(link, 'نامشخص')}\n{link}"
               for i, link in enumerate(cited, 1)]
    return f"{answer}\n\nمنابع\n" + "\n".join(sources) + f"\nتاریخ جست‌وجو (UTC): {checked}"


def search_date():
    return datetime.now(timezone.utc).date()
