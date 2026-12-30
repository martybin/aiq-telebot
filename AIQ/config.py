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

    @classmethod
    def load(cls):
        enabled = os.getenv("VISION_ENABLED", "true").lower()
        if enabled not in ("true", "false"):
            raise ValueError("VISION_ENABLED must be true or false")

        def positive(key, default):
            value = int(os.getenv(key, default))
            if value < 1:
                raise ValueError(f"{key} must be positive")
            return value

        wake = os.getenv("WAKE_WORD", cls.wake).strip()
        if not wake:
            raise ValueError("Empty wake word")
        return cls(
            enabled == "true",
            positive("MAX_IMAGE_SIZE_MB", 10) * 1024 * 1024,
            positive("MAX_IMAGES_PER_REQUEST", 4),
            wake,
            positive("VISION_REQUESTS_PER_MINUTE", 5),
            positive("VISION_IMAGES_PER_DAY", 50),
            positive("TEXT_REQUESTS_PER_MINUTE", 10),
        )
