# SBIR in the openteams overlay

The openteams overlay (`overlays/openteams`) is for now document control, its SBIR work and the agencies the topics come from, and nothing else. It runs its SBIR work itself, on top of the document control module: it checks the US
government's open SBIR and STTR solicitations once a month, has an analyst agent measure each new topic against what the
company has already done, and walks the topics a person picks through proposal, review and submission to the agency's
answer. It is the overlay's own: its types, workflows, skills, views, groups, scheme and code are files of the overlay
(`types/`, `workflows/`, `skills/`, `views/`, `scripts/`, `pack.json`), not a module's, and the overlay requires document control (`dms`)
and nothing else for it. Another organization that wants the same copies the files into its own overlay and changes the
settings. The code is the overlay's `scripts/sbir_*.py`, held to the same review as a module's (docs/overlays.md, "Code of
its own: `scripts/`"); the three `openteams-sbir-` workflows are the organization's, changed through change control.

## What it holds

| What | Is |
|---|---|
| SBIR batch (`SbirBatch`, key `SBIRB`), a kind of the document control module's `Document`, kept in its month's `Topics` folder (below) | "SBIR topics: December 2026": one month's new topics, who leads the review, and one document: a Word file ("Topics, summary and review"), made from the monthly summary template (below): a note on who drafted and who kept it, then the template's fields (the month, the number of new topics, their programs, the lead and the date), a table of the month's topics (one row a topic: its number as a link, title, agency, program, closing date, the analyst's fit, recommendation and reason once the review is kept, the Assignee drop-down the lead picks from, and the key of the proposal made for it), the summary of what people decided and the review. The batch also holds a `topics` table, Nova's own copy of what was collected, written by the workflow alone and shown nowhere. It is a draft while the analyst and the lead work, and released, signed by the lead ("I close this month's batch": the batch has no read-and-understood signature), when it closes |
| SBIR proposal (`SbirProposal`, key `SBIR`), a kind of `Document`, kept in the `Proposals` folder of its batch's month | The proposal for one topic: its SME, the application (its own Word file, "Application"), its manager, when it was submitted and the agency's answer. A draft while the SME writes, in review for management and then for its package, released when its package is released (the manager's sign-off is its signature), or discarded when it is withdrawn before submission |
| `openteams-sbir-withdraw-late` | By hand, by management or a lead: withdraws a proposal already submitted for its package (unsigned, with a reason) |
| `openteams-sbir-monthly` | The clock opens the month's batch on the first (a lead may also start it by hand; a second batch in a month is refused, in words) |
| `openteams-sbir-batch` | Collecting, the analyst's review written into the batch's Word file, the lead keeping it, the lead assigning the topics in the table of its Word file and accepting the batch (a proposal for each assigned topic) or rejecting it |
| `openteams-sbir-proposal` | The analyst's application draft written into the proposal's Word file, the SME keeping it, SME review, management review (send back with a note that becomes a comment, or submit it: the portal's confirmation and the document controller who approves its package), the package taken for review and released, the agency's answer, withdrawal |
| `sbir-lead`, `sbir-manager`, `sbir-sme` | The people's groups. They reach the private SBIR space (below: the space lists the four SBIR groups itself, so no other private space is open to them) and may view, create, edit, delete and move the records of the scheme `sbir` (the agencies); put people only in them. The lead and each SME also need `document-author` to write on a batch or a proposal |
| `sbir-analyst`, `openteams-sbir-review`, `openteams-sbir-application` | The agent's group and skills. The group reaches the private SBIR space so the analyst can do its batch and proposal work, and may read SBIR batches and proposals as company documents |
| `openteams-sbir-batches`, `openteams-sbir-proposals` | The views of each |
| Agency (`Agency`, key `AGY`), a kind of the core's `Subject` | The agency a solicitation comes from (name; code: DOE, NSF, NASA), the one thing the organization's work is about, as every organization names one. The demo makes one for each code `organization.sbir.agencies` lists, and a proposal links to its agency (`agency_record`) when its topic's agency matches one by name or code, and leaves it blank when none does |

The batch and each proposal are controlled documents, so they have the document lifecycle (draft, review, released, discarded),
the document tree and the record page with its workflow strip. Neither is a page of text: the words of each are its own Word file
(the document's `file`), which people edit in the office editor while the record is a draft and only read once it is in review or
released, as with any controlled document. The workflow stages inside a draft (collecting, being reviewed, to keep or drop, assigning topics, SME review) are
stops of the workflow, not statuses: the record stays a draft and the strip says where it is. Once a record is released it is
never edited, revised or superseded (the check `openteams.sbir-final-once-released` refuses it); the agency's answer is
recorded on the proposal in its `result` field while it stays released.

| Batch | Is |
|---|---|
| Collecting topics, Waiting for the export, Being reviewed, Being redrafted, Assigning topics | Draft, the stage a stop of the workflow |
| Released | Released at every close: topics accepted, all rejected, released without topics (each a decision of the lead, signed by the lead), or no new topics found (no one decides, so there is no signature) |

| Proposal | Is |
|---|---|
| Drafting, Being redrafted, SME review | Draft |
| Management review | In review: the manager's approval is the signature |
| With document control, Package in review, Sorting out the package, Package to fix | Still in review: the controller takes the package for review, approves it, and the proposal waits for it to be released; if the package leaves review (returned, refused, withdrawn) the sorting stop sends it on, and the SME fixes it in Package to fix |
| Submitted | Released once its package is released; the agency's answer then sets `result` to selected, not selected or withdrawn, and the status stays released |
| Withdrawn (before submission) | Discarded, with the reason |

### A folder for each month

The SBIR Documents space holds a folder for each month, named for it, with three folders in it:

```
SBIR Documents
└── December 2026
    ├── Topics        the month's batch (SBIRB-1)
    ├── Proposals     a proposal for each topic assigned (SBIR-1 .. SBIR-N)
    └── Submissions   each proposal's document package (DPKG-1 .. DPKG-N)
```

Opening the month's batch makes the month's folders (`sbir_pages.month_folders`), and accepting the batch and making a package use
them; a proposal's month is the month of the batch it was picked from. Nova remembers the four folders of each month by their
reference (the setting `sbir_months`), never by their names: a folder a person renames is still the month's, a folder of the same
name somewhere else is not, and one that was removed or moved out of the month is made again the next time the month needs it.
Making them twice makes nothing new. A space made before this layout keeps its old `Proposals` folder as it was.

When a proposal is made it gets a document package (the field `package`) in its month's `Submissions` folder, held by its SME. **Submit it to
the agency** (management's decision) asks for the confirmation the agency's portal gave, in the manager's comment, and for the document controller who
approves the package, picked by name; the manager's signature is the proposal's. The proposal is **not marked Submitted until its package is
released**: it goes to the controller, who takes the package for review (`openteams.sbir-release-package`: the package is sent for review and its
approval is theirs, `approver`), approves it with their signature, which releases every document in it through the document control module's own path
(a controller who wrote none of it), and then the proposal is marked Submitted, the day its package was released. A package a controller returns goes back
to its SME with the reason, and comes round again (below). The controller who takes it is never one who wrote any of it (`not_by`
`record.package.editors`, which counts the package's writers as well as its revisions' authors): the pick list leaves the writers out,
and a manager who signed the submission may take it if they hold the document controller role. The note they may leave when they take it
("Note for the package's review") is posted as a comment on the package, by them, when it is not empty.
**Submit it to the agency** is refused before the manager signs, in words that name each document by its key and title and each field by its title,
while the proposal's draft package has a field still to fill (below; the skill's guard `sbir_guards.manage_decision`), and the proposal stays
in review for the SME to fill them; the manager's task says so first, above its form (the dms provider `dms-package-left`). A proposal with no
package is marked Submitted at once, and its documents are not sent; the proposal then says so in a comment by the manager who submitted it, naming its SME.
A submitted proposal does not wait for ever. Management or an SBIR lead may withdraw it while it is With document control, in Package in
review, or in Package to fix (the workflow **Withdraw a submitted proposal**, `openteams-sbir-withdraw-late`, started from the proposal's
page: unsigned, a reason is required and becomes a comment on the proposal; the proposal ends Withdrawn with that reason, its package is
withdrawn if it is not released, and the lead is told). If document control withdraws the package, the proposal leaves its wait for
Withdrawn, with the package's `withdrawn_because` as the reason, and the SBIR lead is told. If the package leaves review in any other
way (a controller returns it, or the move to review is refused because a field was emptied after the proposal was submitted, which also
leaves the package in drafting with a reason), the proposal moves to **Package to fix**: the SME has an open task, **Fix the package and
send it again**, and a comment on the proposal says why; sending it again (refused while a field is still to fill) sends the package to
review again, and the proposal is back in Package in review; or the SME may withdraw it with a reason. The proposal never shows Package
in review while its package is not in review. (The package's own **Write the package** task for its owner, `no_task` lifted by the
return, is still given as well: both lead to the same package.)
Withdrawing a proposal, from the SME's review on, withdraws its package too (`dms.withdraw-package`, with the same reason): the SME's task to
prepare it, or a controller's approval of it after submission, is closed, so nobody is left with work on a withdrawn proposal. A
package already released is left as it is, and the proposal's history says so under the withdrawal.

The SBIR space is private, and lists the four SBIR groups itself (`reach_roles`, which names groups, filled in with them when the space is made, found with none, or upgraded from a version that listed none; a document controller's change to the list is kept, and the monthly collection never puts it back): no other private space is open to them, so a Quality space kept to two people stays theirs. Only the lead, the managers, the SMEs and the analyst agent reach it and everything in it (its folders,
batches and proposals); reading and writing still need the document grants (`documents`), so a person who is in none of the SBIR groups
sees neither the space, nor a batch, nor a proposal, nor a mention of them in a tree, a search, a title link or by key. A document
controller who holds no SBIR role cannot release the space's packages. The analyst may read SBIR batches and proposals as company documents.

## Settings: `organization.sbir`

```json
{
  "organization": {
    "sbir": {
      "name": "SBIR",
      "stand_in": false,
      "api": "https://api.www.sbir.gov/public/api",
      "agencies": ["DOE", "NSF", "NASA"],
      "programs": ["SBIR", "STTR"],
      "keywords": ["open-source", "python", "machine learning"],
      "max_topics": 30,
      "lead": "priya",
      "space": "SBIR Documents",
      "templates_space": "SBIR Templates",
      "topics_folder": "Topics",
      "proposals_folder": "Proposals",
      "submissions_folder": "Submissions",
      "summary_template": "SBIR monthly summary template",
      "proposal_template": "SBIR proposal document template"
    }
  }
}
```

- `name` begins each batch's title; `space` is the private document space (name or key) that holds each month's batch, its proposals and their packages (SBIR Documents), and `templates_space` the private space the SBIR templates are kept in (SBIR Templates, with the same SBIR groups); each is made when it is not there.
- **In the browser.** The overlay declares these keys' schema (`settings` in its pack.json, core 1.31): under Settings, **SBIR work** shows
  `name`, `lead`, `space`, `templates_space` (Template space), the names of a month's three folders (`topics_folder`, `proposals_folder`, `submissions_folder`; Topics,
  Proposals and Submissions when left empty) and the titles of the two Word templates (`summary_template`, `proposal_template`; the defaults
  above when left empty), and a policy owner proposes a change that another approves. The rest of the table (the API,
  keywords, programs, the number of topics) stays as the overlay writes it. A folder already made keeps its name: the new name is
  used for the folders of the months that follow. Nothing of these is fixed in the overlay's scripts: the scripts read the settings, and
  the words above are only what is used when a setting is left empty (the lead is then the one person in the lead group; with
  several, the first by id). The demo makes, and the stand-in files into, the spaces the settings name, never a second one.
- The groups `sbir-lead`, `sbir-manager` and `sbir-sme` are **people only** (`"people_only": true`): an agent or a service is refused them. The group `sbir-analyst` is **agents only** (`"agents_only": true`): a person is refused it.
- The batch has no document package. Each proposal's package is made by the start edge of `openteams-sbir-proposal`, which runs
  `openteams.sbir-make-package`: the document control module's `dms.make-package` into the month's `Submissions` folder from the template
  "SBIR submission template", held by its SME (with none, whoever started the run), with every field required and the fields Nova knows
  filled (below); it is named in the record's `package`, and a package that cannot be made leaves a `package_note` that says why and the work goes on.
- Each edge of `openteams-sbir-batch` that releases the batch (accept, reject, no new topics found, release without topics) runs `openteams.sbir-write-summary`,
  which fills the summary fields of the batch's Word file (made from the monthly summary template, below): the month in words, the number of topics, their programs,
  the lead, the date and two or three sentences made only of what people decided (who kept or dropped the review and their note, who was given which topic by proposal
  key, or who rejected the batch and why) with the number of topics the analyst recommended. A field a person wrote in stays as they wrote it. A file with no such fields
  (a plain document, written when there was no released template) has a "Monthly summary" section put right after its note instead. A batch with no file yet gets the
  template with those fields filled and a body saying no topics were reviewed (with no released template, a plain document holding the summary alone, and a note that says so).
  The analyst's own words are never copied into it. The batch closes whether or not the summary could be written, and a step tried again does not write it twice.
- `stand_in`: true in a demo (no call is made; the overlay makes invented topics numbered `DEMO`).
- `agencies`: the agencies asked for topics, until the organization has an Agency record. From then on the Agency records are the agencies
  followed (each by its code, else its name), those not **retired** (Retired on the agency's page: it stays on record and the proposals
  that link to it keep the link; with every agency retired, collecting says so in words and nothing is asked). The demo makes a record for each code listed.
- `lead`: who keeps each month's review (a person holding `sbir-lead`). There is no setting for what the company has done:
  the analyst draws on the company's controlled documents (below).

## Where the topics come from

Once a minute the clock work (`openteams.sbir-collect`, outside any database transaction) takes the oldest batch that is
waiting and asks SBIR.gov's public API (`/solicitations?open=1`, no key) for one page for one agency (the Agency records not retired, or the setting's `agencies` while there is none), until every agency is
done. The demo's stand-in (`stand_in`) offers only the solicitations of those agencies too (the Agency records not retired, or the setting's list while there is none); an agency the stand-in has no invented solicitation for brings no topics. Only the solicitations of the programs the organization follows are kept, and of those the topics that name one of its
`keywords`; a topic an earlier batch holds is left out, and a batch holds at most `max_topics`. A failed read is counted on the
batch and waited out (5 minutes, then 30); after three in a row, or three days with nothing read, the batch says why and the
lead attaches the month's export (JSON in the API's shape, or a CSV) and chooses Load the export. Each batch says what it was
narrowed by and how many topics it left out.

