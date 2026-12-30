import re
import sqlite3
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
