"""Builds the screening vocabulary from the workbook, so the filter always knows every
tracked project, developer, site, design and vendor without a hand-kept list.

See docs/PIPELINE.md, section "Relevance filter".
"""
import os
import re

from openpyxl import load_workbook

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
XLSX = os.path.join(ROOT, "SMR_Pipeline_Tracker_data.xlsx")

# Place test: Europe = EU members, UK, Norway, Switzerland, Ukraine, Western Balkans, Turkey (decided 12 Dec 2026).
EUROPE = {
    "Austria": ["Austria", "Austrian"], "Belgium": ["Belgium", "Belgian"], "Bulgaria": ["Bulgaria", "Bulgarian"],
    "Croatia": ["Croatia", "Croatian"], "Cyprus": ["Cyprus", "Cypriot"], "Czechia": ["Czechia", "Czech"],
    "Denmark": ["Denmark", "Danish"], "Estonia": ["Estonia", "Estonian"], "Finland": ["Finland", "Finnish"],
    "France": ["France", "French"], "Germany": ["Germany", "German"], "Greece": ["Greece", "Greek"],
    "Hungary": ["Hungary", "Hungarian"], "Ireland": ["Ireland", "Irish"], "Italy": ["Italy", "Italian"],
    "Latvia": ["Latvia", "Latvian"], "Lithuania": ["Lithuania", "Lithuanian"], "Luxembourg": ["Luxembourg"],
    "Malta": ["Malta", "Maltese"], "Netherlands": ["Netherlands", "Dutch"], "Poland": ["Poland", "Polish"],
    "Portugal": ["Portugal", "Portuguese"], "Romania": ["Romania", "Romanian"], "Slovakia": ["Slovakia", "Slovak"],
    "Slovenia": ["Slovenia", "Slovenian"], "Spain": ["Spain", "Spanish"], "Sweden": ["Sweden", "Swedish"],
    "United Kingdom": ["United Kingdom", "UK", "Britain", "British", "England", "Scotland", "Wales", "Welsh"],
    "Norway": ["Norway", "Norwegian"], "Switzerland": ["Switzerland", "Swiss"], "Ukraine": ["Ukraine", "Ukrainian"],
    "Serbia": ["Serbia", "Serbian"], "Bosnia and Herzegovina": ["Bosnia"], "Montenegro": ["Montenegro"],
    "North Macedonia": ["North Macedonia"], "Albania": ["Albania", "Albanian"], "Kosovo": ["Kosovo"],
    "Moldova": ["Moldova"], "Turkey": ["Turkey", "Türkiye", "Turkish"], "Europe": ["Europe", "European", "EU"],
}

# Technology test: words that mark an SMR or advanced reactor story.
SMR_TERMS = [
    "small modular reactor", "small modular reactors", "SMR", "SMRs", "microreactor", "micro-reactor",
    "micro reactor", "advanced reactor", "advanced modular reactor", "AMR", "modular reactor",
    "Generation IV", "Gen IV", "lead-cooled", "molten salt", "sodium-cooled", "high-temperature gas",
    "HTGR", "heating reactor", "district heating reactor",
]

# Large reactors: a story about these alone is out of scope (unless a source calls it an SMR).
LARGE_ONLY = ["EPR", "EPR2", "AP1000", "APR1400", "APR-1400", "Hualong", "VVER-1200", "VVER-1000",
              "ABWR", "EU-APR", "large reactor", "gigawatt-scale"]

# Concrete-step words. A story needs at least one to count as a dated step.
STEP_TERMS = [
    "signed", "agreement", "memorandum", "MoU", "letter of intent", "contract", "selected", "chose", "chosen",
    "applied", "application", "submitted", "filed", "licence", "license", "permit", "approval", "approved",
    "authorisation", "authorization", "decision in principle", "environmental impact", "EIA", "site",
    "funding", "grant", "loan", "state aid", "investment decision", "FID", "construction", "first concrete",
    "joint venture", "JV", "feasibility", "pre-licensing", "generic design assessment", "GDA", "safety options",
    "review", "ended", "terminated", "withdrew", "cancelled", "suspended", "halted", "paused",
]

