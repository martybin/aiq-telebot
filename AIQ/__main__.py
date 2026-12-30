import logging
import os
import time

from .bot import Bot
from .members import Members
from .config import Settings
from .provider import ChatCompletions
from .telegram import Telegram


class Albums:
    def __init__(self):
        self.pending = {}

    def add(self, message, now):
        group = message.get("media_group_id")
        key = (message["chat"]["id"], message.get("message_thread_id"),
               message.get("from", {}).get("id"), group or message["message_id"])
        batch, _ = self.pending.get(key, ([], now))
        batch.append(message)
        self.pending[key] = (batch, now + 1 if group else now)

    def ready(self, now):
        for key, (batch, deadline) in list(self.pending.items()):
            if deadline <= now:
                del self.pending[key]
                yield sorted(batch, key=lambda message: message["message_id"])


def main():
    config = Settings.load()
    telegram = Telegram(os.environ["TELEGRAM_BOT_TOKEN"])
    provider = None
    text_model = os.getenv("TEXT_MODEL", "").strip()
    if config.enabled or text_model:
        provider = ChatCompletions(
            os.getenv("AI_BASE_URL", "https://api.openai.com/v1"),
            os.environ["AI_API_KEY"], os.environ["VISION_MODEL"] if config.enabled else "",
            text_model)
    bot = Bot(config, telegram, provider, Members(os.getenv("AIQ_MEMBERS_DB", "members.sqlite")))
    albums = Albums()
    offset = 0
    while True:
        try:
            updates = telegram.call("getUpdates", offset=offset,
                                    allowed_updates=["message"],
                                    timeout=1 if albums.pending else 25)
        except Exception:
            logging.warning("Telegram polling failed. Retrying in five seconds.")
            time.sleep(5)
            updates = []
        now = time.monotonic()
        bot.expire(now)
        for update in updates:
            offset = update["update_id"] + 1
            if "message" in update:
                albums.add(update["message"], now)
        for batch in albums.ready(now):
            try:
                bot.handle(batch)
            except Exception:
                logging.warning("Telegram message failed.")


if __name__ == "__main__":
    main()
