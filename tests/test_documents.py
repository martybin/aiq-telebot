import unittest
from io import BytesIO
from unittest.mock import Mock, patch

from docx import Document
from docx.oxml.ns import qn
from PIL import Image

from AIQ.bot import Bot
from AIQ.config import Settings
from AIQ.documents import MAX_FILE, DocumentError, create, extract, image_pdf, to_pdf
from AIQ.files import requested_formats
from AIQ.telegram import Telegram
from tests.test_bot import message


def upload(caption="", name="input.pdf"):
    item = message()
    item.pop("text")
    item.update(caption=caption, document={"file_id": "source", "file_name": name})
    return item


class Documents(unittest.TestCase):
    def setUp(self):
        self.tg = Mock()
        self.tg.reply.return_value = [42]
        self.tg.send_document.return_value = 48
        self.model = Mock()
        self.model.analyze.return_value = "# گزارش کوتاه\n## هدف\nآموزش برنامه‌نویسی"
        self.bot = Bot(Settings(), self.tg, self.model)

    def test_generate_word_and_pdf(self):
        self.bot.handle([message("ایکیو دربارهٔ پایتون توی وورد بنویس و PDFشو بفرست")])
        files = {c.args[1]: c.args[2] for c in self.tg.send_document.call_args_list}
        self.assertTrue(files["AIQ.pdf"].startswith(b"%PDF-"))
        word = Document(BytesIO(files["AIQ.docx"]))
        self.assertEqual(word.paragraphs[0].text, "گزارش کوتاه")
        self.assertIsNotNone(word.paragraphs[0]._p.pPr.find(qn("w:bidi")))
        self.assertIn("گزارش", extract(files["AIQ.pdf"], "", 1)[0])

    def test_convert_reply_without_provider(self):
        docx = create("متن فارسی", {"docx"})[0][1]
        self.tg.download.return_value = docx
        source = upload(name="input.docx")
        self.bot.handle([source])
        self.tg.download.assert_not_called()
        request = dict(message("آیکیو اینو تبدیل به پی دی اف کن و بفرست"), reply_to_message=source)
        self.bot.handle([request])
        self.tg.download.assert_called_once_with("source", MAX_FILE)
        self.model.analyze.assert_not_called()
        self.assertIn("فارسی", extract(self.tg.send_document.call_args.args[2], "", 1)[0])

    def test_scoped_read_and_followup(self):
        self.tg.download.return_value = to_pdf("درس ریاضی".encode(), ".txt")
        self.bot.handle([upload("ایکیو خلاصه کن")])
        self.assertIn("[page 1]", self.model.analyze.call_args.args[0])
        self.bot.handle([dict(message("موضوعش چیه"), reply_to_message={"message_id": 42})])
        self.assertIn("ریاضی", self.model.analyze.call_args.args[0])
        self.assertEqual(len(self.model.analyze.call_args.args[2]), 1)
        self.bot.handle([message("AIQ موضوعش چیه", user=2)])
        self.assertEqual(self.model.analyze.call_args.args, ("موضوعش چیه", [], []))
        self.assertEqual(self.tg.download.call_count, 2)

    def test_scan_range(self):
        image = BytesIO()
        Image.new("RGB", (100, 100), "blue").save(image, "JPEG")
        pdf = image_pdf([image.getvalue()] * 2)
        text, images = extract(pdf, "صفحه ۲", 1)
        self.assertIn("[page 2]", text)
        self.assertEqual(len(images), 1)
        self.assertEqual(Image.open(BytesIO(images[0])).format, "JPEG")
        with self.assertRaises(DocumentError):
            extract(pdf, "", 1)

    def test_unsupported_and_oversize(self):
        self.bot.handle([upload("AIQ", "a.exe")])
        item = upload("AIQ")
        item["document"]["file_size"] = MAX_FILE + 1
        self.bot.handle([item])
        self.tg.download.assert_not_called()
        for ext in (".pdf", ".docx", ".txt"):
            with self.assertRaises(DocumentError):
                to_pdf(b"\xffbad", ext)

    def test_intent(self):
        self.assertEqual(requested_formats("PDF رو خلاصه کن", True), set())
        self.assertEqual(requested_formats("این PDF رو توضیح بده", True), set())
        self.assertEqual(requested_formats("در ورد بنویس و فقط PDF رو بفرست"), {"pdf"})
        self.assertEqual(requested_formats("این ورد رو تبدیل به PDF کن", True), {"pdf"})
        self.assertEqual(requested_formats("این رو توی ورد بنویس"), {"docx"})

    @patch("AIQ.telegram.requests.post")
    def test_upload_topic(self, post):
        post.return_value.__enter__.return_value.json.return_value = {"result": {"message_id": 12}}
        self.assertEqual(Telegram("mock").send_document(message(), "AIQ.pdf", b"test"), 12)
        self.assertTrue(post.call_args.args[0].endswith("/sendDocument"))
        self.assertEqual(post.call_args.kwargs["data"]["message_thread_id"], 3)
        self.assertEqual(post.call_args.kwargs["files"]["document"][1], b"test")

    def test_quoted_text_no_model(self):
        self.bot.handle([dict(message("ایکیو اینو تبدیل به PDF کن"), reply_to_message=message("متن آزمایشی"))])
        self.model.analyze.assert_not_called()
        self.assertIn("متن", extract(self.tg.send_document.call_args.args[2], "", 1)[0])

    def test_summary_export_is_not_direct_conversion(self):
        self.tg.download.return_value = "این متن اصلی است".encode()
        self.bot.handle([upload("آیکیو خلاصه کن و PDF بفرست", "input.txt")])
        self.model.analyze.assert_called_once()
        self.assertIn("گزارش", extract(self.tg.send_document.call_args.args[2], "", 1)[0])

    def test_chart_on_text_page(self):
        pdf = to_pdf(b"A chart on the page", ".txt")
        text, images = extract(pdf, "نمودار صفحه ۱ رو توضیح بده", 1)
        self.assertIn("chart", text)
        self.assertEqual(len(images), 1)