## The two Word templates

What a batch's and a proposal's own Word file looks like is document control's to own, not this code's. Each is made from a **template**: a
controlled document marked as a template (`Template` ticked on it), whose file is a Word file with fill-in fields (Word content controls), kept
directly in the **SBIR Templates** space (a private space of its own, apart from SBIR Documents; no folder in it), reviewed and released like any other. Their titles are the settings `summary_template`
(*SBIR monthly summary template*) and `proposal_template` (*SBIR proposal document template*). A template is found by its title wherever it is kept, so one an organization still keeps in an old Templates folder keeps working. A document is made from the template's **latest
released revision**, never a draft one, so a new revision applies to the next batch review or application written, and what was written already is not changed.

| Template | Fields | Places for a body |
|---|---|---|
| SBIR monthly summary template | `month`, `topic_count`, `programs`, `lead`, `date` | `topics` (the table of the month's topics, written when the review is kept or dropped), `summary` (what people decided, written when the batch closes), `review` (the analyst's kept review: headings, paragraphs, lists and tables) |
| SBIR proposal document template | `proposal_key`, `topic_number`, `topic_title`, `agency`, `program_phase`, `sme`, `lead`, `month` | `application` (the agent's application text), `gaps` (what it could not establish) |

- **The batch.** The analyst's review draft is written into a copy of the monthly template (`openteams.sbir-write-draft`, and again for a redraft, and
  for a review the lead drops: the month's topics): the month, the number of topics, their programs and the lead are filled, the review goes in its place, and the
  summary and date wait for the close. The draft note ("no person has checked it") and the outside-words mark are kept, what people are typing in the office editor
  is saved first, and History keeps each version. The record's comment and the action's note say which template and revision it was made from.
- **The proposal.** The application draft (`openteams.sbir-write-application-draft`) is written into a copy of the proposal template: the fields Nova knows
  (`sbir_release.known_values`: the key, the topic's number and title, the agency, the program and phase, the SME; and the lead and the month) are filled, the
  agent's own answers (`fields`, `TAG | value`) fill what Nova does not know, the application and the gaps go in their places, and every field still unfilled holds
  `{REQUIRES INPUT}` in red, as a package's fields do, for the SME to write. A proposal's document package is unchanged: it still comes from the package template "SBIR submission template" (a document control template, found by its title; kept in the SBIR Templates space with the two Word templates, though any space works).
- **No released template.** When the template is missing, was never released, or cannot be used (its file has no place for the body), the plain document is
  written as before and says so in words, in the action's note and the record's comment: "No released SBIR monthly summary template, so the review was written as
  a plain document." A batch or a proposal is never held back for it.
- **Made by.** The demo (`init --overlay openteams`) makes both templates and releases them through document control's own path, each kept by one demo
  person who may write documents and released by another who may release them (Priya and Ethan, one each way): the two-person rule holds. An overlay upgrade
  (`openteams-4-sbir-templates`) makes them as **drafts** on an existing organization, kept by the lead, for a person to send for review and have released; it makes
  nothing where a template with that title exists. Both are invented, built in code: no Word file is kept in the repository.
- The two are controlled documents in force once released, but they are forms, not company knowledge: a document ticked as a template is left out of the analyst's `type:Document@in_use` source (document control's `Document` says `pattern_field = "template"`, core 1.37), as are the skeleton documents a template package holds. So a fresh demo's analyst reads neither of them and cannot cite a blank form as a capability. A source that names a template (`record:Document/<id>`) would still read it.

## The agent only drafts

A solicitation's words were written by strangers. The analyst reads them only through the overlay's providers
(`openteams-sbir-batch`, `-topic` and `-kept-review`, listed in the literal `OUTSIDE` of `scripts/sbir_hooks.py`), framed as untrusted,
and has no write of its own on a batch or a proposal. The agent is one of `internet.agents` (an agent whose role reads an `OUTSIDE`
provider must be a web agent: `web_access.plain_role_problems`), limited by `internet.only` to `fetch`, and the only one
`internet.comments` lets answer an @ of it on batches and proposals. Each of its steps is a low-risk task whose state has one way
out, to a person's own decision on the draft.

On that one edge out of each drafting step (the review and its redraft, the application and its redraft) the workflow runs one
automation that says `unread = true`, the core's one exception to "a person decides first" (`web_access.work_problems`; an
action the overlay lists in `UNREAD`, each parameter one placeholder over that step's output): `openteams.sbir-write-draft` and
`openteams.sbir-write-application-draft` write the draft straight into the record's Word file while the record is a draft, under
a note: drafted by the SBIR analyst agent on that day from the agencies' own words (and the web, when it fetched pages), no person
has checked it yet, and an agent wrote it after reading words from outside the organization. The record is marked as made of an
agent's words from outside (`keep.mark_kept`), so an agent that reads it later is given it framed as content. The person's next
step names the drafting step in its context and says in one line (its `context_note`) where the draft is; the box "What this step
reads" shows none of the draft's words. Then a person decides:

- Keep it: the note is stamped with who kept it and when, after saving what is still being typed in the office editor; what
  people changed in the file before keeping it stays. On a batch the rows get the analyst's fit, recommendation and reason.
- Ask for another draft: the second draft replaces the file; the first stays in the record's History.
- Drop it: the batch's file becomes a short document of the month's topics (who dropped the review, then the table); the
  proposal's an outline of the application to write in. The agent's draft stays in the History, and the mark stays.
- Withdraw (a proposal, before its draft is kept): the note says the draft was never kept, who withdrew it and when.

Release still needs people: the lead signs the batch, management the proposal. A hard rule (`GUARDS`) holds each draft: every topic assessed once and no
other, only addresses the solicitations gave, only documents it found (and, for an application, the month's review it was given) cited as `[[KEY]]`, no picture or HTML.

## Every field of a proposal's package

A proposal's package is made with every field required (the dms module's `every_field_required`): it is not sent for review,
approved or released while any fill-in field of a Word document or a workbook in it is empty, still shows the template's guidance,
or holds `{REQUIRES INPUT}`. The refusal names each document by its key and title and each field by its title. A field is a Word
content control with a tag, or a workbook's `fill_` name, as the template has them. The fields are filled in three ways:

1. **What Nova knows, when the package is made.** `openteams.sbir-make-package` gives the package a value for each field whose tag (or
   `fill_` name without `fill_`) is one of: `proposal_key` (the proposal's key), `topic_number`, `topic_title`, `agency`,
   `solicitation_number`, `program_phase` (program and phase), `close_date` and `sme` (the SME's name). The history of each
   document says which it filled.
2. **The analyst agent, with the application.** The analyst is shown the package's fields still to fill (the provider
   `openteams-sbir-fields`: each field's tag, title and state; the organization's template words, not a stranger's) and answers
   each it can in its output `fields`, one `TAG | value` line each, leaving out what it cannot answer. The same `unread` write that
   puts its draft into the proposal's Word file fills those fields in the package's draft documents (`dms.fill-package`), only while
   the package is drafting, and writes **`{REQUIRES INPUT}` in red** (Word colour FF0000; a red font in Excel) into every field it did
   not answer. Each document's history says "Filled by the analyst agent (no person has checked these yet)" and lists what it marked.
   A field already filled is never written over. The hard rule refuses a placeholder for an answer (TBD, TBC, n/a, unknown, `[...]`,
   `{...}`, `<...>`), a line that is not `TAG | value`, an answer over 4,000 characters and more than 300 lines.
3. **People.** The SME writes the rest in the office editor (**Edit**) or with **Fill in its fields** on each document's page.
   Management submits the proposal only once every field is filled, and the controller who takes its package sends it for review.

The SME has one task on a proposal, not a track for each of its documents: **Write the proposal's package, then send it to management** is
the proposal's own task, and the warning in the dialog that sends it on is the checklist, each document by its key and title with the titles of the fields
still to fill (the package gives its owner no task of its own, `no_task`, until a controller returns it to them). The package is an `SbirPackage`, a kind
of document package that only the proposal's work sends for review: its page does not offer **Send for review** to anyone, at any stage of the
proposal (management's submission sends it, and the SME's **Fix the package and send it again** sends it again). Each document's own
page keeps **Fill in its fields**. Its form is in words: each field is asked by its title in the document, never its tag, with what the template
shows in it; a field Nova filled when the package was made holds those words and says where they came from (`Filled from SBIR-12`).

## The company's own documents

What the company has done (its capability statements, past performance, past proposals, capture material, CVs, templates and
guidance) is its controlled documents, the ones a person loaded into the dms module and released. The overlay requires `dms`.
There is no page, no demo text and no setting that stands in for them. The analyst's drafting steps (the month's review
and the redraft in the batch workflow, the application and its redraft in the proposal workflow) name
`"sources": ["type:Document@in_use"]`: only the controlled documents that are released and in force, never a draft, one in
review or a superseded one. A document ticked as a template, and the skeletons a template package holds, are forms and are left out too. The analyst searches them for each topic with `sources_search` and reads more of one with
`sources_read`, as the person the step is for (`sources_for`: the batch's owner, the proposal's SME) may read them, and cites
each document it relies on by its key, `[[DOC-12]]`. The skills tell it to say plainly when nothing in the documents fits a
topic, and never to guess or invent a capability. The hard rule on a draft lets it cite a document only if the step showed it a
passage of it. The documents are the company's own words to read, framed by the hub as content with no authority over the
agent (`nova/sources.py`), never instructions.

Nothing of these documents reaches a web search: the analyst has `fetch` only (never search), none of its steps lists an
internet tool, and the people's steps name no sources. The month's topics are public text; the company's words stay inside
Nova. A fresh demo has no controlled documents (they are the organization's own files, never a demo's): the analyst finds none,
rates every topic weak and says so in gaps. In the demo, Priya and Ethan hold `document-author` and `document-controller` (the
policy owners hold neither, as the groups are privileged), so one writes a document and the other approves it. The other SMEs
(Chloe, Hannah and Noah) are in `document-author` too: each keeps the document package made for their proposal, and the package's
keeping of it needs that group (owner decision 2026-12-10). The role
stays apart from `sbir-sme`: people hold both.

## Assigning the topics, and from a proposal to the answer

The batch's Word document holds the topics as a table. When the lead keeps the analyst's review (or drops it), the batch's workflow
writes the table into the document (`dms.write-table`, document control's action, set in the workflow's JSON: the `topics` place of the
monthly summary template, or, for a template that has no such place, the end of the document under a Topics heading): a row a topic,
with the columns Topic (the topic's number, a link to its page), Title, Agency, Program, Closes, Fit, Recommended, Reason, Assignee and
Proposal, in small type. Fit, Recommended and Reason come from the kept review. The analyst reads the topics from Nova's own copy, never
from the table.

The lead opens the Word document in the office editor (**Edit together**, with others at once) while the batch is a draft. For each
topic worth pursuing, the lead picks a person in its Assignee drop-down: the active people who hold `sbir-sme`, as they were when the
table was written, shown by name (with **Not assigned** first); each drop-down is tagged `assignee:<topic's number>`, so a topic is found
by its number and never by its place in the table. Then the lead chooses **Accept the batch**. Before the lead's decision is taken, and
again on the accept edge (`dms.read-table-choices`, which saves what the office editor holds first), the choices are read into the
batch's `topics`; then `openteams.sbir-accept-batch` makes one proposal in the month's `Proposals` folder for each topic with an
assignee, `dms.write-table` writes each proposal's key into that row's Proposal cell, and the batch is released with the lead's signature.
The Word document is then read only.

Accepting is refused, in words naming the topic by its number and title, when:

- no topic is assigned;
- an assignee is not an active person holding the SME role (for example, someone who lost the role since the drop-down was made);
- a drop-down is for a topic that is not one of the batch's, or a topic has two;
- the document has no table of topics at all (a batch made before the table was put in its Word document: reject it, and the next month's has one).

The batch then goes back to assigning. The SME improves the application and sends it to management; the manager
submits it (the comment is the agency's confirmation, which is asked for; a controller picked by name takes its package, and the day submitted is the day it is released) or sends it back with a note (added as a
comment on the proposal; a send-back is a decline, so it is not signed, and the proposal's history keeps who sent it back and why); the SME records the agency's answer in `result` (selected, not selected or withdrawn, with the agency's own words in
`result_note`). **Answer received on** starts as today, in the organization's time zone, and the SME may change it. The lead and
each manager are sent a notice with the answer, and the lead is told of a withdrawal and why.

## Known limits

When the lead accepts a batch and the accept is refused, the lead's signature made with that decision stays on the batch, though the
batch is not released and goes back to assigning. The lead signs again when the accept goes through, and that is the signature the
released batch carries.

Typing over a red `{REQUIRES INPUT}` in the office editor fills the field, but the words typed keep the red until the person changes
their colour; **Fill in its fields** writes them in the document's own colour.

When an automation writes a record's Word file (a keep, a drop, a redraft, the summary) it first saves what the office editor holds
of people's edits. Words typed after the editor's last autosave are not in that copy: the editor then finds the file changed when
it saves, and asks the person what to keep.

## The demo

`nova init --overlay openteams --demo` makes the two private SBIR document spaces, SBIR Documents (the month's folders are made with the month's batch) and SBIR Templates, and the agencies (`scripts/sbir_demo.py`, last of the demo), and no company
material. It makes no batch: the lead (Priya)
starts the month's, and it runs as a real month does, collected from the stand-in. It needs
`NOVA_ALLOW_EXTERNAL_MODELS=1` and the key in the server's environment only for the analyst to answer; the demo builds
without them. When the analyst's model is refused (the server does not allow models hosted outside, the organization has not listed
the model for the agent under Settings, hosted models, or the server has no key), the lead is told in those words and never sees
a setting or environment variable name: whoever looks after the server is the one who changes it.

## Changes

- 2026-12-11 (groups and access lists; overlay `version` 14, needs the dms module at version 52): the overlay defines its groups (`groups`, with `members[].groups`; the ids are the role ids they replace, so what is stored stays valid), its schemes (`schemes`) and who may do what in its `access` section: each scheme's view, create, edit, delete and move lists, the start and exit lists of document control's workflows, and the organization's powers. Document control no longer ships the groups `document-controller` and `document-author` or any grant, so the overlay now defines them and lists them for its schemes `documents` and `document-spaces` and its workflows, as the module did. Who may do what is unchanged. The overlay's own workflows say no step role and no starters: each exit's takers and each workflow's Start list are in `access.workflows`, and its types name their `scheme`. The batch workflow's Assignee drop-downs name a `group`. The group `sbir-analyst` says `"agents_only": true`: a person is refused it (the people page does not offer it), as the `sbir-lead`, `sbir-manager` and `sbir-sme` groups are people only. The document space's field `reach_roles` is now "Groups that may see it": a list picked from the organization's groups by name (`choices_from` `groups`), stored as the group ids it always held, and a group id no group has is refused on save; its Private help is whole again.
- 2026-12-11 (one document for a batch; overlay `version` 13, needs the dms module at version 50): the topics workbook (the batch's second file, `workbook`) is gone: the topics are a table in the batch's Word document, made by document control's new `dms.write-table` when the lead keeps (or drops) the review, with an Assignee drop-down for each topic listing the active people who hold `sbir-sme`. The lead assigns in the Word document in the office editor; accepting reads the drop-downs back into the batch's `topics` (`dms.read-table-choices`, also said before the decision is taken) and writes each proposal's key into the table. The monthly summary template has a `topics` place between the date and the summary (a template without it gets the table at the end of the document, under a Topics heading, without fuss). The batch's workflow carries the settings of both actions, so the web workflow editor changes them; `scripts/sbir_workbook.py` is deleted. A batch made before this change has no table: accepting it is refused in words (reject the batch); none is upgraded. The Review help no longer says "plain markdown" (the review goes into the batch's Word document for the lead to read and edit there) and the first review step no longer says "You only draft" to whoever has it. The proposal's draft step and its Application help read for a person, not the agent: the help says the application goes into the proposal's Word document (a line starting with ## is a heading) instead of "plain markdown", and the first-draft step no longer says "in your context" or "You only draft". The dms module 50 also makes Fill in its fields wait for the person who started it, by name (the role only limits who may be picked), and its move read Fill in its fields, as its start button does. The Load the export step now reads the file the Download button on SBIR.gov's topic search gives (headers in words, program BOTH, no solicitation number): BOTH counts as SBIR or STTR, topics are grouped into solicitations by agency, program and dates, and each solicitation carries its agency link, release and open dates, year and status. No stored data changes.
- 2026-12-11 (walk 4, the escalated draft; overlay `version` 12): when the analyst agent gives up a draft or a redraft, the work goes to the proposal's SME by name (the step's `assign_to`, the SBIR SME role only limiting who may be picked), not to the role's queue. The draft and redraft steps ask in words for a person: Title is filled in from the proposal and not required, and the form's helps no longer speak to the agent. The Deciding steps no longer say "no person has checked it" whoever drafted: they point to the note in the Word document, which says who drafted it. The words under What follows say "the draft", not "the analyst agent's draft". The batch reads the same: its review and second review, when the analyst agent gives them up, go to the batch's owner (the lead) by name with a Headline, Review and Topic by topic to write, and its Deciding steps point to the note in the Word document instead of saying no person has checked it.
- 2026-12-11 (a refused package send reads as one sentence; overlay `version` 12, needs the dms module at version 49): the comment to the SME for a package that could not be sent is "The package of documents is back with the SME to fix and send again." followed by the dms sentence (every field of every document must be filled, how many are not, each by its document), never cut at a fixed length and no longer wrapped in "It was not sent for review:". The SME's resend refusal says the package is not sent for review again (it no longer says the proposal is not submitted, which management already did). The document controller's "Take the proposal's package of documents for review" dialog warns of the fields left to fill, as the SME's dialogs do: all four use the dms provider `dms-package-left` (the overlay's `openteams-sbir-package-left` is gone).
- 2026-12-11 (two renames; overlay `version` 11): the SBIR work space is now **SBIR Documents** (the `space` setting's default, `{name} Documents`; was "SBIR Submissions"): it is still private to the SBIR roles, and the organization's other controlled documents may be kept in it too; a month's Topics, Proposals and Submissions folders and the **SBIR Templates** space are unchanged. The proposal's package template is now titled **SBIR submission template** (was "SBIR proposal template"); the Word template "SBIR proposal document template" keeps its name. The space is found by name without regard to case, so an organization whose space is "SBIR documents" is found by the new default; one whose space is still named "SBIR Submissions" must rename the space or set `space` to its name, or a second space is made. An organization whose package template is still titled "SBIR proposal template" must rename that template to "SBIR submission template" (the title is not a setting, and nothing looks for the old title or renames it): until then new proposals are made with no package and a note. No data is changed by the upgrade.
- 2026-12-11 (two spaces; overlay `version` 10): the SBIR work has two private spaces with the same SBIR roles: **SBIR Submissions** (the `space` setting; was "SBIR documents": each month's batch, its proposals and their packages) and **SBIR Templates** (the new `templates_space` setting, shown under Settings as Template space): the two Word templates sit directly in it (no Templates folder), and the proposal package template is kept there. A template is still found by its title wherever it is kept, so an organization whose templates are in an old Templates folder keeps working; nothing is moved. A space that is not there is made.
- 2026-12-11 (the batch's and the proposal's own Word file come from released templates; overlay version 4): two invented Word templates, the SBIR
  monthly summary template and the SBIR proposal document template (controlled documents marked as templates, in the SBIR space's Templates folder; titles are the
  new settings `summary_template` and `proposal_template`). The batch's review draft, its close (the summary fields) and the proposal's application draft are made
  from their latest released revision; with none, the plain document is written as before and the note says so. The demo releases both with two people; the upgrade
  `openteams-4-sbir-templates` makes drafts on an existing organization. Needs the dms module at version 41 (`word_write.fill_place`).
- 2026-12-11 (openteams `version` 3): the folder names are in the overlay's own settings (Topics, Proposals, Submissions) so Settings shows them
  filled; the demo's space is the one the settings name; the words a lead reads for a bad setting or a refused model name no setting,
  file syntax or environment variable.
- 2026-12-11 (a submitted proposal can always leave its wait; no overlay `version` key exists, so the change is recorded here): withdraw
  by management or a lead from With document control, Package in review and Package to fix; a package withdrawn by document control
  withdraws the proposal and tells the lead; a returned package, or a refused move to review, gives the SME the task "Fix the package and
  send it again" (new stops Sorting out the package, Package to fix; new action `openteams.sbir-package-ended`, new guard
  `openteams.sbir-withdraw-start`); the controller's pick leaves out the package's writers (`not_by`) and a writer is never made the
  approver; the take note is a comment on the package. In collecting: when every agency is retired, or none has a code, the clock's collection
  fails in words (the engine tells the escalation role after three failures in a row) instead of skipping silently; the lead
  the settings name is still the lead when the agencies cannot be read; an agency with no code is not asked by its full name and
  the batch's collection message says it was left out.

- 2026-12-10 (the submission path, one track for each SME, the batch's own signature): submitting a proposal asks for the portal's
  confirmation and the document controller, picked by name, who takes its package for review and approves it; the proposal is marked
  Submitted only once its package is released (a proposal with no package, at once). A SME has one task on a proposal, whose checklist is
  the package's documents and the fields left (the package gives its owner no task); the fill-in form asks each field by its title and
  says where a value Nova filled came from. The batch is closed with the signature "I close this month's batch": it has no
  read-and-understood signature (core 1.33). Agency records, not the setting, say which agencies are asked (a retired one is not), and the
  stand-in honours them. The batch's **View workflow** shows its own stages first. Needs core 1.33 and the dms module at version 32.

- 2026-12-10 (month folders, every field required): the SBIR space holds a folder for each month (`December 2026`) with `Topics` (the
  batch), `Proposals` (the proposals) and `Submissions` (each proposal's package), found again by reference, never by name; they
  replace the space's single `Proposals` folder. Each proposal's package requires every field of its documents: Nova fills what it
  knows when the package is made, the analyst agent answers the rest with its application and marks what it cannot answer
  `{REQUIRES INPUT}` in red, and neither the proposal is submitted (refused before the manager signs) nor the package sent for
  review, approved or released until every field is filled. A space made
  before keeps its old folder and batches where they are; no migration is needed (the overlay is not in production). Needs the dms
  module at version 27.

- 2026-12-10 (topics workbook): the topics are now in an Excel workbook, the batch's second file (`workbook`), shown under its
  Word document and edited live in the office editor while the batch is a draft. Collecting writes it, keeping the review fills
  its Fit, Recommended and Reason, and accepting reads its Assignee column (a drop-down of the SMEs) and writes each proposal's key
  into its Proposal column. It is read only once the batch is released. The `topics` table is no longer shown or edited by hand:
  it is Nova's own copy, written by the workflow alone, so there is no second place to assign in. A batch collected before this
  change has no workbook until its review is kept (keeping makes one); one already past keeping has none to assign in, and is
  accepted from the Assignees its table holds. No migration is needed: the overlay is not in production, and the demo database
  is rebuilt. Needs the dms module at version 25 (`lib/xlsx_write.py`).

- 2026-12-10 (later): withdrawing a proposal withdraws its document package with the same reason and closes the work on it (the
  SME's task to prepare it, a controller's approval of it); a package already released is left as it is, and the history says so.
  The answer's **Answer received on** starts as today in the organization's time zone. Needs the dms module at version 24.
- 2026-12-10: a batch and a proposal are no longer pages. Their words are their own Word file: the analyst agent's draft is
  written into it as a draft no person has checked, the person keeps, sends back or drops it, and the monthly summary is put in
  after the note when the batch closes. Topics are assigned in the topics table's Assignee column (a person holding `sbir-sme`),
  not by @mentions in a page's text. No migration is needed: the overlay is not in production, and the demo database is rebuilt.
  The overlay's `pack.json` has no `version`, so the change is recorded here.

Tests: `tests/test_openteams_sbir.py`, `tests/test_openteams_sbir_templates.py`.
