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
            # Older versions allowed arbitrary @handles. Only use numeric bindings.
            saved = self.db.execute("""
                SELECT m.* FROM aliases a JOIN members m
                ON a.chat=m.chat AND a.target=CAST(m.uid AS TEXT)
                WHERE a.chat=? AND a.owner=? AND a.alias=?
            """, (chat, owner, key)).fetchone()
            if saved:
                return [saved]
        handle = name.removeprefix("@").casefold()
        exact = self.db.execute("SELECT * FROM members WHERE chat=? AND username=? AND username<>''",
                                (chat, handle)).fetchall()
        if exact or name.startswith("@"):
            return exact
        rows = self.db.execute("SELECT * FROM members WHERE chat=?", (chat,)).fetchall()
        # Match whole components: "ali" must not select "alireza".
        matches = []
        for row in rows:
            parts = re.findall(r"[^\W_]+", row["name"] + " " + row["username"])
            if key == normalize(row["name"]) or key in map(normalize, parts):
                matches.append(row)
        return matches

    def verify(self, telegram, chat, uid):
        try:
            member = telegram.call("getChatMember", chat_id=chat, user_id=uid)
        except Exception:
            return None
        with self.db:
            if member["status"] in ("left", "kicked") or member.get("is_member") is False:
                self.remove(chat, uid)
                return None
            user = member["user"]
            if user.get("is_bot") or user["id"] != uid:
                return None
            self.remember(chat, user)
            return uid

    def handle(self, telegram, message, question, directed, key):
        chat, _, owner = key
        if not directed or chat >= 0:
            return False
        raw = question.translate(str.maketrans("يك", "یک")).strip(" ،!؟.")
        raw_tag = re.sub(r"^(?:لطفاً? |به |بگو |می‌شه |میشه )+", "", raw)
        tag = re.fullmatch(
            r"(.+?)(?:\s*(?:رو|را|و)?\s+(?:تگ\s*(?:کن|بزن)|منشن کن|صدا کن)(?:\s+.*)?"
            r"|\s+(?:بیاد|بیاید|بیا)(?:\s+.*)?)", raw_tag)
        if not tag:
            tag = re.fullmatch(r"(?:تگ کن|صدا کن|منشن کن)\s+(.+)", raw_tag)
        define = re.fullmatch(r"(.+?)(?:\s+(?:رو|را|و))?\s+(?:ثبت کن|ذخیره کن|تعریف کن|یعنی|=)\s*(.*)", raw)
        remove = re.fullmatch(r"(.+?)\s+(?:رو |را )?فراموش کن", raw)
        if remove:
            with self.db:
                self.db.execute("DELETE FROM aliases WHERE chat=? AND owner=? AND alias=?",
                                (chat, owner, normalize(remove[1])))
            telegram.reply(message, "اسم دستی حذف شد.")
            return True
        if define:
            name, value = define.groups()
            reply = message.get("reply_to_message", {})
            person = reply.get("from", {})
            if (not value and not person.get("is_bot") and not reply.get("sender_chat")
                    and reply.get("chat", {}).get("id", chat) == chat):
                value = str(person.get("id", ""))
            uid = None
            if re.fullmatch(r"@[a-zA-Z0-9_]{1,32}", value):
                found = self.lookup(chat, owner, value)
                if len(found) == 1:
                    uid = found[0]["uid"]
            elif re.fullmatch(r"[0-9۰-۹]{1,16}", value):
                uid = int(value)
            if not uid or not normalize(name) or len(name) > 64 or not self.verify(telegram, chat, uid):
                telegram.reply(message, "نمی‌دونم")
                return True
            if value.startswith("@") and not self.lookup(chat, owner, value):
                telegram.reply(message, "نمی‌دونم")
                return True
            with self.db:
                self.db.execute("INSERT OR REPLACE INTO aliases VALUES(?,?,?,?)",
                                (chat, owner, normalize(name), str(uid)))
            telegram.reply(message, "اسم رو برای تو در همین گروه ذخیره کردم.")
            return True
        if tag:
            name = tag[1].strip()
            hits = self.lookup(chat, owner, name) if len(name) <= 64 else []
            if len(hits) == 1:
                uid = hits[0]["uid"]
                if self.verify(telegram, chat, uid):
                    # Recheck after refreshing a possibly stale name or handle.
                    current = self.lookup(chat, owner, name)
                    if len(current) == 1 and current[0]["uid"] == uid:
                        telegram.mention(message, current[0]["name"], uid)
                        return True
            telegram.reply(message, "نمی‌دونم")
            return True
        return False
