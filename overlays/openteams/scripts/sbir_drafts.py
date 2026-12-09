"""Model-free agents: ``STANDINS["openteams-sbir-review"]`` and ``["openteams-sbir-application"]``, so the tests and a demo run with no model. They
write a draft from what the step was shown (the topics' text and the company's pages) by counting the words a topic and a page
share: a plain, honest scripted draft that says it was written without a model, built to pass the same hard rules a model's must."""

import re

STOP = set("""about above after again against allow also another around because before being between both cannot could
during each every first from further have having into itself might more most must other over phase project projects provide
proposals proposal research should since some such than that their them then there these they this those through under until
using very what when where which while will with within without would your invented sample demo client clients company
pages topic topics agency text laboratory laboratories release content small builds tests written later early""".split())
TOPIC = re.compile(r"^TOPIC (.+?): (.*)$", re.M)
STRONG, POSSIBLE = 9, 4   # words shared with the best page: from these a topic reads as a strong or a possible fit
LINK = re.compile(r"^Link: (\S+)", re.M)


def _words(text: str) -> set:
    return {w for w in re.findall(r"[a-z][a-z\-]{4,}", str(text or "").lower()) if w not in STOP}


def _topics(ctx) -> list[dict]:
    """The topics the step was shown: number, title, and the words of the block that follows its heading."""
    shown = ((ctx.get("context") or {}).get("provider:openteams-sbir-batch") or (ctx.get("context") or {}).get("provider:openteams-sbir-topic") or {})
    text = str(shown.get("topics") or shown.get("topic") or "")
    marks = list(TOPIC.finditer(text))
    out = []
    for i, m in enumerate(marks):
        block = text[m.end(): marks[i + 1].start() if i + 1 < len(marks) else len(text)]
        link = LINK.search(block)
        out.append({"number": m.group(1).strip(), "title": m.group(2).strip(), "text": f"{m.group(2)} {block}",
                    "link": link.group(1) if link else ""})
    return out


def _pages(ctx) -> list[dict]:
    got = ((ctx.get("context") or {}).get("provider:openteams-sbir-pages") or {})
    return [p for p in got.get("pages") or [] if isinstance(p, dict)]


def _score(topic: dict, pages: list[dict]) -> tuple[int, dict | None, list[str]]:
    mine = _words(topic["text"])
    best, shared, hit = 0, [], None
    for p in pages:
        common = sorted(mine & _words(p.get("text")))
        if len(common) > best:
            best, shared, hit = len(common), common, p
    return best, hit, shared


DOC_KEY = re.compile(r"\[\[([A-Z][A-Z0-9]*-\d+)\]\]")


def _documents(ctx) -> list[str]:
    """The controlled documents the step searched (``sources:results`` in its context, as the runner put them): their keys,
    in the order they came, at most three."""
    got = (ctx.get("context") or {}).get("sources:results") or []
    keys = [k for r in got if isinstance(r, dict) and r.get("tool") == "sources_search" and not r.get("error")
            for k in DOC_KEY.findall(str(r.get("text") or ""))]
    return list(dict.fromkeys(keys))[:3]


def research_standin(ctx):
    """The stand-in's reading before it drafts: one search of the controlled documents for past proposals and guidance, then
    done (the model-free analyst's own use of ``sources_search``)."""
    rounds = [r for r in ctx.get("rounds") or [] if r.get("role") == "results"]
    if "sources_search" in (ctx.get("tools") or []) and not rounds:
        return {"calls": [{"name": "sources_search", "args": {"query": "past proposals capture material guidance"}}]}
    return {"text": "I have read what the documents say."}


