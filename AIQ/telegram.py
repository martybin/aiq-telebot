import json
import re

import requests

from .images import InvalidImage, check_size, prepare


class Telegram:
    def __init__(self, token):
        self.base = f"https://api.telegram.org/bot{token}/"
        self.files = f"https://api.telegram.org/file/bot{token}/"

    def call(self, method, **params):
        with requests.post(self.base + method, json=params, timeout=40) as response:
            response.raise_for_status()
            return response.json()["result"]

    def image(self, item, limit):
        check_size(item.get("file_size", 0), limit)
        mime = item.get("mime_type")
        if "file_name" in item or mime:
            if mime not in ("image/jpeg", "image/png", "image/webp"):
                raise InvalidImage("Please send a JPEG, PNG or WebP image.")
        return prepare(self.download(item["file_id"], limit), mime, limit)

    def download(self, file_id, limit):
        info = self.call("getFile", file_id=file_id)
        check_size(info.get("file_size", 0), limit)
        data = bytearray()
        with requests.get(self.files + info["file_path"], stream=True, timeout=25) as response:
            response.raise_for_status()
            for chunk in response.iter_content(65536):
                check_size(len(data) + len(chunk), limit)
                data.extend(chunk)
        return data

    def reply(self, message, answer):
        # Group mentions must go through mention(), never through generated prose.
        if message["chat"]["id"] < 0:
            answer = re.sub(r"(?<!\w)@(?=[a-zA-Z0-9_])", "＠", answer)
        ids = []
        for start in range(0, len(answer), 4000):
            sent = self.call(
                "sendMessage", chat_id=message["chat"]["id"],
                reply_parameters={"message_id": message["message_id"]},
                text=answer[start:start + 4000])
            ids.append(sent["message_id"])
        return ids

    def send_document(self, message, name, data):
        mime = ("application/pdf" if name.endswith(".pdf") else
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        fields = {"chat_id": message["chat"]["id"],
                  "reply_parameters": json.dumps({"message_id": message["message_id"]})}
        if message.get("is_topic_message"):
            fields["message_thread_id"] = message["message_thread_id"]
        with requests.post(self.base + "sendDocument", data=fields,
                           files={"document": (name, data, mime)}, timeout=60) as response:
            response.raise_for_status()
            return response.json()["result"]["message_id"]

    def mention(self, message, name, target):
        self.mention_many(message, [(name, target)])

    def mention_many(self, message, people):
        names = []
        entities = []
        offset = 0
        for name, target in people:
            length = len(name.encode("utf-16-le")) // 2
            entity = {"offset": offset, "length": length}
            if target is None and re.fullmatch(r"@[A-Za-z0-9_]{1,32}", name):
                entity["type"] = "mention"
            elif type(target) is int and target > 0:
                entity.update(type="text_link", url=f"tg://user?id={target}")
            else:
                raise ValueError("Invalid Telegram mention")
            entities.append(entity)
            names.append(name)
            offset += length + 3  # space, Persian comma and space
        text = " ، ".join(names) + (" بیا 👋" if len(names) == 1 else " بیاید 👋")
        self.call("sendMessage", chat_id=message["chat"]["id"],
                  reply_parameters={"message_id": message["message_id"]},
                  text=text, entities=entities)

    def send_voice(self, message, audio, recipient=None):
        params = {"chat_id": message["chat"]["id"],
                  "reply_parameters": json.dumps({"message_id": message["message_id"]})}
        if message.get("is_topic_message"):
            params["message_thread_id"] = message["message_thread_id"]
        if recipient:
            name, uid = recipient
            entity = {"offset": 0, "length": len(name.encode("utf-16-le")) // 2}
            if uid is None:
                entity["type"] = "mention"
            else:
                entity.update(type="text_link", url=f"tg://user?id={uid}")
            params["caption"] = name + " 🎙"
            params["caption_entities"] = json.dumps([entity])
        with requests.post(self.base + "sendVoice", data=params, timeout=45,
                           files={"voice": ("voice.ogg", audio, "audio/ogg")}) as response:
            response.raise_for_status()
            return response.json()["result"]["message_id"]