# National policy words. A European nuclear story with one of these passes as a policy story even
# without an SMR term (large-reactor support schemes and nuclear laws shape the SMR market too).
POLICY_TERMS = [
    "nuclear law", "nuclear act", "atomic act", "atomic law", "nuclear bill", "enabling law", "legislation",
    "parliament", "phase-out", "phase out", "moratorium", "ban on nuclear", "nuclear ban", "referendum",
    "state aid", "contract for difference", "CfD", "regulated asset base", "RAB", "state loan",
    "energy strategy", "energy policy", "nuclear strategy", "nuclear programme", "roadmap", "national plan",
    "coalition agreement", "government decided", "cabinet approved",
]

# Out of scope even when the words above appear (see the relevance filter table).
OUT_TERMS = ["fusion", "tokamak", "stellarator", "uranium mining", "uranium price", "decommissioning only"]


def _clean(v):
    return str(v).strip() if v not in (None, "") else ""


def _split_names(v):
    """Split a developer field such as 'Halden Kjernekraft (Norsk Kjernekraft 40%, Østfold Energi 40%)'."""
    v = _clean(v)
    if not v:
        return []
    parts = re.split(r"[(),;/]| with | and |, ", v)
    out = []
    for p in parts:
        p = re.sub(r"\d+%|\bAS\b|\bAB\b|\bplc\b|\bSA\b|\bLtd\b", "", p).strip(" .-")
        if len(p) >= 4 and p.lower() not in {"none", "not named", "state-owned", "the", "group"}:
            out.append(p)
    return out


def load_vocab(xlsx=XLSX):
    wb = load_workbook(xlsx, read_only=True, data_only=True)

    def rows(name):
        it = wb[name].iter_rows(values_only=True)
        hdr = [h for h in next(it)]
        return [dict(zip(hdr, r)) for r in it if any(c not in (None, "") for c in r)]

    entities = {}  # surface name -> list of (kind, id)

    def add(name, kind, rid):
        name = re.sub(r"^(with|and)\s+|\s+(first|Group|majority)$", "", _clean(name)).strip()
        if len(name) < 3 or len(name.split()) > 5:
            return
        entities.setdefault(name, set()).add((kind, rid))

    for p in rows("Projects"):
        rid = _clean(p.get("id"))
        add(p.get("project"), "project", rid)
        for n in _split_names(p.get("developer_or_owner")):
            add(n, "project", rid)
        site = _clean(p.get("site"))
        if site and not site.lower().startswith("none"):
            add(re.split(r"[,(;]", site)[0].strip(), "project", rid)
    for d in rows("Designs"):
        did = _clean(d.get("design_id"))
        if did in ("", "none"):
            continue
        add(d.get("design"), "design", did)
        vendor = _clean(d.get("vendor"))
        for piece in re.split(r"\s*/\s*", _clean(d.get("design"))):
            add(piece, "design", did)
            short = piece[len(vendor):].strip() if vendor and piece.startswith(vendor) else piece
            add(short, "design", did)                                 # "SEALER-55" from "Blykalla SEALER-55"
            add(re.sub(r"-\d+$", "", short), "design", did)          # "SEALER"
        add(d.get("vendor"), "vendor", did)  # a vendor name counts only next to an SMR term (EDF also builds EPRs)
    # Drop generic surfaces that would match everything.
    for g in ["Commercial", "Demonstrator", "None", "Not named", "Europe",
              "One", "PWR", "SMR", "MSR", "HTGR", "CAL", "LDR", "Hexana Hexana"]:
        entities.pop(g, None)
    return {"entities": {k: sorted(v) for k, v in entities.items()}, "europe": EUROPE}
