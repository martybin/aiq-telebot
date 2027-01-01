import re
import sqlite3
import unicodedata
from contextlib import suppress

from .roster import ALL, PAIR, TAG_ACTION, explicit_mentions, rows_and_command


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
            CREATE TABLE IF NOT EXISTS group_aliases(
                chat INTEGER NOT NULL, alias TEXT NOT NULL, uid INTEGER NOT NULL,
                PRIMARY KEY(chat, alias, uid));
        """)
        self.migrate_aliases()

    def migrate_aliases(self):
        # Preserve conflicting bindings as ambiguous until the group redefines them.
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='aliases'").fetchone():
                self.db.execute("""
                    INSERT OR IGNORE INTO group_aliases(chat, alias, uid)
                    SELECT a.chat, a.alias, m.uid FROM aliases a JOIN members m
                    ON a.chat=m.chat AND a.target=CAST(m.uid AS TEXT)
                    WHERE a.chat<0 AND a.alias<>'' AND m.uid>0
                """)
                self.db.execute("DROP TABLE aliases")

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
        self.db.execute("DELETE FROM group_aliases WHERE chat=? AND uid=?", (chat, uid))

    def lookup(self, chat, name):
        key = normalize(name)
        if not key:
            return []
        if not name.startswith("@"):
            saved = self.db.execute("""
                SELECT m.* FROM group_aliases a JOIN members m
                ON a.chat=m.chat AND a.uid=m.uid
                WHERE a.chat=? AND a.alias=?
            """, (chat, key)).fetchall()
            if saved:
                return saved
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

    def register(self, telegram, chat, pairs):
        saved = {}
        failed = []
        checked = {}
        for name, value in pairs:
            alias = normalize(name)
            if not alias or len(name) > 64 or alias in saved:
                failed.append(name[:64])
                continue
            if value.startswith("@"):
                hits = self.lookup(chat, value)
                if len(hits) != 1:
                    failed.append(name)
                    continue
                uid = hits[0]["uid"]
            else:
                uid = int(value)
            if uid not in checked:
                checked[uid] = uid > 0 and self.verify(telegram, chat, uid)
            if not checked[uid] or (value.startswith("@") and not self.lookup(chat, value)):
                failed.append(name)
                continue
            saved[alias] = uid
        with self.db:
            self.db.executemany("DELETE FROM group_aliases WHERE chat=? AND alias=?",
                                [(chat, alias) for alias in saved])
            self.db.executemany("INSERT INTO group_aliases(chat, alias, uid) VALUES(?,?,?)",
                                [(chat, alias, uid) for alias, uid in saved.items()])
        return len(saved), failed

    def mention_list(self, telegram, message, chat):
        rows = self.db.execute("""
            SELECT DISTINCT m.uid FROM group_aliases a JOIN members m
            ON a.chat=m.chat AND a.uid=m.uid
            WHERE a.chat=? ORDER BY m.uid LIMIT 21
        """, (chat,)).fetchall()
        if not rows:
            telegram.reply(message, "هنوز کسی توی فهرست گروه ثبت نشده. بنویس «ایکیو لیست» و زیرش هر خط اسم و آیدی یک نفر رو بده.")
            return
        if len(rows) > 20:
            telegram.reply(message, "لیست بیش از ۲۰ نفره. برای تگ گروهی حداکثر ۲۰ نفر ثبت کن.")
            return
        people = []
        for row in rows:
            uid = self.verify(telegram, chat, row["uid"])
            if uid:
                name = self.db.execute("SELECT name FROM members WHERE chat=? AND uid=?",
                                       (chat, uid)).fetchone()["name"]
                people.append((name, uid))
        if people:
            telegram.mention_many(message, people)
        if len(people) < len(rows):
            telegram.reply(message, f"عضویت {len(rows) - len(people)} نفر تأیید نشد.")

    def recipient(self, telegram, chat, name):
        hits = self.lookup(chat, name) if len(name) <= 64 else []
        if len(hits) == 1:
            uid = hits[0]["uid"]
            if self.verify(telegram, chat, uid):
                # Refreshing Telegram membership may change an old username.
                current = self.lookup(chat, name)
                if len(current) == 1 and current[0]["uid"] == uid:
                    return current[0]["name"], uid
        return None

    def handle(self, telegram, message, question, directed, key, allow=None):
        chat, _, owner = key
        if not directed or chat >= 0:
            return False
        raw = question.translate(str.maketrans("يك", "یک")).strip(" ،!؟.")
        try:
            pairs, raw = rows_and_command(raw, message.get("reply_to_message", {}), owner)
        except ValueError as error:
            telegram.reply(message, str(error))
            return True
        if pairs and allow and not allow():
            telegram.reply(message, "کمی بعد دوباره امتحان کن.")
            return True
        if pairs:
            count, failed = self.register(telegram, chat, pairs)
            report = f"{count} اسم برای کل گروه ثبت شد."
            if failed:
                report += (" تأیید نشد: " + "، ".join(failed)
                           + ". روی پیام هر نفر ریپلای کن و بنویس «آیکیو صادق رو ثبت کن»."
                           + " برای جلوگیری از تگ اشتباه، این بار کسی رو تگ نکردم.")
            telegram.reply(message, report)
            if not raw or failed:
                return True
        reply = message.get("reply_to_message", {})
        explicit = explicit_mentions(raw, reply, owner)
        if not explicit and re.fullmatch(r"(?:(?:این|اینو|این شخص|ایشون|خودشو)(?: رو)? )?(?:تگ|منشن|صدا) کن", raw):
            person = reply.get("from", {})
            if (person.get("id") and not person.get("is_bot") and not reply.get("sender_chat")
                    and reply.get("chat", {}).get("id", chat) == chat and person.get("first_name")):
                explicit = [(person["first_name"], person["id"])]
        if explicit:
            if len(explicit) > 20:
                telegram.reply(message, "هر بار حداکثر ۲۰ نفر رو تگ می‌کنم.")
            elif not pairs and allow and not allow():
                telegram.reply(message, "کمی بعد دوباره امتحان کن.")
            elif len(explicit) == 1:
                telegram.mention(message, *explicit[0])
            else:
                telegram.mention_many(message, explicit)
            return True
        raw = re.sub(r"\s+با ?هم(?= (?:تگ|منشن|صدا))", "", raw)
        raw_tag = re.sub(r"^(?:لطفاً? |به |بگو |می‌شه |میشه |میتونی |می‌تونی |برام |یه بار )+", "", raw)
        tag = re.fullmatch(
            r"(.+?)(?:\s*(?:رو|را|و)?\s+(?:تگ\s*(?:کنی|کن|بزن)|منشن کنی?|صدا کنی?)(?:\s+.*)?"
            r"|\s+(?:بیاد|بیاید|بیا)(?:\s+.*)?)", raw_tag)
        if not tag:
            tag = re.fullmatch(r"(?:تگ کن|صدا کن|منشن کن)\s+(.+)", raw_tag)
        define = re.fullmatch(r"(.+?)(?:\s+(?:رو|را|و))?\s+(?:ثبت کن|ذخیره کن|تعریف کن|یعنی|=)\s*(.*)", raw)
        if not define and not tag:
            define = PAIR.fullmatch(raw) if ":" in raw or "@" in raw else None
        remove = re.fullmatch(r"(.+?)\s+(?:رو |را )?فراموش کن", raw)
        if remove:
            with self.db:
                self.db.execute("DELETE FROM group_aliases WHERE chat=? AND alias=?",
                                (chat, normalize(remove[1])))
            telegram.reply(message, "اسم دستی از فهرست گروه حذف شد.")
            return True
        if define:
            name, value = define.groups()
            reply = message.get("reply_to_message", {})
            person = reply.get("from", {})
            if (not value and not person.get("is_bot") and not reply.get("sender_chat")
                    and reply.get("chat", {}).get("id", chat) == chat):
                value = str(person.get("id", ""))
            if not re.fullmatch(r"@[a-zA-Z0-9_]{1,32}|[0-9۰-۹٠-٩]{1,16}", value):
                telegram.reply(message, "نمی‌دونم")
                return True
            count, _ = self.register(telegram, chat, [(name, value)])
            telegram.reply(message, "اسم رو برای کل گروه ذخیره کردم." if count else "نمی‌دونم")
            return True
        if tag:
            name = tag[1].strip()
            if name == "هم" and raw_tag.startswith("همرو "):
                name = "همرو"
            if name in ALL:
                if not pairs and allow and not allow():
                    telegram.reply(message, "کمی بعد دوباره امتحان کن.")
                    return True
                self.mention_list(telegram, message, chat)
                return True
            recipient = self.recipient(telegram, chat, name)
            if recipient:
                telegram.mention(message, *recipient)
                return True
            telegram.reply(message, "نمی‌دونم")
            return True
        if TAG_ACTION.search(raw):
            telegram.reply(message, "نمی‌دونم")
            return True
        return bool(pairs)
