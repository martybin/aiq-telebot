# آیکیو conversation architecture

Run one long-polling worker per token. Telegram delivers new messages to
`AIQ.__main__`. The worker groups album updates by chat, topic, sender and
media group ID until one second of inactivity. Late parts can form a separate
batch. Replying to a single photo in an old album supplies that photo only.

`Bot.handle` checks the sender and wake word before downloading. It ignores
bots and anonymous senders. A bare wake word arms one submission for 60 seconds.
Successful text or image analysis replaces the current session for that chat, topic and
user. Explicit follow-ups or replies to the latest answer reuse the file IDs
and up to four turns. Each success refreshes a ten-minute idle timeout.
Arming again clears previous context. The process expires state during polling.

Text addressed by name or by replying to the latest successful answer uses
the same scoped session. A directed reply to a different text message starts
fresh with only the quoted text and question. A text session never arms an
image upload. A fresh image discards prior text turns. Plain group chatter
is ignored. Text requests have a separate rolling minute counter and use
TEXT_MODEL or fall back to VISION_MODEL. Image follow-ups use vision limits.

Rolling image counters apply per Telegram user across groups. Each admitted attempt
costs one request and one daily unit per image, including re-fetches and failed
attempts. Counts and sessions reset on restart. Polling has no durable offset,
so interruption before Telegram acknowledges an update can cause redelivery.

`Telegram.image` selects the largest photo variant or checks document MIME,
bounds streamed bytes and decodes JPEG, PNG or WebP with Pillow. Still images
up to 24 MP are oriented, flattened on white, scaled to at most 2048 pixels
on the longest edge and re-encoded as JPEG without source metadata.
Buffers live only in request memory. Telegram and provider retention policies
apply independently. Replies are public to the original chat.

`ConversationProvider.analyze(question, images, history)` receives ordered JPEG
bytes (empty for text chat) and prior question/answer pairs. `ChatCompletions` sends native image
data URLs with the current question and a system instruction treating image
content as untrusted. No tools are exposed to the model. Provider errors
produce a generic reply and leave the last successful context intact.
The worker processes batches serially, so slow inference delays other chats.

## Documents

Directed captions, explicit replies and one-shot uploads share the existing
chat, topic and user session. File handling uses the text quota. Image albums
and rendered pages also use the visual quota. Telegram sendDocument returns
message IDs for replies. Direct conversions skip inference. Authoring sends
one prompt to the provider and creates a native DOCX, then exports that same
file through Writer if PDF is requested. Document bytes live in memory and
private temporary directories on the container tmpfs. Poppler extracts numbered
text and renders scans or requested visual pages. Each follow-up downloads
the source again. Conversion subprocesses receive a temporary home, a minimal
environment and a 35-second timeout per command.
