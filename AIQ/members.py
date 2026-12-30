import re
import sqlite3
from contextlib import suppress
import unicodedata


def normalize(value):
    value = unicodedata.normalize("NFKC", value).casefold()
    value = value.translate(str.maketrans("يكآأإ", "یکااا"))
    return "".join(c for c in value if c.isalnum())


class Members:
    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS members(
                chat INTEGER, uid INTEGER, username TEXT, name TEXT,
                PRIMARY KEY(chat, uid));
            CREATE TABLE IF NOT EXISTS aliases(
                chat INTEGER, owner INTEGER, alias TEXT, target TEXT,
                PRIMARY KEY(chat, owner, alias));
        """)
        self.pending = {}

    def __del__(self):
        if hasattr(self, "db"):
            with suppress(sqlite3.Error):
                self.db.close()

    def observe(self, message):
        chat = message["chat"]["id"]
        if chat >= 0:
            return
        with self.db:
            reply = message.get("reply_to_message", {})
            for entry in (message, reply):
                if entry.get("sender_chat") or entry.get("chat", {}).get("id", chat) != chat:
                    continue
                user = entry.get("from", {})
                if user.get("first_name") and not user.get("is_bot"):
                    self.remember(chat, user)
            for user in message.get("new_chat_members", []):
                if not user.get("is_bot"):
                    self.remember(chat, user)
            if message.get("left_chat_member"):
                self.remove(chat, message["left_chat_member"]["id"])

    def remember(self, chat, user):
        name = " ".join(filter(None, (user["first_name"], user.get("last_name"))))
        username = user.get("username", "").lower()
        if username:
            self.db.execute("UPDATE members SET username='' WHERE chat=? AND username=? AND uid<>?",
                            (chat, username, user["id"]))
        self.db.execute("INSERT OR REPLACE INTO members VALUES(?,?,?,?)",
                        (chat, user["id"], username, name))

    def remove(self, chat, uid):
        self.db.execute("DELETE FROM members WHERE chat=? AND uid=?", (chat, uid))
        self.db.execute("DELETE FROM aliases WHERE chat=? AND (target=? OR owner=?)",
                        (chat, str(uid), uid))

    def lookup(self, chat, owner, name):
        key = normalize(name)
        if not key:
            return []
        if not name.startswith("@"):
            saved = self.db.execute("SELECT target FROM aliases WHERE chat=? AND owner=? AND alias=?",
                                    (chat, owner, key)).fetchone()
            if saved:
                return [saved[0]]
        rows = self.db.execute("SELECT * FROM members WHERE chat=?", (chat,)).fetchall()
        handle = name.lstrip("@").lower()
        exact = [row for row in rows if row["username"] == handle]
        if exact or name.startswith("@"):
            return exact
        for field in ("username", "name"):
            matches = [row for row in rows if key in normalize(row[field])]
            if matches:
                return matches
        return []

    def resolve(self, telegram, chat, target):
        if target.startswith("@"):
            found = self.lookup(chat, None, target)
            if not found:
                return target
            target = str(found[0]["uid"])
        member = telegram.call("getChatMember", chat_id=chat, user_id=int(target))
        with self.db:
            if member["status"] in ("left", "kicked") or member.get("is_member") is False:
                self.remove(chat, int(target))
                return None
            user = member["user"]
            if user.get("is_bot"):
                return None
            self.remember(chat, user)
            return user["id"]

    def handle(self, telegram, message, question, directed, key, now):
        chat, _, owner = key
        if chat >= 0:
            return False
        self.pending = {k: v for k, v in self.pending.items() if v[0] > now}
        pending = self.pending.get(key)
        reply = message.get("reply_to_message", {})
        prompt_reply = pending and reply.get("message_id") in pending[2]
        raw = question.translate(str.maketrans("يك", "یک")).strip(" ،!؟.")
        if not directed and not prompt_reply:
            return False

        tag = re.fullmatch(r"(?:لطفا[ً]? )?(.+?)\s*(?:رو|را|و)?\s+تگ\s*(?:کن|بزن)(?:\s+.*)?", raw)
        define = re.fullmatch(r"(.+?)\s*(?:رو|را|و)?\s+(?:ثبت کن|ذخیره کن|تعریف کن|یعنی|=)\s*(.*)", raw)
        remove = re.fullmatch(r"(.+?)\s+(?:رو |را )?فراموش کن", raw)
        if not (tag or define or remove or pending):
            return False
        if remove:
            with self.db:
                self.db.execute("DELETE FROM aliases WHERE chat=? AND owner=? AND alias=?",
                                (chat, owner, normalize(remove[1])))
            self.pending.pop(key, None)
            telegram.reply(message, "اسم دستی حذف شد.")
            return True

        if tag:
            name = tag[1].strip()
            if not 1 <= len(name) <= 64 or not normalize(name):
                telegram.reply(message, "مثلاً بنویس «ایکیو صادق رو تگ کن».")
                return True
            matches = self.lookup(chat, owner, name)
            self.pending.pop(key, None)
            if len(matches) == 1:
                hit = matches[0]
                target = hit if isinstance(hit, str) else str(hit["uid"])
                try:
                    uid = self.resolve(telegram, chat, target)
                except Exception:
                    telegram.reply(message, "عضویت رو نتونستم بررسی کنم. کمی بعد دوباره امتحان کن یا دسترسی ادمین ربات رو بررسی کن.")
                    return True
                if uid:
                    telegram.mention(message, name, uid)
                    return True
            if len(matches) > 1:
                choices = ["@" + row["username"] if row["username"] else row["name"] for row in matches[:5]]
                reason = "چند نفر پیدا کردم: " + "، ".join(choices)
            else:
                reason = f"«{name}» رو توی این گروه پیدا نکردم."
            ids = telegram.reply(message, reason + " روی همین پیام ریپلای کن و @username یا آیدی عددی بده. "
                                 f"یا روی پیام خودش بنویس «آیکیو {name} رو ثبت کن».")
            self.pending[key] = (now + 300, name, ids)
            return True

        if define:
            name, value = define.groups()
        elif pending and (prompt_reply or re.fullmatch(r"@[A-Za-z0-9_]+|[0-9۰-۹]+", raw)):
            name, value = pending[1], raw
        else:
            return False
        person = reply.get("from", {})
        if (not value and person.get("id") and not person.get("is_bot")
                and not reply.get("sender_chat") and reply.get("chat", {}).get("id", chat) == chat):
            value = str(person["id"])
        if not normalize(name) or len(name) > 64 or not re.fullmatch(r"@[a-zA-Z0-9_]{1,32}|[0-9۰-۹]{1,16}", value):
            telegram.reply(message, "روی پیام شخص ریپلای کن یا بنویس «ایکیو صادق یعنی @username».")
            return True
        target = value.lower() if value.startswith("@") else str(int(value))
        try:
            resolved = self.resolve(telegram, chat, target)
        except Exception:
            resolved = None
        if not resolved:
            telegram.reply(message, "عضویت این آیدی تأیید نشد. یوزرنیم رو با @ بفرست.")
            return True
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO aliases VALUES(?,?,?,?)",
                            (chat, owner, normalize(name), str(resolved)))
        self.pending.pop(key, None)
        note = " (عضویت این یوزرنیم هنوز بررسی نشده)" if isinstance(resolved, str) else ""
        telegram.reply(message, f"«{name}» رو برای تو در همین گروه ذخیره کردم.{note}")
        return True
