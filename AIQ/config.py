import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    enabled: bool = True
    max_bytes: int = 10 * 1024 * 1024
    max_images: int = 4
    wake: str = "آیکیو"
    per_minute: int = 5
    daily_images: int = 50
    text_per_minute: int = 10
    web: bool = True
    voice: bool = True
    voice_seconds: int = 180
    voice_bytes: int = 5 * 1024 * 1024

    @classmethod
    def load(cls):
        def flag(key, default):
            value = os.getenv(key, default).lower()
            if value not in ("true", "false"):
                raise ValueError(f"{key} must be true or false")
            return value == "true"

        base = os.getenv("AI_BASE_URL", "").rstrip("/")
        grok = base in ("https://api.x.ai/v1", "https://api.grok.com/v1")

        def positive(key, default):
            value = int(os.getenv(key, default))
            if value < 1:
                raise ValueError(f"{key} must be positive")
            return value

        wake = os.getenv("WAKE_WORD", cls.wake).strip()
        if not wake:
            raise ValueError("Empty wake word")
        return cls(
            flag("VISION_ENABLED", "true"),
            positive("MAX_IMAGE_SIZE_MB", 10) * 1024 * 1024,
            positive("MAX_IMAGES_PER_REQUEST", 4),
            wake,
            positive("VISION_REQUESTS_PER_MINUTE", 5),
            positive("VISION_IMAGES_PER_DAY", 50),
            positive("TEXT_REQUESTS_PER_MINUTE", 10),
            flag("WEB_SEARCH_ENABLED", "true" if grok else "false"),
            flag("VOICE_ENABLED", "true" if grok else "false"),
            positive("MAX_VOICE_SECONDS", 180),
            positive("MAX_VOICE_SIZE_MB", 5) * 1024 * 1024,
        )
