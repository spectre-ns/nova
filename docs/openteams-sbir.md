# SBIR in the openteams overlay

The openteams overlay (`overlays/openteams`) is for now document control, its SBIR work and the agencies the topics come from, and nothing else (project management, relationships and the github connector were left out of it; the tests keep the organization with them in `tests/packs/openteams-full`). It runs its SBIR work itself, on top of the document control module: it checks the US
government's open SBIR and STTR solicitations once a month, has an analyst agent measure each new topic against what the
company has already done, and walks the topics a person picks through proposal, review and submission to the agency's
answer. It is the overlay's own: its types, workflows, skills, views, roles, data class and code are files of the overlay
(`types/`, `workflows/`, `skills/`, `views/`, `scripts/`, `pack.json`), not a module's, and the overlay requires document control (`dms`)
and nothing else for it. Another organization that wants the same copies the files into its own overlay and changes the
settings. The code is the overlay's `scripts/sbir_*.py`, held to the same review as a module's (docs/overlays.md, "Code of
its own: `scripts/`"); the three `openteams-sbir-` workflows are the organization's, changed through change control.

## What it holds

| What | Is |
|---|---|
| SBIR batch (`SbirBatch`, key `SBIRB`), a kind of the core's `Page`, owned by a document space or a document folder | "SBIR topics: December 2026": one month's new topics (a table, one row a topic), who leads the review, the page itself (the kept review, ending with the table where the topics are assigned) and how the month ended. Collecting topics, Waiting for the export, Being reviewed, Being redrafted, Assigning topics, Closed |
| SBIR proposal (`SbirProposal`, key `SBIR`), a kind of `Page`, owned by its batch | The proposal for one topic, a page under its batch: its SME, the application (its own body), its manager, when it was submitted and the agency's answer. Drafting, Being redrafted, SME review, Management review, Submitted, then Selected for award, Not selected or Withdrawn |
| `openteams-sbir-monthly` | The clock opens the month's batch on the first (a lead may also start it by hand; a second batch in a month is refused, in words) |
| `openteams-sbir-batch` | Collecting, the analyst's review, the lead keeping it, the lead assigning the topics on the batch's page and accepting the batch (a proposal for each assigned topic) or rejecting it |
| `openteams-sbir-proposal` | The analyst's application draft, the SME keeping it on the proposal's page, SME review, management review (send back with a note that becomes a comment, or submit), the agency's answer, withdrawal |
| `sbir-lead`, `sbir-manager`, `sbir-sme` | The people's roles. They read and write the class `sbir`; give them to people only |
| `sbir-analyst`, `openteams-sbir-review`, `openteams-sbir-application` | The agent's role and skills. The role reads the controlled documents and nothing of a batch or a proposal |
| `openteams-sbir-batches`, `openteams-sbir-proposals` | The views of each |
| Agency (`Agency`, key `AGY`), a kind of the core's `Subject` | The agency a solicitation comes from (name; code: DOE, NSF, NASA), the one thing the organization's work is about, as every organization names one. The demo makes one for each code `organization.sbir.agencies` lists, and a proposal links to its agency (`agency_record`) when its topic's agency matches one by name or code, and leaves it blank when none does |

The batch and each proposal are kinds of `Page` with their own class, states and workflow: they sit in the document spaces'
tree beside folders and documents (the navigator draws them there) and link to them by title, and the document spaces' owners
are said on them (`"owner": ["DocumentSpace", "DocumentFolder"]` on a batch, `"owner": "SbirBatch"` on a proposal). A batch is
at the top of the SBIR document space, and its proposals are under it. Everyone who reads documents sees the SBIR document
space; only someone who may read the class `sbir` (the lead, managers and SMEs) sees the batches and proposals in it, in the
tree, in a search, in a title link or by key.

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
      "space": "SBIR documents"
    }
  }
}
```

- `name` begins each batch's title; `space` is the document space (name or key) each month's batch goes in, made when it is not there; it is the space the batches' packages are kept in (`SBIR documents` is what the workflows' `into` names).
- Document packages are not a setting. The start edge of `openteams-sbir-batch` and of `openteams-sbir-proposal` runs the document control
  module's `dms.make-package` with params that say what is made, where and for whom: the batch's from the Template "SBIR monthly batch" into
  `SBIR documents/Monthly reviews`, held by the batch's keeper; the proposal's from "SBIR proposal template" into `SBIR documents/Proposals`,
  held by its SME (with none, whoever started the run); each is named in the record's `package`, and a package that cannot be made leaves a
  `package_note` that says why (a template that is not there or not released, a space or folder that is not there) and the work goes on. To
  change any of it, change the params in the workflow. The demo makes the space and its two folders.
- The batch's package holds a "Monthly summary" (a Word document with four fill-in fields: `month`, `topic_count`, `programs`, `summary`).
  Each edge of `openteams-sbir-batch` that closes the batch (accept, reject, no topics found, closed without topics) runs `openteams.sbir-fill-summary`,
  which fills it through document control's `dms.fill-document`: the month in words, the number of topics, their programs, and two or three
  sentences made only of what people decided (who kept or dropped the review and their note, who was given which topic by proposal key, or who
  rejected the batch and why) with the number of topics the analyst recommended. The analyst's own words are never copied into it. With no
  package or no such document, or if the fill is refused, the batch still closes and the run says why nothing was filled.
- `stand_in`: true in a demo (no call is made; the overlay makes invented topics numbered `DEMO`).
- `lead`: who keeps each month's review (a person holding `sbir-lead`). There is no setting for what the company has done:
  the analyst draws on the company's controlled documents (below).

## Where the topics come from

Once a minute the clock work (`openteams.sbir-collect`, outside any database transaction) takes the oldest batch that is
waiting and asks SBIR.gov's public API (`/solicitations?open=1`, no key) for one page for one agency, until every agency is
done. Only the solicitations of the programs the organization follows are kept, and of those the topics that name one of its
`keywords`; a topic an earlier batch holds is left out, and a batch holds at most `max_topics`. A failed read is counted on the
batch and waited out (5 minutes, then 30); after three in a row, or three days with nothing read, the batch says why and the
lead attaches the month's export (JSON in the API's shape, or a CSV) and chooses Load the export. Each batch says what it was
narrowed by and how many topics it left out.

## The agent only drafts

A solicitation's words were written by strangers. The analyst reads them only through the overlay's providers
(`openteams-sbir-batch`, `-topic` and `-kept-review`, listed in the literal `OUTSIDE` of `scripts/sbir_hooks.py`), framed as untrusted,
and has no grant on a batch or a proposal. The agent is one of `internet.agents` (an agent whose role reads an `OUTSIDE`
provider must be a web agent: `web_access.plain_role_problems`), limited by `internet.only` to `fetch`, and the only one
`internet.comments` lets answer an @ of it on the review and application pages. Each of its steps is a low-risk task whose
state has one way out, to a person's own decision that shows the draft. Only that decision writes anything: the lead keeps
the review (written as the batch's own body, marked as made of an agent's words from outside), asks for one more draft, or
drops it; the SME does the same with the application. A hard rule (`GUARDS`) holds each draft: every topic assessed once and no
other, only addresses the solicitations gave, only documents it found (and, for an application, the month's review it was given) cited as `[[KEY]]`, no picture or HTML.

## The company's own documents

What the company has done (its capability statements, past performance, past proposals, capture material, CVs, templates and
guidance) is its controlled documents, the ones a person loaded into the dms module and released. The overlay requires `dms`.
There is no page, no demo text and no setting that stands in for them. The analyst's drafting steps (the month's review
and the redraft in the batch workflow, the application and its redraft in the proposal workflow) name
`"sources": ["type:Document@in_use"]`: only the controlled documents that are released and in force, never a draft, one in
review or a superseded one. The analyst searches them for each topic with `sources_search` and reads more of one with
`sources_read`, as the person the step is for (`sources_for`: the batch's keeper, the proposal's SME) may read them, and cites
each document it relies on by its key, `[[DOC-12]]`. The skills tell it to say plainly when nothing in the documents fits a
topic, and never to guess or invent a capability. The hard rule on a draft lets it cite a document only if the step showed it a
passage of it. The documents are the company's own words to read, framed by the hub as content with no authority over the
agent (`nova/sources.py`), never instructions.

Nothing of these documents reaches a web search: the analyst has `fetch` only (never search), none of its steps lists an
internet tool, and the people's steps name no sources. The month's topics are public text; the company's words stay inside
Nova. A fresh demo has no controlled documents (they are the organization's own files, never a demo's): the analyst finds none,
rates every topic weak and says so in gaps. In the demo, Priya and Ethan hold `document-author` and `document-controller` (the
policy owners hold neither, as the roles are privileged), so one writes a document and the other approves it. The other SMEs
(Chloe, Hannah and Noah) hold `document-author` too: each keeps the document package made for their proposal, and the package's
first task (prepare the documents) goes to its keeper only when the keeper holds that role (owner decision 2026-12-10). The role
stays apart from `sbir-sme`: people hold both.

## Assigning the topics, and from a proposal to the answer

The lead types an `@person` in the Assignee of each topic worth pursuing in the table on the batch's page and chooses **Accept
the batch** (`openteams.sbir-accept-batch`): it reads the page as it stands, makes one proposal for each row whose Assignee is
an active `sbir-sme`, writes the proposals' keys back as a Proposal column and closes the batch (sealed, its page too). It is
refused, in words naming the row, when no topic is assigned, an assignee is not an SME, a row names a topic that is not in the
batch, or a topic is assigned twice. The SME improves the application and sends it to management; the manager submits it or sends
it back with a note (added as a comment on the proposal); the SME records the agency's answer (the ids stay `accepted` and
`rejected`, the words are the agency's own). The lead and each manager are sent a notice with the answer, and the lead is told
of a withdrawal and why.

## The demo

`nova init --overlay openteams --demo` makes the SBIR document space (with its folders Monthly reviews and Proposals) and the agencies (`scripts/sbir_demo.py`, last of the demo), and no company
material. It makes no batch: the lead (Priya)
starts the month's, and it runs as a real month does, collected from the stand-in. It needs
`NOVA_ALLOW_EXTERNAL_MODELS=1` and the key in the server's environment only for the analyst to answer; the demo builds
without them.

Tests: `tests/test_openteams_sbir.py`.
