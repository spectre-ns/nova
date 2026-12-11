# Nova videos: storyboard

The narrated videos: the first shows the medical device pack as a whole, and the others each go into one module. Every video is recorded on a real
Nova running the script's pack (the medical device pack), in its own scratch database, and is driven in a browser. The narration
is paced to what is on screen, and callouts are drawn on the page during the recording only.

Three colours of callout are used in every video:

- **Agent at work** (violet): an agent read, sorted, drafted or suggested something.
- **Person decides** (teal): a named person decided, and signed where the step needs a signature.
- **Rule** (slate): something the hub checks or refuses, whoever asks.

Agents read, draft and suggest. People decide and sign. No video shows an agent signing, because no agent can. The
medical device pack is written to ISO 13485 and 21 CFR 820. The videos are not regulatory advice, and every company
and person in them is made up.

## The series

| # | Video | Script | Length | Where agents come in |
|---|---|---|---|---|
| 2 | A quality system for medical devices, on one platform | scripts/medical-device.md | 121 s | the complaint agent reads (3); it drafts and lists what it doesn't know (4); who decides what (6) |
| 3 | Design inputs you can trace (PLM) | scripts/plm.md | 112 s | none, on purpose: scene 1 says so ("No step here is open to an agent") |
| 4 | One module, three levels (inventory) | scripts/inventory.md | 118 s | the complaint agent triaged the complaint that puts a lot on hold (4); scene 2 says the supplier work is people's |
| 5 | Quality, signed by the right people (QMS) | scripts/qms.md | 108 s | none, on purpose: scene 1 says so ("no step here is open to an agent") |
| 6 | Document control (DMS) | scripts/dms.md | 130 s | none, on purpose: scene 2 says so ("No step here is open to an agent") |

Scene numbers are in brackets. The lengths are the scripts' targets. Each video's timeline.json gives its narration
time as spoken.

## 2. Medical device pack

The whole pack in one pass. Design controls are reviewed by someone off the project. The complaint agent reads the
complaint, and a person decides reportability and signs. The agent drafts the report and a person files it. A
production lot is released by quality, never by its builder. Scene 6 is a card built from the decision table in
docs/medical-device.md: the agents' line ("Agents read and draft") and six of the table's decisions a person holds,
each with who decides and, where it is signed, what the signature means. The Close card follows.

## 3 to 8. The modules

Each module video opens on its own record type and ends on the rule it is about.

- **PLM.** A requirement written by one person and approved by another. The hub refuses a set that isn't fully
  approved. June runs a verification and Paul signs that it passed. An approved requirement changes only under a
  change order.
- **Inventory.** One module at three levels. At the device maker: a signed policy, an approved supplier, required
  receiving tests, an order approved by someone other than its writer, and two receipts (one passes and one is
  held). The goods-receipt shortcut is refused. A complaint triaged by the agent puts a lot on hold, and a person
  signs the disposition.
- **QMS.** The lead auditor signs the audit report, and auditors don't audit their own work. A CAPA names the record
  it came from. A complaint can raise a CAPA too. Top management signs the management review.
- **DMS.** A procedure is revised, not edited. Someone other than its writer approves it and signs, and everyone who
  must read it signs that they did. Unread copies go overdue, and a document doesn't go stale. No agent appears, and
  scene 2 says so.

## How a video is made

One command builds one video from its script (see README.md). It works in this order:

1. **Narration.** Each sentence is spoken by a local neural voice (Chatterbox, on the GPU). The spoken forms come
   from lexicon.toml, and the captions keep the written forms. Each clip is cached by sentence and checked by a
   local Whisper model. A sentence heard wrong is spoken again with another seed (sweep.py).
2. **Pacing.** A scene's shots are timed to its sentences. When a scene runs faster than 2.5 words a second, the
   pauses widen; the voice is never sped up or slowed down.
3. **Recording.** A real hub runs on a scratch database of its own (scratch_video_*) and a free port above 8300, and
   a browser drives it as the scene's person. Callouts are drawn on the page during the recording only, and are
   never part of the product.
4. **Cards.** Title and closing cards, the decision table card and the pack.toml inset are pages of our own,
   recorded the same way (cards.py).
5. **Assembly.** 1920x1080, H.264 with AAC at -16 LUFS. There are two files: one with captions burned in and one with
   soft subtitles, plus an .srt.

Rendered videos, audio and frames stay in out/, which is never committed.
