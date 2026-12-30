import unittest
from io import BytesIO
from unittest.mock import patch

from PIL import Image

from AIQ.images import InvalidImage
from AIQ.provider import ChatCompletions
from AIQ.telegram import Telegram


@patch("AIQ.telegram.requests.get")
@patch("AIQ.telegram.requests.post")
class Transport(unittest.TestCase):
    def setUp(self):
        self.api = Telegram("mock")
        self.doc = {"file_id": "id", "mime_type": "image/png"}

    def test_document(self, post, get):
        post.return_value.__enter__.return_value.json.return_value = {
            "result": {"file_path": "test.png"}}
        stream = BytesIO()
        Image.new("RGB", (3000, 900)).save(stream, "PNG")
        get.return_value.__enter__.return_value.iter_content.return_value = [stream.getvalue()]
        with Image.open(BytesIO(self.api.image(self.doc, 100000))) as result:
            self.assertEqual(result.format, "JPEG")
            self.assertEqual(result.width, 2048)
        with self.assertRaises(InvalidImage):
            self.api.image(dict(self.doc, mime_type="image/jpeg"), 100000)

    def test_invalid(self, post, get):
        with self.assertRaises(InvalidImage):
            self.api.image(dict(self.doc, mime_type="application/pdf"), 100)
        post.assert_not_called()
        post.return_value.__enter__.return_value.json.return_value = {
            "result": {"file_path": "bad"}}
        get.return_value.__enter__.return_value.iter_content.return_value = [b"broken"]
        with self.assertRaises(InvalidImage):
            self.api.image(self.doc, 100)

    def test_size(self, post, get):
        with self.assertRaises(InvalidImage):
            self.api.image(dict(self.doc, file_size=11), 10)
        post.assert_not_called()
        post.return_value.__enter__.return_value.json.return_value = {
            "result": {"file_path": "big"}}
        get.return_value.__enter__.return_value.iter_content.return_value = [b"x"*7, b"x"*4]
        with self.assertRaisesRegex(InvalidImage, "size"):
            self.api.image(self.doc, 10)

    def test_provider(self, post, get):
        post.return_value.__enter__.return_value.json.return_value = {
            "choices": [{"message": {"content": "ok"}}]}
        provider = ChatCompletions("https://example.test/v1", "key", "vision")
        self.assertEqual(provider.analyze("", [b"a", b"b"], []), "ok")
        body = post.call_args.kwargs["json"]
        self.assertEqual(body["model"], "vision")
        content = body["messages"][-1]["content"]
        self.assertIn("Briefly describe", content[0]["text"])
        self.assertEqual(len(content), 3)
        self.assertEqual(content[1]["image_url"]["url"], "data:image/jpeg;base64,YQ==")

    def test_chat_model_and_history(self, post, get):
        post.return_value.__enter__.return_value.json.return_value = {
            "choices": [{"message": {"content": "ok"}}]}
        for vision, text, expected in (("vision", "", "vision"), ("", "chat", "chat"),
                                       ("vision", "chat", "chat")):
            with self.subTest(vision=vision, text=text):
                provider = ChatCompletions("https://example.test", "key", vision, text)
                provider.analyze("ادامه بده", [], [("hi", "hello")])
                body = post.call_args.kwargs["json"]
                self.assertEqual(body["model"], expected)
                self.assertEqual(body["messages"][1:], [
                    {"role": "user", "content": "hi"},
                    {"role": "assistant", "content": "hello"},
                    {"role": "user", "content": "ادامه بده"},
                ])
        get.assert_not_called()

    def test_telegram_jpeg_photo(self, post, get):
        post.return_value.__enter__.return_value.json.return_value = {
            "result": {"file_path": "photos/test.jpg"}}
        stream = BytesIO()
        Image.new("RGB", (256, 160), "blue").save(stream, "JPEG")
        get.return_value.__enter__.return_value.iter_content.return_value = [stream.getvalue()]
        data = self.api.image({"file_id": "photo"}, 100000)
        with Image.open(BytesIO(data)) as result:
            result.load()
            self.assertEqual(result.size, (256, 160))
            self.assertEqual(result.format, "JPEG")

    def test_stt(self, post, get):
        post.return_value.__enter__.return_value.json.return_value = {"text": " سلام "}
        client = ChatCompletions("https://api.x.ai/v1/", "mock", "vision")
        self.assertEqual(client.transcribe(b"audio"), "سلام")
        self.assertEqual(post.call_args.args[0], "https://api.x.ai/v1/stt")
        self.assertEqual(post.call_args.kwargs["files"]["file"][1], b"audio")
