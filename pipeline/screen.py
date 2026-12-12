"""Keyword pass of the relevance filter (docs/PIPELINE.md, "Relevance filter").

An item passes when it meets all three tests:
  place      a European country, or a tracked project/developer/site, or a tracked design (design news counts anywhere)
  technology an SMR term, or a tracked project, design or vendor; large-reactor-only stories fail
  step       a concrete-step word
Each decision carries a plain reason, written to the run log. Items that pass go on to the model pass.

Second look on full text: a feed summary can leave out the key words. An item that failed on headline and
summary but looks like nuclear news (NUCLEAR_HINT) gets its article fetched and screened again on the full
body text. Items failed for an out-of-scope topic are not given a second look. See second_look().
"""
import re

NUCLEAR_HINT = ["nuclear", "reactor", "reactors", "atomic", "SMR", "SMRs", "uranium", "fission", "radiation",
                "jądrow", "jadern", "nucléaire", "kärnkraft", "ydinvoima", "nucleare", "nuclear-powered"]
SECOND_LOOK_CAP = 40  # most article fetches per run for the second look
SECOND_LOOK_SKIP = ("Out of scope topic",)

from vocab import LARGE_ONLY, OUT_TERMS, POLICY_TERMS, SMR_TERMS, STEP_TERMS


def _rx(words):
    # whole-word, case-sensitive for short acronyms (SMR, EU, UK), case-insensitive otherwise
    out = []
    for w in sorted(set(words), key=len, reverse=True):
        flags = 0 if (w.isupper() and len(w) <= 4) else re.I
        out.append((w, re.compile(r"(?<![\w-])" + re.escape(w) + r"(?![\w-])", flags)))
    return out


class Screener:
    def __init__(self, vocab):
        self.entities = vocab["entities"]
        self.ent_rx = _rx(self.entities.keys())
        self.country_rx = [(c, _rx(ws)) for c, ws in vocab["europe"].items()]
        self.smr_rx = _rx(SMR_TERMS)
        self.large_rx = _rx(LARGE_ONLY)
        self.step_rx = _rx(STEP_TERMS)
        self.out_rx = _rx(OUT_TERMS)
        self.pol_rx = _rx(POLICY_TERMS)
        self.nuc_rx = _rx(["nuclear"])

    @staticmethod
    def _hits(rxs, text):
        return [w for w, r in rxs if r.search(text)]

    def screen(self, item, extra_text=""):
        text = " ".join([item.get("title") or "", item.get("summary") or "", extra_text or ""])
        ents = self._hits(self.ent_rx, text)
        matched = sorted({tuple(x) for e in ents for x in self.entities[e]})
        designs = [m for m in matched if m[0] == "design"]
        projects = [m for m in matched if m[0] == "project"]
        countries = [c for c, rx in self.country_rx if self._hits(rx, text)]
        smr = self._hits(self.smr_rx, text)
        large = self._hits(self.large_rx, text)
        steps = self._hits(self.step_rx, text)
        out = self._hits(self.out_rx, text)

        res = {"countries": countries, "matches": [f"{k}:{i}" for k, i in matched], "smr_terms": smr, "steps": steps}
        vendors = [m for m in matched if m[0] == "vendor"]
        if out and not (smr or designs):
            return dict(res, decision="out", reason="Out of scope topic: " + ", ".join(out))
        tech = bool(smr or designs or projects)  # a tracked project is in scope even before it picks a design
        policy = self._hits(self.pol_rx, text) if countries and self._hits(self.nuc_rx, text) else []
        if not tech and policy:  # national nuclear policy in a European country: feeds the Policy sheet
            return dict(res, decision="pass", reason="Nuclear policy, " + ", ".join(countries[:3]) + ": " + ", ".join(policy[:3]))
        if not tech:
            if large:
                return dict(res, decision="out", reason="Large reactor only: " + ", ".join(large))
            return dict(res, decision="out", reason="No SMR term, tracked project or tracked design")
        place = bool(countries or projects or designs or (vendors and smr))
        if not place:
            return dict(res, decision="out", reason="Not about Europe or a tracked design")
        if not steps:
            return dict(res, decision="out", reason="No concrete step (agreement, filing, permit, funding, site, decision)")
        why = []
        if projects:
            why.append("tracked project")
        if designs:
            why.append("tracked design")
        if countries and not projects:
            why.append("European country: " + ", ".join(countries[:3]))
        if smr and not designs:
            why.append("SMR term")
        return dict(res, decision="pass", reason="; ".join(why) + "; step: " + ", ".join(steps[:3]))


def _hint(text):
    return any(re.search(r"(?<![\w-])" + re.escape(w), text, 0 if w.isupper() else re.I) for w in NUCLEAR_HINT)


def second_look(items, screener, fetch_article, cap=SECOND_LOOK_CAP):
    """Screens near misses again on the full article text. Items that pass keep the text in `_article`
    (used by the model pass, never written to the run log). Returns the number of articles fetched."""
    cands = [i for i in items if i["screen"]["decision"] == "out" and not i.get("page_change")
             and not i["screen"]["reason"].startswith(SECOND_LOOK_SKIP)
             and _hint(" ".join([i.get("title") or "", i.get("summary") or ""]))]
    # items already partly matching go first, so the cap drops the weakest leads
    cands.sort(key=lambda i: -(len(i["screen"]["matches"]) * 2 + len(i["screen"]["countries"])
                               + len(i["screen"]["smr_terms"]) + len(i["screen"]["steps"])))
    n = 0
    for it in cands[:cap]:
        text = fetch_article(it["url"])
        n += 1
        if not text:
            it["screen"]["second_look"] = "article could not be fetched"
            continue
        res = screener.screen(it, text)
        if res["decision"] == "pass":
            res["reason"] = "Full text: " + res["reason"]
            res["first_look"] = it["screen"]["reason"]
            it["screen"] = res
            it["_article"] = text
        else:
            it["screen"]["second_look"] = "full text: " + res["reason"]
    for it in cands[cap:]:
        it["screen"]["second_look"] = "skipped: over the per-run cap"
    return n
