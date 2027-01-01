import json
import unittest
from unittest.mock import Mock, patch

from AIQ.bot import Bot
from AIQ.config import Settings
from AIQ.speech import synthesize
from AIQ.telegram import Telegram
from tests.test_bot import message


class Speech(unittest.TestCase):
    def setUp(self):
        self.api = Mock()
        self.ai = Mock()
        self.bot = Bot(Settings(), self.api, self.ai)

    @patch("AIQ.bot.synthesize", return_value=b"audio")
    def test_direct_message(self, render):
        friend = {"id": 30, "first_name": "صادق"}
        self.api.call.return_value = {"status": "member", "user": friend}
        self.bot.handle([dict(message("سلام"), **{"from": friend})])
        cmd = message("ایکیو به صادق ویس بده بگو جلسه ساعت پنجه")
        self.bot.handle([cmd])
        render.assert_called_once_with("جلسه ساعت پنجه")
        self.api.send_voice.assert_called_once_with(cmd, b"audio", ("صادق", 30))
        self.ai.analyze.assert_not_called()
        self.bot.handle([message("آیکیو ویس بده به صادق بگو سلام")])
        render.assert_called_with("سلام")
        self.assertEqual(self.api.send_voice.call_args.args[2], ("صادق", 30))

    @patch("AIQ.bot.synthesize")
    def test_unknown_and_undirected(self, render):
        self.bot.handle([message("به صادق ویس بده بگو سلام")])
        self.api.reply.assert_not_called()
        self.bot.handle([message("ایکیو به صادق ویس بده بگو سلام")])
        self.assertEqual(self.api.reply.call_args.args[1], "نمی‌دونم")
        render.assert_not_called()
        self.ai.analyze.assert_not_called()

    @patch("AIQ.bot.synthesize", return_value=b"audio")
    def test_spoken_answer(self, render):
        self.ai.analyze.return_value = "جواب کوتاه"
        cmd = message("آیکیو با ویس جواب بده چرا آسمون آبیه؟")
        self.bot.handle([cmd])
        render.assert_called_once_with("جواب کوتاه")
        self.api.send_voice.assert_called_once_with(cmd, b"audio", None)

    @patch("AIQ.bot.synthesize", side_effect=TimeoutError("secret"))
    def test_failures(self, render):
        self.bot.handle([message("AIQ ویس بده بگو سلام")])
        self.assertNotIn("secret", self.api.reply.call_args.args[1])
        self.bot.handle([message("AIQ ویس بده بگو " + "س" * 801)])
        render.assert_called_once()
        self.api.send_voice.assert_not_called()

    @patch("AIQ.telegram.requests.post")
    def test_topic_upload(self, post):
        post.return_value.__enter__.return_value.json.return_value = {"result": {"message_id": 9}}
        self.assertEqual(Telegram("mock").send_voice(message(), b"ogg", ("😀رضا", 23)), 9)
        args = post.call_args
        self.assertTrue(args.args[0].endswith("/sendVoice"))
        self.assertEqual(args.kwargs["files"]["voice"][2], "audio/ogg")
        data = args.kwargs["data"]
        self.assertEqual(data["message_thread_id"], 3)
        entity = json.loads(data["caption_entities"])[0]
        self.assertEqual(entity["length"], 5)
        self.assertEqual(entity["url"], "tg://user?id=23")

    def test_persian_opus(self):
        audio = synthesize("سلام، جلسه ساعت پنج شروع می‌شه.")
        self.assertTrue(audio.startswith(b"OggS"))
        self.assertIn(b"OpusHead", audio[:256])
        self.assertGreater(len(audio), 2000)
