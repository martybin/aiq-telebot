"""Parse explicit group rosters without sending member details to a model."""
import re

TARGET = r"(?:@[A-Za-z0-9_]{1,32}|[0-9۰-۹٠-٩]{1,16})"
PAIR = re.compile(rf"(.+?)(?:\s*(?:یعنی|=|:|[-–—|])\s*|\s+)({TARGET})")
HEADER = re.compile(r"(?:این )?(?:لیست|فهرست|اسامی|اسم|آیدی)(?:\s+.*)?")
SAVE = {"ثبت کن", "ذخیره کن", "اینا رو ثبت کن", "اینا رو ذخیره کن", "این لیست رو ثبت کن"}
ALL = {"همه", "همگی", "همرو", "همه رو", "همه را", "همه اعضا", "تمام اعضا", "کل لیست",
       "بچه ها", "بچه‌ها", "بچه ها رو", "همه بچه ها", "همه لیست", "همه شون", "همشون"}


def rows_and_command(raw, reply, owner):
    lines = [s.strip(" ،:") for s in re.split(r"[\n،,;؛]+", raw) if s.strip(" ،:")]
    if not lines:
        return [], raw
    # A reply to the caller's own list may carry the action on a separate message.
    if (len(lines) == 1 and reply.get("from", {}).get("id") == owner
            and not reply.get("sender_chat") and reply.get("text")
            and re.search(r"ثبت کن|ذخیره کن|تگ کن|منشن کن", raw)):
        quoted = reply["text"].splitlines()
        if any(PAIR.fullmatch(line.strip()) for line in quoted):
            lines = [line.strip() for line in quoted if line.strip()] + lines
    if len(lines) < 2:
        return [], raw
    if (HEADER.fullmatch(lines[0]) and not PAIR.fullmatch(lines[0])) or lines[0] in SAVE:
        lines.pop(0)
    command = ""
    if lines and (lines[-1] in SAVE or re.search(r"تگ کن|منشن کن|بیاد$|صدا کن", lines[-1])):
        command = lines.pop()
        if command in SAVE:
            command = ""
    if not any(PAIR.fullmatch(line) for line in lines):
        return [], raw
    pairs = []
    for line in lines:
        line = re.sub(r"^(?:[-•*]|\d+[.)-])\s*", "", line)
        match = PAIR.fullmatch(line)
        if not match:
            raise ValueError("هر خط یک اسم و آیدی لازم داره. مثلاً «صادق: @username».")
        name, target = match.groups()
        pairs.append((name.strip(), target))
    if len(pairs) > 20:
        raise ValueError("هر بار حداکثر ۲۰ اسم بفرست.")
    return pairs, command


# An explicit address in a tag command is distinct from a name to look up.
TAG_ACTION = re.compile(
    r"(?<![a-zA-Z0-9_@])(?:(?:تگ|منشن|صدا)\s*(?:کن|بزن|میکنی|می‌کنی|میشه)|(?:tag|mention)\b)", re.I)
ADDRESS = re.compile(r"(?<![\w@+.-])(?:@[A-Za-z0-9_]{1,32}|[0-9۰-۹٠-٩]{1,16})(?=رو\b|و\b|[^\w]|$)")


def explicit_mentions(raw, reply, owner):
    if not TAG_ACTION.search(raw) or re.search(r"ثبت کن|ذخیره کن|تعریف کن|فراموش کن", raw):
        return []
    if (reply.get("from", {}).get("id") == owner and not reply.get("sender_chat")
            and not ADDRESS.search(raw)):
        # Only use a quoted list of literal addresses, never numbers from random prose.
        source = reply.get("text", "").strip()
        if re.fullmatch(rf"{TARGET}(?:[\s,،;؛]+{TARGET})*", source):
            raw = source
    raw = re.sub(r"(?<!\S)(?:https?://)?t\.me/([A-Za-z0-9_]{1,32})(?=[\s،,]|$)", r"@\1", raw)
    people = {}
    for match in ADDRESS.finditer(raw):
        address = match[0]
        if address.startswith("@"):
            people.setdefault(address.lower(), (address, None))
        elif 0 < int(address) < 2**52:
            people.setdefault(int(address), (address, int(address)))
    return list(people.values())