def review_standin(ctx):
    """A review, scripted: each topic's fit from the words it shares with the best of the company's pages (strong from six,
    possible from three), recommended when strong."""
    topics, pages, docs = _topics(ctx), _pages(ctx), _documents(ctx)
    if not topics:
        return {"answer": {}, "escalate": True, "reason": "no topics were shown, so there is nothing to review"}
    lines, sections, strong = [], [], []
    for t in topics:
        n, page, shared = _score(t, pages)
        fit = "strong" if n >= STRONG else "possible" if n >= POSSIBLE else "weak"
        cite = f" See [[{page['key']}]]." if page and n >= POSSIBLE else ""
        why = (f"the topic and the page {page.get('title')} share {n} key words ({', '.join(shared[:6])})." if page and n
               else "none of the company's pages shows work like this.")
        lines.append(f"{t['number']} | {fit} | {'yes' if fit == 'strong' else 'no'} | {why[0].upper()}{why[1:]}"[:600])
        if fit == "strong":
            strong.append(t["number"])
        sections.append(f"### {t['number']}: {t['title']}\n\nFit: {fit}. The topic's text and the company's pages {why}{cite}"
                        + (f"\n\nTopic page: {t['link']}" if t["link"] else ""))
    gaps = ("Written without a model (a demo's stand-in): the fit counts shared words and reads no further."
            + (" No company page was given, so every topic reads as weak." if not pages else ""))
    body = (f"This month holds {len(topics)} new topic(s); {len(strong)} fit the company's own pages strongly"
            f"{': ' + ', '.join(strong) if strong else ''}.\n\n## Topics\n\n" + "\n\n".join(sections)
            + "\n\n## Recommendation\n\n" + (f"Write proposals for {', '.join(strong)}." if strong else "None of the topics is a strong fit this month.")
            + (("\n\n## Controlled documents\n\nPast proposals and guidance found among the controlled documents: "
                + ", ".join(f"[[{k}]]" for k in docs) + ".") if docs else ""))
    return {"answer": {"title": f"{len(topics)} new topics, {len(strong)} worth a proposal", "body": body, "assessments": lines, "gaps": gaps},
            "reason": "written from the words the topics and the pages share"}


def application_standin(ctx):
    """An application, scripted, following the proposal outline: the topic's own words for the objectives, the pages that share
    the most words for the capability, requirements taken from its sentences that say must, shall or require."""
    topics, pages, docs = _topics(ctx), _pages(ctx), _documents(ctx)
    if not topics:
        return {"answer": {}, "escalate": True, "reason": "no topic was shown, so there is nothing to draft from"}
    t = topics[0]
    ranked = sorted(((len(_words(t["text"]) & _words(p.get("text"))), p) for p in pages), key=lambda x: -x[0])
    cited = [p for n, p in ranked if n >= 2][:3]
    needs = [s.strip() for s in re.split(r"(?<=[.!?])\s+", t["text"]) if re.search(r"\b(must|shall|should|require|required|asks?)\b", s, re.I)][:6]
    first = " ".join(re.split(r"(?<=[.!?])\s+", t["text"].split("Description:", 1)[-1].strip())[:2])[:600]
    body = (f"## Technical objectives\n\nRespond to topic {t['number']}, {t['title']}. {first}\n\n"
            "## Approach and work plan\n\n1. Confirm the requirements with the agency's technical contact.\n"
            "2. Build a first working version against one real case.\n3. Test it against the case and fix what the test shows.\n"
            "4. Report the results and a plan for the next phase.\n\n"
            "## Relevant capability and past performance\n\n"
            + ("\n".join(f"- {p.get('title') or p['key']} [[{p['key']}]]" for p in cited) if cited
               else "- [to be confirmed: no company page matches this topic closely]")
            + ("\n" + "\n".join(f"- Past proposal or guidance in the controlled documents [[{k}]]" for k in docs) if docs else "")
            + "\n\n## Team\n\n- A principal investigator who has led similar work\n- An engineer for the build\n- A reviewer for the tests\n\n"
            "## Compliance checklist\n\n" + ("\n".join(f"- [ ] {s}" for s in needs) if needs else "- [ ] [to be confirmed from the solicitation]")
            + "\n\n## Open questions\n\n- Names, costs and dates are to be confirmed by the subject-matter expert.\n"
            + (f"\nTopic page: {t['link']}\n" if t["link"] else ""))
    return {"answer": {"title": f"Application for {t['number']}", "body": body,
                       "gaps": "Written without a model (a demo's stand-in): a scripted outline from the topic's own words and the pages that share the most words with it."},
            "reason": "written from the topic and the company's pages"}
