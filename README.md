# aiq-telebot

## ChattyPatty vision MVP

ChattyPatty answers questions about Telegram photos and JPEG, PNG or WebP
documents. Choose a vision model with Persian and English OCR, translation,
screenshot debugging, math and chart interpretation, and multi-image support.

### Run locally

Use Python 3.11+ and a Telegram bot token. Copy the example and fill in the
credentials and model ID. Export the variables in your shell for local runs.

```sh
cp .env.example .env
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
# After editing .env with shell-quoted values
set -a
. ./.env
set +a
python -m chatty
```

For Docker, populate the same .env file and run `docker compose up --build`.
Use a single poller with webhooks disabled. Add the bot to the group with
permission to read regular group messages and send replies. Plain wake words
and subsequent uncaptioned photos require group message delivery. With
Telegram privacy mode disabled the bot receives unrelated messages too.
It only downloads images directed to it. Selected images and recent turns
go to the configured AI service. Group members can see answers.

### Usage

- Caption a photo or album with “ChattyPatty compare the tables”.
- Reply to an existing image with “ChattyPatty این خطا یعنی چی؟”.
- Send “ChattyPatty” alone, then send one photo or album within 60 seconds.
  An empty caption requests a description and a clarifying question.
- Reply to the latest answer or use “ChattyPatty translate that” within
  ten minutes. Each follow-up sends the images again and counts toward quotas.

### Environment

| Variable | Default or requirement |
| --- | --- |
| TELEGRAM_BOT_TOKEN | Required |
| AI_BASE_URL | https://api.openai.com/v1 or compatible Chat Completions base |
| AI_API_KEY | Required for vision |
| VISION_MODEL | Required vision model ID when enabled |
| VISION_ENABLED | true |
| WAKE_WORD | ChattyPatty, case insensitive |
| MAX_IMAGE_SIZE_MB | 10 MiB per file, subject to Telegram download limits |
| MAX_IMAGES_PER_REQUEST | 4 |
| VISION_REQUESTS_PER_MINUTE | 5 per user |
| VISION_IMAGES_PER_DAY | 50 per user over 24 hours |

Run `python -m unittest discover -v` for offline tests.
See [architecture](ARCHITECTURE.md) and [acceptance criteria](ACCEPTANCE.md).
