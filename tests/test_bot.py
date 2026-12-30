import unittest
from unittest.mock import Mock, patch

from AIQ.__main__ import Albums
from AIQ.bot import Bot
from AIQ.config import Settings


def message(text="", photo=None, user=1, chat=-1, topic=3, mid=1):
    result = {"chat": {"id": chat}, "from": {"id": user},
              "message_id": mid, "message_thread_id": topic, "is_topic_message": topic is not None}
    if photo:
        result["photo"] = [{"file_id": photo, "width": 900, "height": 700},
                           {"file_id": "small", "width": 90, "height": 70}]
        result["caption"] = text
    else:
        result["text"] = text
    return result


class Routing(unittest.TestCase):
    def setUp(self):
        self.tg = Mock()
        self.tg.image.side_effect = lambda item, limit: item["file_id"].encode()
        self.tg.reply.return_value = [99]
        self.ai = Mock()
        self.ai.analyze.return_value = "answer"
        self.bot = Bot(Settings(), self.tg, self.ai)

    def send(self, *messages):
        self.bot.handle(messages)

    def test_caption(self):
        msg = message("آیکیو ترجمه کن", "a")
        self.send(msg)
        self.ai.analyze.assert_called_once_with("ترجمه کن", [b"a"], [])
        self.tg.reply.assert_called_once_with(msg, "answer")

    def test_reply(self):
        msg = message("آیکیو، debug")
        msg["reply_to_message"] = message("", "error", user=2)
        self.send(msg)
        self.ai.analyze.assert_called_once_with("debug", [b"error"], [])

    def test_activation(self):
        self.send(message("آیکیو"))
        self.send(message("", "a", user=2))
        self.send(message("", "b"))
        self.send(message("", "c"))
        self.ai.analyze.assert_called_once_with("", [b"b"], [])

    def test_ignore_unrelated(self):
        self.send(message("ChattyPatty", "old"))
        self.send(message("آیکیوها", "x"))
        self.send(message("hello", "a"))
        self.tg.image.assert_not_called()

    def test_album(self):
        albums = Albums()
        for idx, caption in enumerate(["", "آیکیو compare"]):
            albums.add(dict(message(caption, str(idx), mid=idx), media_group_id="g"), idx)
        self.assertEqual(list(albums.ready(1)), [])
        self.send(*next(albums.ready(2)))
        self.ai.analyze.assert_called_once_with("compare", [b"0", b"1"], [])

    def test_isolation(self):
        self.send(message("آیکیو read", "x"))
        for change in ({"user": 2}, {"chat": -2}, {"topic": 4}):
            self.send(message("آیکیو translate", **change))
            self.ai.analyze.assert_called_with("translate", [], [])
        self.send(message("آیکیو translate"))
        self.assertEqual(self.ai.analyze.call_count, 5)
        self.ai.analyze.assert_called_with("translate", [b"x"], [("read", "answer")])

    def test_failure(self):
        self.ai.analyze.side_effect = TimeoutError("secret")
        self.send(message("آیکیو", "x"))
        self.assertIn("failed", self.tg.reply.call_args.args[1])
        self.assertFalse(self.bot.sessions)

    def test_limits(self):
        self.bot.config = Settings(max_images=1, per_minute=1, daily_images=2)
        with patch("AIQ.bot.time.monotonic", return_value=0) as clock:
            self.send(message("آیکیو", "a"), message("", "b"))
            self.tg.image.assert_not_called()
            for stamp in (0, 5, 65, 130):
                clock.return_value = stamp
                self.send(message("آیکیو", "c"))
            self.assertEqual(self.ai.analyze.call_count, 2)
            clock.return_value = 800
            self.send(message("آیکیو translate"))
            self.ai.analyze.assert_called_with("translate", [], [])
            self.assertEqual(self.tg.image.call_count, 2)

    def test_disabled(self):
        self.bot.config = Settings(enabled=False)
        self.send(message("آیکیو", "x"))
        self.tg.image.assert_not_called()

    def test_reply_to_answer(self):
        self.send(message("آیکیو read", "x"))
        reply = {"message_id": 99}
        self.send(dict(message("translate", user=2), reply_to_message=reply))
        self.send(dict(message("translate"), reply_to_message=reply))
        self.assertEqual(self.ai.analyze.call_count, 2)
        self.ai.analyze.assert_called_with("translate", [b"x"], [("read", "answer")])

    def test_stale_activation_in_backlog(self):
        self.send(dict(message("آیکیو"), date=100))
        self.send(dict(message("", "x"), date=200))
        self.tg.image.assert_not_called()

    def test_wake_aliases(self):
        for name in ("ایکیو", "ايكيو", "ای کیو", "آيكيو", "آی کیو", "آی‌کیو", "آي كيو", "AIQ", "aiq", "AiQ"):
            with self.subTest(name=name):
                self.ai.reset_mock()
                self.send(message(name))
                self.send(message("", "a"))
                self.ai.analyze.assert_called_once_with("", [b"a"], [])
                self.send(message(f"{name}، چی نوشته؟", "b"))
                self.ai.analyze.assert_called_with("چی نوشته", [b"b"], [])
                self.bot.usage.clear()

    def test_alias_boundaries(self):
        for name in ("myaiq", "AIQ2", "آی کیوها", "آيكيوها"):
            self.send(message(name, "x"))
        self.tg.image.assert_not_called()

    def test_custom_wake_replaces_aliases(self):
        self.bot = Bot(Settings(wake="Hello"), self.tg, self.ai)
        self.send(message("AIQ", "a"))
        self.send(message("آیکیو", "b"))
        self.send(message("hello read", "c"))
        self.ai.analyze.assert_called_once_with("read", [b"c"], [])

    def test_group_chat(self):
        self.send(message("سلام بچه‌ها"))
        self.send(message("آیکیو، سلام!"))
        self.ai.analyze.assert_called_once_with("سلام", [], [])
        self.send(message("پیام عادی"))
        self.send(dict(message("بیشتر بگو", user=2), reply_to_message={"message_id": 99}))
        self.send(dict(message("بیشتر بگو"), reply_to_message={"message_id": 98}))
        self.assertEqual(self.ai.analyze.call_count, 1)
        self.send(dict(message("بیشتر بگو"), reply_to_message={"message_id": 99}))
        self.ai.analyze.assert_called_with("بیشتر بگو", [], [("سلام", "answer")])
        self.send(message("AIQ خلاصه کن"))
        self.ai.analyze.assert_called_with("خلاصه کن", [], [
            ("سلام", "answer"), ("بیشتر بگو", "answer")])
        self.send(message("", "unrelated"))
        self.tg.image.assert_not_called()

    def test_quote_starts_new_chat(self):
        self.send(message("AIQ read", "photo"))
        quoted = message("یک متن", user=2, mid=17)
        self.send(dict(message("ترجمه کن"), reply_to_message=quoted))
        self.ai.analyze.assert_called_once()
        self.send(dict(message("آی کیو ترجمه کن"), reply_to_message=quoted))
        prompt, images, history = self.ai.analyze.call_args.args
        self.assertIn("یک متن", prompt)
        self.assertIn("ترجمه کن", prompt)
        self.assertEqual((images, history), ([], []))

    def test_text_without_vision(self):
        self.bot.config = Settings(enabled=False)
        self.send(message("آيكيو سلام"))
        self.ai.analyze.assert_called_once_with("سلام", [], [])
        self.send(message("AIQ", "x"))
        self.tg.image.assert_not_called()

    def test_text_limits_and_history(self):
        self.bot.config = Settings(text_per_minute=1)
        with patch("AIQ.bot.time.monotonic") as clock:
            for index in range(6):
                clock.return_value = index * 61
                self.send(message(f"aiq {index}"))
                self.send(message("aiq blocked", chat=-2))
            self.assertEqual(self.ai.analyze.call_count, 6)
            self.assertEqual(self.ai.analyze.call_args.args[2],
                             [(str(i), "answer") for i in range(1, 5)])
            self.assertFalse(self.bot.usage)
            self.send(message("AIQ", "a"))
            self.tg.image.assert_called_once()

    def test_chat_failure_keeps_successful_history(self):
        self.send(message("AIQ hello"))
        self.ai.analyze.side_effect = TimeoutError("secret")
        self.send(message("AIQ error"))
        self.assertNotIn("secret", self.tg.reply.call_args.args[1])
        self.ai.analyze.side_effect = None
        self.send(message("AIQ again"))
        self.ai.analyze.assert_called_with("again", [], [("hello", "answer")])

    def test_group_reply_outside_forum(self):
        self.send(message("AIQ explain", topic=None))
        self.send(dict(message("why", topic=None), message_thread_id=1,
                       reply_to_message={"message_id": 99}))
        self.ai.analyze.assert_called_with("why", [], [("explain", "answer")])

    def voice(self, **fields):
        self.tg.download.return_value = b"OggS123OpusHead"
        self.ai.transcribe.return_value = "سلام"
        return dict(message(), voice=dict(file_id="v", duration=12, **fields))

    def test_voice_activation(self):
        voice = self.voice()
        self.send(voice)
        self.send(message("ایکیو"))
        self.send(dict(voice, **{"from": {"id": 2}}))
        self.send(dict(voice, date=61))
        self.tg.download.assert_not_called()
        self.send(message("ایکیو"))
        self.send(voice)
        self.send(voice)
        self.ai.transcribe.assert_called_once_with(b"OggS123OpusHead")
        self.ai.analyze.assert_called_once_with("سلام", [], [])
        self.send(message("AIQ ادامه"))
        self.ai.analyze.assert_called_with("ادامه", [], [("سلام", "answer")])

    def test_quote_voice(self):
        reply = self.voice()
        self.send(dict(message("خلاصه کن"), reply_to_message=reply))
        self.tg.download.assert_not_called()
        self.send(dict(message("آیکیو خلاصه کن"), reply_to_message=reply))
        prompt = self.ai.analyze.call_args.args[0]
        self.assertIn("سلام", prompt)
        self.assertIn("خلاصه کن", prompt)

    def test_voice_limits(self):
        voice = self.voice()
        for change in ({"duration": 181}, {"file_size": 6000000}):
            self.send(dict(message("AIQ"), reply_to_message=dict(voice, voice=change)))
        self.bot.config = Settings(voice=False)
        self.send(dict(message("AIQ"), reply_to_message=voice))
        self.tg.download.assert_not_called()

    def test_voice_errors(self):
        request = dict(message("AIQ"), reply_to_message=self.voice())
        self.tg.download.return_value = b"bad"
        self.send(request)
        self.ai.transcribe.assert_not_called()
        self.tg.download.return_value = b"OggS123OpusHead"
        self.ai.transcribe.side_effect = TimeoutError("secret")
        self.send(request)
        self.assertNotIn("secret", self.tg.reply.call_args.args[1])
        self.ai.analyze.assert_not_called()
