import unittest
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from AIQ.bot import Bot
from AIQ.config import Settings
from AIQ.members import Members
from AIQ.telegram import Telegram
from tests.test_bot import message


def person(uid, name, username=""):
    return {"id": uid, "first_name": name, "username": username}


class Mentions(unittest.TestCase):
    def setUp(self):
        self.api = Mock()
        self.api.reply.return_value = [80]
        self.bot = Bot(Settings(), self.api, Mock())
        self.api.call.side_effect = lambda method, chat_id, user_id: {
            "status": "member", "user": person(user_id, "صادق")}

    def see(self, user, chat=-1):
        self.bot.handle([dict(message("hello", chat=chat), **{"from": user})])

    def test_priority_and_group(self):
        self.see(person(2, "صادق", "ali"))
        self.see(person(3, "Other", "Sadegh_1"))
        self.see(person(4, "صادق", "sadegh"), -4)
        self.bot.handle([message("ایکیو صادقو تگ کن بیاد")])
        self.assertEqual(self.api.mention.call_args.args[1:], ("صادق", 2))
        self.bot.handle([message("ایکیو sadegh رو تگ کن")])
        self.assertEqual(self.api.mention.call_args.args[2], 3)
        self.bot.provider.analyze.assert_not_called()

    def test_collision_then_numeric(self):
        self.see(person(2, "صادق"))
        self.see(person(3, "صادق دوم"))
        self.bot.handle([message("آیکیو صادق رو تگ کن")])
        self.assertIn("چند نفر", self.api.reply.call_args.args[1])
        self.api.mention.assert_not_called()
        self.bot.handle([dict(message("۳"), reply_to_message={"message_id": 80})])
        self.bot.handle([message("AIQ صادق تگ کن")])
        self.assertEqual(self.api.mention.call_args.args[2], 3)

    def test_manual_persistence(self):
        with TemporaryDirectory() as folder:
            path = folder + "/members.sqlite"
            self.bot.members = Members(path)
            self.bot.handle([message("ایکیو صادق رو تگ کن")])
            self.bot.handle([dict(message("@MyFriend"), reply_to_message={"message_id": 80})])
            self.bot.members.db.close()
            self.bot.members = Members(path)
            for changes in ({"chat": -2}, {"user": 5}):
                self.bot.handle([message("ایکیو صادق رو تگ کن", **changes)])
            self.api.mention.assert_not_called()
            self.bot.handle([message("ایکیو صادق رو تگ کن")])
            self.assertEqual(self.api.mention.call_args.args[2], "@myfriend")
            self.bot.members.db.close()

    def test_save_by_reply_and_departure(self):
        target = dict(message(), **{"from": person(32, "John")})
        self.bot.handle([dict(message("آیکیو صادق رو ثبت کن"), reply_to_message=target)])
        self.bot.handle([message("آیکیو صادق رو تگ کن")])
        self.assertEqual(self.api.mention.call_args.args[2], 32)
        self.api.call.side_effect = None
        self.api.call.return_value = {"status": "left"}
        self.bot.handle([message("آیکیو صادق رو تگ کن")])
        self.api.mention.assert_called_once()
        self.assertEqual(self.bot.members.lookup(-1, 1, "صادق"), [])

    @patch("AIQ.telegram.requests.post")
    def test_utf16(self, post):
        Telegram("mock").mention(message(), "😀Ali", 12)
        entity = post.call_args.kwargs["json"]["entities"][0]
        self.assertEqual(entity["length"], 5)
        self.assertEqual(entity["url"], "tg://user?id=12")
