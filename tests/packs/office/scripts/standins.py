"""Northwind Consulting: a stand-in answer. Nothing here is medical."""


def standin_report_prep(ctx):
    entries = [r for r in ctx["context"].get("record:work", []) if r.get("resourceType") == "TimeEntry"]
    if not entries:
        return {"answer": {}, "escalate": True, "reason": "no time entries on file"}
    total = sum(float(s.get("amount", 0)) for s in entries)
    return {"answer": {"hours": total, "summary": f"{len(entries)} entry(ies), total hours {total:.2f}"},
            "reason": "added up the time entries"}


STANDINS = {"office-report-prep": standin_report_prep}
