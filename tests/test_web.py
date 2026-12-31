import unittest
from datetime import date
from unittest.mock import Mock, patch

from AIQ.bot import Bot
from AIQ.config import Settings
from AIQ.provider import ChatCompletions
from AIQ.web import SearchError, format_result, needs_search
from tests.test_bot import message


URL = "https://example.org/article"
TODAY = date(2026, 5, 20)


def response(body, urls=(URL,)):
    annotations = [{"type": "url_citation", "url": u} for u in urls]
    return {"status": "completed", "output": [
        {"type": "web_search_call"},
        {"type": "message", "content": [
            {"type": "output_text", "text": body, "annotations": annotations}]}]}


class Sources(unittest.TestCase):
    @patch("AIQ.provider.search_date", return_value=TODAY)
    @patch("AIQ.provider.requests.post")
    def test_realistic_response(self, post, clock):
        payload = response(f"خبر [[7]]({URL}) و توضیح [[7]]({URL})\nDATE 2026-05-19 {URL}")
        post.return_value.__enter__.return_value.json.return_value = payload
        service = ChatCompletions("https://api.x.ai/v1/", "test", "vision", "chat")
        answer = service.search("چه خبر؟")
        self.assertEqual(post.call_args.args[0], "https://api.x.ai/v1/responses")
        body = post.call_args.kwargs["json"]
        self.assertEqual(body["tools"], [{"type": "web_search"}])
        self.assertEqual(body["model"], "chat")
        self.assertFalse(body["store"])
        self.assertEqual(answer.count(URL), 1)
        self.assertIn("خبر [1]", answer)
        self.assertIn("تاریخ انتشار: 2026-05-19", answer)
        self.assertIn("2026-05-20", answer)

    def test_grok_citation_in_date_row(self):
        for prefix in ("DATE ", ""):
            answer = format_result(response(f"خبر [[1]]({URL})\n{prefix}2026-04-21 [[1]]({URL})"), TODAY)
            self.assertIn("تاریخ انتشار: 2026-04-21", answer)
            self.assertEqual(answer.count("2026-04-21"), 1)

    def test_missing_or_invalid_date(self):
        for stamp in ("2026-02-31", "2030-12-01", "unknown"):
            answer = format_result(response(f"متن [[1]]({URL})\nDATE {stamp} {URL}"), TODAY)
            self.assertIn("تاریخ انتشار: نامشخص", answer)

    def test_unverified_links_and_incomplete_answers(self):
        for data in (response("خبر [[1]](https://fake.test)"), response("خبر", []),
                     dict(response(URL), status="incomplete"), response("جواب بدون منبع")):
            with self.assertRaises(SearchError):
                format_result(data, TODAY)
        result = format_result(response(f"متن [[1]]({URL}) https://fake.test"), TODAY)
        self.assertNotIn("fake.test", result)

    def test_two_sources(self):
        other = "https://example.org/other"
        answer = format_result(response(f"first [[2]]({other}) second [[1]]({URL})\nDATE 2024-06-02 {URL}",
                                        [URL, other]), TODAY)
        self.assertIn(f"[1] تاریخ انتشار: نامشخص\n{other}", answer)
        self.assertIn(f"[2] تاریخ انتشار: 2024-06-02\n{URL}", answer)


class SearchRouting(unittest.TestCase):
    def setUp(self):
        self.tg = Mock()
        self.tg.reply.return_value = [55]
        self.ai = Mock()
        self.ai.search.return_value = "خبر مستند"
        self.ai.analyze.return_value = "answer"
        self.bot = Bot(Settings(), self.tg, self.ai)

    def test_intents(self):
        for query in ("امروز هوا چطوره", "آخرین خبر چیه", "جست‌وجو کن", "قیمت دلار الان",
                      "خبر رو با لینک بگو", "latest news", "دلار چنده", "هوای تهران چطوره"):
            self.assertTrue(needs_search(query), query)
        for query in ("سلام", "بدون جستجو قیمت دلار رو توضیح بده", "جستجوی دودویی چیه"):
            self.assertFalse(needs_search(query), query)

    def test_group_and_context(self):
        self.bot.handle([message("اخبار امروز")])
        self.bot.handle([message("ایکیو در مورد زنبور توضیح بده")])
        self.ai.search.assert_not_called()
        self.bot.handle([dict(message("منبعش چیه"), reply_to_message={"message_id": 55})])
        self.assertIn("زنبور", self.ai.search.call_args.args[0])
        self.bot.handle([message("AIQ منبعش چیه", user=4)])
        self.ai.search.assert_called_with("منبعش چیه")

    def test_fail_closed(self):
        self.ai.search.side_effect = TimeoutError("secret")
        self.bot.handle([message("آیکیو قیمت دلار")])
        self.assertIn("مستند", self.tg.reply.call_args.args[1])
        self.assertNotIn("secret", self.tg.reply.call_args.args[1])
        self.ai.analyze.assert_not_called()
        self.assertFalse(self.bot.sessions)

    def test_disabled_and_rate(self):
        self.bot.config = Settings(web=False)
        self.bot.handle([message("AIQ latest news")])
        self.ai.search.assert_not_called()
        self.bot.config = Settings(text_per_minute=1)
        self.bot.handle([message("AIQ latest news")])
        self.bot.handle([message("AIQ today")])
        self.ai.search.assert_called_once()

    def test_weather_followup(self):
        self.ai.search.return_value = "تاریخ جست‌وجو (UTC): 2026-05-20"
        self.bot.handle([message("ایکیو هوای شیراز امروز چطوره")])
        self.bot.handle([dict(message("تهران چطور"), reply_to_message={"message_id": 55})])
        self.assertIn("شیراز", self.ai.search.call_args.args[0])
        self.assertIn("تهران", self.ai.search.call_args.args[0])
        self.bot.handle([message("آیکیو بدون سرچ چطور درس بخونم")])
        self.ai.analyze.assert_called_once()
