"""Keyword pass of the relevance filter (docs/PIPELINE.md, "Relevance filter").

An item passes when it meets all three tests:
  place      a European country, or a tracked project/developer/site, or a tracked design (design news counts anywhere)
  technology an SMR term, or a tracked project, design or vendor; large-reactor-only stories fail
  step       a concrete-step word
Each decision carries a plain reason, written to the run log. Items that pass go on to the model pass.
"""
import re

from vocab import LARGE_ONLY, OUT_TERMS, SMR_TERMS, STEP_TERMS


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

    @staticmethod
    def _hits(rxs, text):
        return [w for w, r in rxs if r.search(text)]

    def screen(self, item):
        text = " ".join([item.get("title") or "", item.get("summary") or ""])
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
