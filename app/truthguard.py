"""Truth guard: reject generated text that adds facts not present in the source.

Used for tailored resume lines and email drafts. A rewrite passes only if every
- number            (e.g. "300+", "8.4", "2025")
- skill             (from the skills dictionary)
- proper noun       (capitalised word that isn't a common English/action word)
in the new text also appears in the source text (your resume/profile).
It can't prove a sentence is true, but it reliably blocks the common LLM
failure: inventing metrics, technologies, companies or titles.
"""
from __future__ import annotations

import re

from . import skills

NUM_RE = re.compile(r"\d+(?:[.,]\d+)*")
WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9+#.&'-]*")
COMMON = set("""
a an the and or of to in on for with at by from as is are was were be been this that these those it its i my me we our
you your he she they them their his her who which what when where how why not no yes can could will would should may
built build building developed develop developing designed design designing led lead leading created create creating
implemented implement implementing improved improve improving used use using made make making wrote write writing
worked work working managed manage managing contributed contribute deployed deploy deploying automated automate
optimized optimised optimize reduced reduce increased increase delivered deliver launched launch maintained maintain
integrated integrate tested test testing analysed analyzed analyse analyze collaborated collaborate solved solve
skilled hands-on experience experienced student students undergraduate graduate graduating year third second final
dear hi hello thanks thank regards best sincerely warm hope hoping excited interested interest applying apply applied
role position opportunity team company application resume cv attached please kindly would like love look looking forward
summary skills projects experience education certifications achievements profile objective web app application tool bot
mobile backend frontend full stack data based platform system systems service services api apis end real time users user
also including include includes such strong solid good great passionate quick learner eager currently pursuing b.tech
intern internship engineer engineering developer software technology information computer science i'm i've i'd
referral refer reference job opening posting link here below above subject re fw
mon tue wed thu fri sat sun january february march april may june july august september october november december
""".split())


def _nums(text: str) -> set[str]:
    return {n.replace(",", "") for n in NUM_RE.findall(text)}


def _proper(text: str) -> set[str]:
    out = set()
    for w in WORD_RE.findall(text):
        wl = w.lower().strip(".'")
        if w[0].isupper() and wl not in COMMON and len(wl) > 1:
            out.add(wl)
    return out


def violations(new_text: str, source_text: str, allow: str = "") -> list[str]:
    """Facts in new_text that are not in source_text (or the explicitly allowed context,
    e.g. the job's own title/company when writing a cover email)."""
    src = f"{source_text}\n{allow}"
    src_low = src.lower()
    bad = []
    for n in _nums(new_text) - _nums(src):
        bad.append(f"number {n}")
    src_sk = set(skills.extract(src))
    for s in skills.extract(new_text):
        if s not in src_sk:
            bad.append(f"skill {s}")
    for p in _proper(new_text):
        if p not in src_low:
            bad.append(f"name {p}")
    return sorted(set(bad))


def safe(new_text: str, source_text: str, fallback: str, allow: str = "") -> tuple[str, list[str]]:
    """Return new_text if it passes, otherwise fallback plus the reasons it was rejected."""
    v = violations(new_text, source_text, allow)
    return (fallback, v) if v else (new_text, [])
