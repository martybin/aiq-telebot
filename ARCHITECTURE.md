# ChattyPatty vision architecture

Run one long-polling worker per token. Telegram delivers new messages to
`chatty.__main__`. The worker groups album updates by chat, topic, sender and
media group ID until one second of inactivity. Late parts can form a separate
batch. Replying to a single photo in an old album supplies that photo only.

`Bot.handle` checks the sender and wake word before downloading. It ignores
bots and anonymous senders. A bare wake word arms one submission for 60 seconds.
Successful analysis replaces the current image set for that chat, topic and
user. Explicit follow-ups or replies to the latest answer reuse the file IDs
and up to four turns. Each success refreshes a ten-minute idle timeout.
Arming again clears previous context. The process expires state during polling.

Rolling counters apply per Telegram user across groups. Each admitted attempt
costs one request and one daily unit per image, including re-fetches and failed
attempts. Counts and sessions reset on restart. Polling has no durable offset,
so interruption before Telegram acknowledges an update can cause redelivery.

`Telegram.image` selects the largest photo variant or checks document MIME,
bounds streamed bytes and decodes JPEG, PNG or WebP with Pillow. Still images
up to 24 MP are oriented, flattened on white, scaled to at most 2048 pixels
on the longest edge and re-encoded as JPEG without source metadata.
Buffers live only in request memory. Telegram and provider retention policies
apply independently. Replies are public to the original chat.

`VisionProvider.analyze(question, images, history)` receives ordered JPEG
bytes and prior question/answer pairs. `ChatCompletions` sends native image
data URLs with the current question and a system instruction treating image
content as untrusted. No tools are exposed to the model. Provider errors
produce a generic reply and leave the last successful context intact.
The worker processes batches serially, so slow inference delays other chats.
