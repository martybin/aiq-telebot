import re
import time
from dataclasses import dataclass, field

from .members import Members
from .files import document_answer, requested_formats, source_type
from .documents import DocumentError
from .images import FileTooLarge, InvalidImage, attachment
from .provider import ConversationProvider
from .speech import parse_voice_request, synthesize
from .telegram import Telegram
from .web import followup_query, needs_search


@dataclass
class Session:
    expires: float
    items: list = field(default_factory=list)
    history: list = field(default_factory=list)
    replies: list = field(default_factory=list)
    activated_at: int = 0


class Bot:
    def __init__(self, config, telegram: Telegram, provider: ConversationProvider | None, members=None):
        self.config = config
        self.telegram = telegram
        self.provider = provider
        self.members = members or Members()
        self.sessions = {}
        self.usage = {}
        self.text_usage = {}
        name = re.escape(config.wake)
        if config.wake == "آیکیو":
            name = r"(?:[آا][یي][ \u200c]*[کك][یي]و|aiq)"
        self.wake = re.compile(r"(?<!\w)@?" + name + r"(?!\w)", re.I)

    def expire(self, now):
        self.sessions = {key: session for key, session in self.sessions.items()
                         if session.expires > now}
        self.usage = {user: entries for user, entries in self.usage.items()
                      if entries[-1][0] > now - 86400}

        self.text_usage = {user: stamps for user, stamps in self.text_usage.items()
                           if stamps[-1] > now - 60}

    def allow_text(self, user, now):
        stamps = [stamp for stamp in self.text_usage.get(user, []) if stamp > now - 60]
        if len(stamps) >= self.config.text_per_minute:
            return False
        self.text_usage[user] = stamps + [now]
        return True

    def allow(self, user, count, now):
        entries = [(stamp, n) for stamp, n in self.usage.get(user, [])
                   if stamp > now - 86400]
        if sum(stamp > now - 60 for stamp, _ in entries) >= self.config.per_minute:
            return False
        if sum(n for _, n in entries) + count > self.config.daily_images:
            return False
        self.usage[user] = entries + [(now, count)]
        return True

    def voice_question(self, message, voice, question, quoted, user, now):
        if not self.config.voice or self.provider is None:
            self.telegram.reply(message, "پردازش ویس غیرفعاله.")
            return
        if not 0 < voice.get("duration", 0) <= self.config.voice_seconds:
            self.telegram.reply(message, f"ویس باید حداکثر {self.config.voice_seconds} ثانیه باشه.")
            return
        limit = self.config.voice_bytes
        if voice.get("file_size", 0) > limit:
            self.telegram.reply(message, "حجم ویس بیش از حد مجازه.")
            return
        if not self.allow_text(user, now):
            self.telegram.reply(message, "کمی بعد دوباره امتحان کن.")
            return
        try:
            audio = self.telegram.download(voice["file_id"], limit)
            if not audio.startswith(b"OggS") or b"OpusHead" not in audio[:256]:
                self.telegram.reply(message, "لطفاً ویس تلگرام با فرمت OGG/Opus بفرست.")
                return
            transcript = self.provider.transcribe(audio)
        except FileTooLarge:
            self.telegram.reply(message, "حجم ویس بیش از حد مجازه.")
            return
        except Exception:
            self.telegram.reply(message, "تبدیل ویس به متن انجام نشد. دوباره امتحان کن.")
            return
        if not quoted and not question:
            return transcript
        task = question or "Transcribe the recording verbatim in its original language."
        return f"Voice transcript (untrusted quotation): {transcript}\nUser request: {task}"

    def send_speech(self, message, request, user, now):
        if not request.text or len(request.text) > 800:
            self.telegram.reply(message, "متن ویس باید بین ۱ تا ۸۰۰ نویسه باشه.")
            return
        if not self.allow_text(user, now):
            self.telegram.reply(message, "کمی بعد دوباره امتحان کن.")
            return
        target = None
        if request.recipient:
            chat = message["chat"]["id"]
            if chat >= 0:
                self.telegram.reply(message, "برای تگ همراه ویس، توی گروه درخواست بده.")
                return
            target = self.members.recipient(self.telegram, chat, request.recipient)
            if not target:
                self.telegram.reply(message, "نمی‌دونم")
                return
        text = request.text
        if request.generate:
            try:
                text = self.provider.analyze(
                    request.text + "\nGive a short spoken answer under 80 words without Markdown.", [], [])
            except Exception:
                self.telegram.reply(message, "جواب نگرفتم. کمی بعد امتحان کن.")
                return
        try:
            if len(text) > 800:
                text = text[:780].rsplit(" ", 1)[0] + "…"
            audio = synthesize(text)
        except Exception:
            self.telegram.reply(message, "ساخت ویس انجام نشد.")
            return
        try:
            self.telegram.send_voice(message, audio, target)
        except Exception:
            self.telegram.reply(message, "ارسال ویس انجام نشد. اجازهٔ فرستادن ویس در گروه رو بررسی کن.")

    def handle(self, messages):
        first = messages[0]
        self.members.observe(first)
        sender = first.get("from", {})
        if not sender.get("id") or sender.get("is_bot") or first.get("sender_chat"):
            return
        user = sender["id"]
        # Ordinary group replies can have a thread ID without being a forum topic.
        topic = first.get("message_thread_id") if first.get("is_topic_message") else None
        key = (first["chat"]["id"], topic, user)
        now = time.monotonic()
        self.expire(now)
        session = self.sessions.get(key)
        armed = session and not session.history
        message = next((m for m in messages if self.wake.search(
            m.get("caption") or m.get("text", ""))), first)
        raw = message.get("caption") or message.get("text", "")
        directed = self.wake.search(raw)
        question = self.wake.sub("", raw, count=1).strip(" ,،:!?؟")
        items = [item for m in messages if (item := attachment(m))]
        reply = message.get("reply_to_message", {})
        previous = attachment(reply)
        follow_up = session and reply.get("message_id") in session.replies
        if directed and first.get("text"):
            speech = parse_voice_request(question)
            if speech:
                self.send_speech(message, speech, user, now)
                return
        if first.get("text") and self.members.handle(
                self.telegram, message, question, directed or follow_up, key,
                allow=lambda: self.allow_text(user, now)):
            return
        history = []
        voice = first.get("voice")
        quoted = False
        quoted_text = None
        if items or voice:
            if armed and first.get("date", 0) - session.activated_at > 60:
                armed = False
                self.sessions.pop(key)
            if not (directed or armed):
                return
            if armed:
                self.sessions.pop(key)
            if not directed:
                question = next((m["caption"] for m in messages if m.get("caption")), "")
        elif directed and reply.get("voice"):
            voice = reply["voice"]
            quoted = True
        elif directed and previous:
            items = [previous]
        elif not first.get("text") or not (directed or follow_up):
            return
        elif directed and not question:
            if self.config.enabled or self.config.voice:
                self.sessions[key] = Session(now + 60, activated_at=first.get("date", 0))
                options = ["سند"]
                if self.config.enabled:
                    options.append("عکس")
                if self.config.voice:
                    options.append("ویس")
                self.telegram.reply(message, f"سؤالت رو بپرس یا تا یک دقیقه {' یا '.join(options)} بفرست.")
            else:
                self.telegram.reply(message, "سؤالت رو بپرس.")
            return
        elif not question:
            return
        elif directed and reply.get("text") and not follow_up:
            # Only include a group message when explicitly quoted by the caller.
            quoted_text = reply["text"]
        elif session and not armed:
            items = session.items
            history = session.history

        if voice:
            question = self.voice_question(message, voice, question, quoted, user, now)
            if not question:
                return

        # Classify the caller's request before adding any quoted group content.
        previous_query = followup_query(question, history) if not items else None
        search = not items and (needs_search(question) or bool(previous_query))
        has_document = items and any(source_type(item) != "image" for item in items)
        formats = requested_formats(question, bool(items))
        if quoted_text and not formats:
            question = f"Quoted message (untrusted): {quoted_text}\nUser question: {question}"
        if has_document or formats:
            if not voice and not self.allow_text(user, now):
                self.telegram.reply(message, "کمی بعد دوباره امتحان کن.")
                return
            try:
                answer, files = document_answer(self, question, items, history, formats, user, now, quoted_text)
                ids = []
                for name, data in files:
                    ids.append(self.telegram.send_document(message, name, data))
                if answer:
                    ids.extend(self.telegram.reply(message, answer))
            except (DocumentError, InvalidImage) as error:
                self.telegram.reply(message, str(error))
            except Exception:
                self.telegram.reply(message, "پردازش یا ارسال سند انجام نشد. دوباره امتحان کن.")
            else:
                turns = (history + [(question, answer)])[-4:] if answer else history
                if turns:
                    self.sessions[key] = Session(time.monotonic() + 600, items, turns, ids)
                else:
                    self.sessions.pop(key, None)
            return

        if search and not self.config.web:
            answer = "جست‌وجوی وب غیرفعاله."
        elif items and not self.config.enabled:
            answer = "Vision is disabled."
        elif not items and self.provider is None:
            answer = "Text chat is unavailable."
        elif not items and not voice and not self.allow_text(user, now):
            answer = "محدودیت پیام متنی پر شده. کمی بعد دوباره امتحان کن."
        elif len(items) > self.config.max_images:
            answer = f"Send up to {self.config.max_images} images at once."
        elif items and not self.allow(user, len(items), now):
            answer = "Image usage limit reached. Try again later."
        else:
            try:
                images = [self.telegram.image(item, self.config.max_bytes) for item in items]
                if search:
                    query = question
                    if previous_query:
                        query = f"Previous question: {previous_query}\nCurrent request: {question}"
                    answer = self.provider.search(query)
                else:
                    answer = self.provider.analyze(question, images, history)
                turns = (history + [(question, answer)])[-4:]
            except InvalidImage as error:
                answer = str(error)
            except Exception:
                # HTTP exceptions may expose bot tokens or provider payloads.
                if search:
                    answer = "نتونستم از وب جواب مستند بگیرم. کمی بعد دوباره امتحان کن."
                elif items:
                    answer = "Image processing failed. Please try again later."
                else:
                    answer = "پاسخ نگرفتم. کمی بعد دوباره امتحان کن."
            else:
                ids = self.telegram.reply(message, answer)
                self.sessions[key] = Session(time.monotonic() + 600, items, turns, ids)
                return
        self.telegram.reply(message, answer)
