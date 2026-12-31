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
        self.users = {}
        self.api = Mock()
        self.api.reply.return_value = [80]
        self.bot = Bot(Settings(), self.api, Mock())
        self.api.call.side_effect = lambda method, chat_id, user_id: {
            "status": "member", "user": self.users.get(user_id, person(user_id, "صادق"))}

    def see(self, user, chat=-1):
        self.users[user["id"]] = user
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
        self.assertEqual("نمی‌دونم", self.api.reply.call_args.args[1])
        self.api.mention.assert_not_called()
        self.bot.handle([message("آیکیو صادق یعنی ۳")])
        self.bot.handle([message("AIQ صادق تگ کن")])
        self.assertEqual(self.api.mention.call_args.args[2], 3)

    def test_manual_persistence(self):
        with TemporaryDirectory() as folder:
            path = folder + "/members.sqlite"
            self.bot.members = Members(path)
            self.bot.handle([message("ایکیو صادق رو تگ کن")])
            self.see(person(7, "John", "MyFriend"))
            self.bot.handle([message("ایکیو صادق یعنی @MyFriend")])
            self.bot.members.db.close()
            self.bot.members = Members(path)
            self.bot.handle([message("ایکیو صادق رو تگ کن", chat=-2)])
            self.api.mention.assert_not_called()
            self.bot.handle([message("ایکیو صادق رو تگ کن", user=5, topic=7)])
            self.assertEqual(self.api.mention.call_args.args[2], 7)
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
        self.assertEqual(self.bot.members.lookup(-1, "صادق"), [])

    @patch("AIQ.telegram.requests.post")
    def test_utf16(self, post):
        Telegram("mock").mention(message(), "😀Ali", 12)
        entity = post.call_args.kwargs["json"]["entities"][0]
        self.assertEqual(entity["length"], 5)
        self.assertEqual(entity["url"], "tg://user?id=12")

    def test_natural_request_is_local(self):
        self.see(person(23, "صادق رضایی"))
        for text in ("ایکیو صادق بیاد", "آیکیو لطفا صادق رو تگ کن بیاد", "AIQ صادق بیا", "ایکیو بگو صادق بیاد", "آیکیو تگ کن صادق"):
            self.bot.handle([message(text)])
            self.assertEqual(self.api.mention.call_args.args[1:], ("صادق رضایی", 23))
        self.assertEqual(self.api.mention.call_count, 5)
        self.bot.provider.analyze.assert_not_called()

    def test_no_guesses(self):
        self.see(person(2, "Alireza", "alireza"))
        for text in ("آیکیو صادق بیاد", "آیکیو ali رو تگ کن", "ایکیو صادق یعنی @fake",
                     "ایکیو رضا رو صدا کن"):
            self.bot.handle([message(text)])
            self.assertEqual(self.api.reply.call_args.args[1], "نمی‌دونم")
        self.api.call.assert_not_called()
        self.api.mention.assert_not_called()
        self.bot.provider.analyze.assert_not_called()

    def test_unavailable_or_renamed(self):
        self.see(person(2, "صادق"))
        self.api.call.side_effect = TimeoutError()
        self.bot.handle([message("ایکیو صادق بیاد")])
        self.assertEqual(self.api.reply.call_args.args[1], "نمی‌دونم")
        self.api.call.side_effect = None
        self.api.call.return_value = {"status": "member", "user": person(2, "مهدی")}
        self.bot.handle([message("ایکیو صادق بیاد")])
        self.api.mention.assert_not_called()
        self.assertEqual(self.api.reply.call_args.args[1], "نمی‌دونم")

    def test_no_freeform_handle(self):
        with self.assertRaises(ValueError):
            Telegram("mock").mention(message(), "صادق", "@fake")

    def test_generated_handles_cannot_ping(self):
        api = Telegram("mock")
        api.call = Mock(return_value={"message_id": 42})
        api.reply(message(), "@guessed")
        self.assertNotIn("@", api.call.call_args.kwargs["text"])

    def test_roster_and_tag_all(self):
        self.see(person(2, "😀Sam", "sam_example"))
        self.see(person(3, "Other", "john"))
        self.see(person(4, "Not on list"))
        self.bot.handle([message("ایکیو لیست بچه‌ها:\nصادق: @sam_example\nامین - ۳\nصدرا = ۲")])
        self.assertIn("3 اسم", self.api.reply.call_args.args[1])
        self.bot.handle([message("ایکیو صادق رو تگ کن")])
        self.assertEqual(self.api.mention.call_args.args[2], 2)
        for request in ("همرو تگ کن", "همه رو باهم تگ کن", "بچه‌ها رو منشن کن"):
            self.bot.handle([message("آیکیو " + request)])
            self.assertEqual(self.api.mention_many.call_args.args[1], [("😀Sam", 2), ("Other", 3)])
        self.bot.provider.analyze.assert_not_called()

    def test_shared_group_and_failure(self):
        self.bot.handle([message("AIQ\nرضا: ۷\nصادق: @unseen\nهمه رو تگ کن")])
        self.assertIn("تأیید نشد", self.api.reply.call_args.args[1])
        self.bot.handle([message("AIQ همرو تگ کن", chat=-7)])
        self.api.mention_many.assert_not_called()
        self.bot.handle([message("AIQ همرو تگ کن", user=5)])
        self.assertEqual(self.api.mention_many.call_args.args[1], [("صادق", 7)])

    def test_reply_to_list(self):
        source = message("سارا: ۲\nعلی: ۳")
        self.bot.handle([source])
        self.api.call.assert_not_called()
        self.bot.handle([dict(message("آیکیو همرو تگ کن"), reply_to_message=source)])
        self.assertEqual(len(self.api.mention_many.call_args.args[1]), 2)
        self.bot.provider.analyze.assert_not_called()

    def test_combined_one(self):
        self.bot.handle([message("ایکیو این لیست رو ثبت کن\nرضا ۷\nعلی ۸\nرضا رو تگ کن")])
        self.assertEqual(self.api.mention.call_args.args[2], 7)
        self.api.mention_many.assert_not_called()

    def test_group_offsets(self):
        api = Telegram("mock")
        api.call = Mock()
        api.mention_many(message(), [("😀Ali", 2), ("علی", 3)])
        api.call.assert_called_once()
        params = api.call.call_args.kwargs
        self.assertEqual([e["offset"] for e in params["entities"]], [0, 8])
        self.assertEqual(params["entities"][1]["url"], "tg://user?id=3")

    def test_list_limit_and_departure(self):
        self.bot.handle([message("ایکیو لیست\n" + "\n".join(f"عضو{i}: {i}" for i in range(1, 22)))])
        self.api.call.assert_not_called()
        self.bot.handle([message("ایکیو لیست\nرضا ۲\nعلی ۳")])
        self.api.call.side_effect = None
        self.api.call.return_value = {"status": "left"}
        self.bot.handle([message("ایکیو همرو تگ کن")])
        self.api.mention_many.assert_not_called()

    def test_legacy_rosters_merge_on_first_open(self):
        with TemporaryDirectory() as folder:
            path = folder + "/legacy.db"
            old = Members(path)
            with old.db:
                old.db.execute("DROP TABLE group_aliases")
                old.db.execute("CREATE TABLE aliases(chat INTEGER, owner INTEGER, alias TEXT, target TEXT)")
                old.db.executemany("INSERT INTO members VALUES(?,?,?,?)",
                                   [(-1, 7, "", "John"), (-1, 8, "", "James"), (-2, 9, "", "Jack")])
                old.db.executemany("INSERT INTO aliases VALUES(?,?,?,?)", [
                    (-1, 1, "صادق", "7"), (-1, 2, "صادق", "7"), (-1, 2, "سارا", "8"),
                    (-1, 1, "دوست", "7"), (-1, 2, "دوست", "8"), (-2, 2, "دوست", "9"),
                    (-1, 1, "جعلی", "@fake"), (-1, 2, "غایب", "9")])
            old.db.close()
            for _ in range(2):
                self.bot.members = Members(path)
                lookup = self.bot.members.lookup
                self.assertEqual([row["uid"] for row in lookup(-1, "صادق")], [7])
                self.assertEqual([row["uid"] for row in lookup(-2, "دوست")], [9])
                self.assertEqual(lookup(-1, "جعلی"), [])
                self.assertEqual(lookup(-1, "غایب"), [])
                self.bot.handle([message("ایکیو دوست رو تگ کن", user=5)])
                self.api.mention.assert_not_called()
                self.assertEqual(self.api.reply.call_args.args[1], "نمی‌دونم")
                self.bot.handle([message("ایکیو همرو تگ کن", user=5)])
                self.assertEqual([uid for _, uid in self.api.mention_many.call_args.args[1]], [7, 8])
                self.bot.members.db.close()
            self.bot.members = Members(path)
            self.bot.handle([message("ایکیو دوست یعنی ۸", user=5)])
            self.bot.handle([message("ایکیو دوست رو تگ کن", user=2)])
            self.assertEqual(self.api.mention.call_args.args[2], 8)
            self.bot.members.db.close()

    def test_shared_edit_forget_and_departure(self):
        self.bot.handle([message("ایکیو لیست\nصادق: ۷\nسارا: ۸")])
        self.bot.handle([message("ایکیو صادق یعنی ۹", user=5)])
        self.bot.handle([message("ایکیو صادق رو تگ کن", user=6)])
        self.assertEqual(self.api.mention.call_args.args[2], 9)
        self.bot.handle([message("ایکیو سارا رو فراموش کن", user=4)])
        self.bot.handle([dict(message(), left_chat_member=person(5, "Author"))])
        self.bot.handle([message("ایکیو همرو تگ کن", user=2)])
        self.assertEqual([uid for _, uid in self.api.mention_many.call_args.args[1]], [9])
        self.bot.handle([dict(message(), left_chat_member=person(9, "Target"))])
        self.bot.handle([message("ایکیو همرو تگ کن", user=2)])
        self.api.mention_many.assert_called_once()

    def test_direct_handles_not_in_directory(self):
        for command in ("AIQ تگ کن @SomeFriend", "ایکیو میتونی @SomeFriend رو تگ کنی؟",
                        "آیکیو این آیدی رو منشن کن @SomeFriend"):
            self.bot.handle([message(command)])
            self.assertEqual(self.api.mention.call_args.args[1:], ("@SomeFriend", None))
        self.assertEqual(self.api.mention.call_count, 3)
        self.api.call.assert_not_called()
        self.bot.provider.analyze.assert_not_called()

    def test_direct_numeric(self):
        self.bot.handle([message("ایکیو آیدی ۱۲۳۴۵۶ رو تگ کن")])
        self.assertEqual(self.api.mention.call_args.args[1:], ("۱۲۳۴۵۶", 123456))
        self.bot.provider.analyze.assert_not_called()

    def test_direct_multiple(self):
        self.bot.handle([message("ایکیو @Alice و @ALICE و ۴۲ رو باهم تگ کن")])
        self.assertEqual(self.api.mention_many.call_args.args[1], [("@Alice", None), ("۴۲", 42)])
        self.bot.provider.analyze.assert_not_called()

    def test_handle_entity(self):
        api = Telegram("mock")
        api.call = Mock()
        api.mention_many(message(), [("@Ali_13", None), ("رضا", 32)])
        sent = api.call.call_args.kwargs
        self.assertEqual(sent["entities"][0], {"type": "mention", "offset": 0, "length": 7})
        self.assertEqual(sent["entities"][1]["offset"], 10)
        self.assertEqual(sent["entities"][1]["url"], "tg://user?id=32")

    def test_reply_to_author_or_own_addresses(self):
        sender = dict(message("سلام"), **{"from": person(24, "رضا")})
        self.bot.handle([dict(message("ایکیو اینو تگ کن"), reply_to_message=sender)])
        self.api.mention.assert_called_once()
        self.assertEqual(self.api.mention.call_args.args[1:], ("رضا", 24))
        self.bot.handle([dict(message("AIQ همرو تگ کن"), reply_to_message=message("@Alice\n۲۴"))])
        self.assertEqual(self.api.mention_many.call_args.args[1], [("@Alice", None), ("۲۴", 24)])
        self.bot.provider.analyze.assert_not_called()

    def test_tag_links_and_ordinary_questions(self):
        self.bot.handle([message("ایکیو https://t.me/MyFriend رو تگ کن")])
        self.assertEqual(self.api.mention.call_args.args[1:], ("@MyFriend", None))
        self.bot.provider.analyze.return_value = "جواب"
        self.bot.handle([message("آیکیو تگ HTML در نسخه ۵ چیه")])
        self.bot.provider.analyze.assert_called_once()
        self.api.mention.assert_called_once()
