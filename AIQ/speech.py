"""Explicit Telegram voice-note requests and local Persian synthesis."""
import re
import subprocess
from dataclasses import dataclass


@dataclass(frozen=True)
class VoiceRequest:
    recipient: str
    text: str
    generate: bool = False


def parse_voice_request(question):
    raw = question.strip(" ،:!?؟").replace("ي", "ی").replace("ك", "ک")
    spoken = re.fullmatch(r"(?:با )?(?:ویس|وویس|صوتی|پیام صوتی) (?:پاسخ|جواب) بده[ ،:]+(.+)", raw, re.S)
    if spoken:
        return VoiceRequest("", spoken[1].strip(), True)
    match = re.fullmatch(
        r"(?:(?:به|برای|واسه) ([^\n:،]{1,64}?) )?(?:یه |یک )?(?:وو?یس|پیام صوتی)"
        r" (?:بده|بفرست|بساز)(?: و)?(?: بگو| که)?[ ،:]+(.+)", raw, re.S)
    if match:
        if not match[1]:
            after = re.fullmatch(r"(?:به|برای|واسه) ([^\n:،]{1,64}?) (?:و )?بگو[ ،:]+(.+)", match[2], re.S)
            if after:
                return VoiceRequest(after[1], after[2].strip(" «»"))
        return VoiceRequest(match[1] or "", match[2].strip(" «»"))
    return None


def synthesize(text):
    language = "fa" if re.search(r"[\u0600-\u06ff]", text) else "en"
    wave = subprocess.run(
        ["espeak-ng", "--stdin", "--stdout", "-v", language, "-s", "145"],
        input=text.encode("utf-8"), capture_output=True, timeout=12, check=True)
    ogg = subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-f", "wav", "-i", "pipe:0", "-ac", "1",
         "-c:a", "libopus", "-b:a", "32k", "-f", "ogg", "pipe:1"],
        input=wave.stdout, capture_output=True, timeout=15, check=True)
    if not ogg.stdout.startswith(b"OggS") or b"OpusHead" not in ogg.stdout[:256]:
        raise ValueError("Invalid voice output")
    return ogg.stdout
