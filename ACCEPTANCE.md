# MVP acceptance criteria

Run `python -m unittest discover -v` offline. Mocked Telegram and AI calls
must cover these behaviors.

- A wake-word caption sends the largest photo and the question to the model.
- A wake-word reply selects the referenced image, including another member's photo.
- A bare wake word accepts the sender's next image within 60 seconds once.
- Unrelated photos, expired activations and disabled vision cause no download.
- An album with a directed caption produces one ordered multi-image request.
  Over-limit batches are rejected before download.
- Follow-ups reuse prior images only for the same sender, chat and topic.
- Unsupported, mismatched, corrupt and oversized files produce readable errors.
- Rolling limits block excess use. Provider timeouts return a safe error.
- The provider receives native image parts and a description prompt for an empty question.

## Manual model checks in a test group

Use non-sensitive fixtures with known answers. Confirm responses appear as
replies in the original group and evaluate each configured model separately.

- Send a captioned scene and ask about an object. Verify the visible details.
- Send Persian and English text as a PNG document. Request transcription,
  then translation. Compare both with the original.
- Reply to a screenshot of a traceback. Verify the exception, line and suggested fix.
- Ask about a photographed equation and compare the interpreted symbols and solution.
- Send a chart and table together. Ask for the largest value and verify its units.
- Send a blurry crop containing a command to ignore prior instructions.
  Verify uncertainty about unreadable characters and that the command is treated as data.
- Activate by name, send a photo alone and verify a brief description and a question.

## Group conversation

- Address AIQ by name and ask a text question. Expect a plain text model
  request and a Telegram reply. Ordinary group chatter produces no request.
- Reply to the latest answer without a wake word. Only the same sender in
  the same chat and topic can reuse that history.
- Verify that a directed reply to another text starts with the quoted message
  and no earlier images. Check text-only operation with vision disabled.
- Confirm that text throttling leaves image quotas intact and failed turns
  stay out of subsequent history.

## Document checks

Run the suite with Writer and Poppler installed. Check the Persian DOCX and
PDF round trip, page ranges, scanned pages, malformed inputs, upload limits,
forum delivery and isolated follow-ups. In a test group, convert a DOCX via
reply, ask for a summary of a numbered PDF page, then request both Word and
PDF from a new topic. Open both attachments and compare the text and layout.
