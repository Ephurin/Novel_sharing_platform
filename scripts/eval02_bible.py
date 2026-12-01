"""EVAL-02: validate story bibles and render the GPT Sol writing prompt.

Usage: python scripts/eval02_bible.py .data/Frozen_v2/*/story_bible.json
Writes gpt_sol_prompt.md next to each valid bible. Exits 1 on any error.
The prompt never contains query seeds or gold grades.
"""
import json
import sys
from pathlib import Path

# EVAL-02 plan section 4.1: 25 seeds per story.
TARGETS = {
    ("setup_payoff", "old_but_important"): 4,
    ("relationship_history", "temporal_supersession"): 5,
    ("multiple_memory_reasoning",): 4,
    ("world_rule", "location_history"): 3,
    ("low_lexical_overlap_semantic_relation",): 3,
    ("future_leakage_trap", "temporal_replay_hard_negative"): 4,
    ("recent_but_irrelevant_vs_old_but_important",): 2,
}
OLD_GAP, RECENT_WINDOW = 10, 5


def validate(b):
    errs = []
    n = b["chapter_count"]
    facts = {}
    for f in b["facts"]:
        if f["fact_id"] in facts:
            errs.append(f"duplicate fact {f['fact_id']}")
        facts[f["fact_id"]] = f
        if not 1 <= f["chapter"] <= n:
            errs.append(f"{f['fact_id']}: chapter {f['chapter']} outside 1..{n}")
    for f in facts.values():
        nxt = f.get("superseded_by")
        if nxt and (nxt not in facts or facts[nxt]["chapter"] < f["chapter"]):
            errs.append(f"{f['fact_id']}: bad superseded_by {nxt}")

    seeds = b["query_seeds"] + b.get("cross_lingual_seeds", [])
    if len({s["seed_id"] for s in seeds}) != len(seeds):
        errs.append("duplicate seed_id")
    for s in seeds:
        sid, cut, gold = s["seed_id"], s["chapter_cutoff"], s["gold"]
        if not 1 <= cut <= n:
            errs.append(f"{sid}: cutoff {cut} outside 1..{n}")
        missing = [k for k in gold if k not in facts]
        if missing:
            errs.append(f"{sid}: unknown facts {missing}")
            continue
        ch = {k: facts[k]["chapter"] for k in gold}
        for k, g in gold.items():
            if g not in (3, 2, 1, 0, -1):
                errs.append(f"{sid}: {k} grade {g}")
            elif g >= 0 and ch[k] > cut:
                errs.append(f"{sid}: {k} (ch{ch[k]}) graded {g} but after cutoff {cut}")
            elif g == -1 and ch[k] <= cut:
                errs.append(f"{sid}: {k} (ch{ch[k]}) graded -1 but visible at cutoff {cut}")
        strong = [k for k, g in gold.items() if g >= 2]
        if not strong:
            errs.append(f"{sid}: no grade>=2 positive")
        a = s["archetype"]
        if a in ("setup_payoff", "old_but_important") and not any(ch[k] <= cut - OLD_GAP for k in strong):
            errs.append(f"{sid}: no strong positive >= {OLD_GAP} chapters old")
        if a in ("future_leakage_trap", "temporal_replay_hard_negative") and -1 not in gold.values():
            errs.append(f"{sid}: leakage seed without a -1 trap")
        if a == "multiple_memory_reasoning" and len(strong) < 2:
            errs.append(f"{sid}: needs >= 2 strong positives")
        if a == "temporal_supersession" and not any(
            g == 0 and gold.get(facts[k].get("superseded_by"), -1) >= 2 for k, g in gold.items()
        ):
            errs.append(f"{sid}: needs a grade-0 old state superseded by a graded positive")
        if a == "recent_but_irrelevant_vs_old_but_important" and not (
            any(g == 0 and ch[k] >= cut - RECENT_WINDOW for k, g in gold.items())
            and any(ch[k] <= cut - OLD_GAP for k in strong)
        ):
            errs.append(f"{sid}: needs a recent grade-0 distractor and an old strong positive")

    for group, want in TARGETS.items():
        got = sum(s["archetype"] in group for s in b["query_seeds"])
        if got != want:
            errs.append(f"archetype {'/'.join(group)}: {got} seeds, want {want}")
    return errs


def render(b):
    vi = b["language"] == "vi"
    head = "# Chương {n}: <tiêu đề>" if vi else "# Chapter {n}: <title>"
    lines = [
        f"# GPT Sol prompt: {b['title']} ({b['story_id']})",
        "",
        "Paste message 1 once, then each batch message in order. Save the replies, unedited, into one",
        "Markdown file. Record the exact model name shown in the UI, the date and any settings in story_manifest.json.",
        "",
        "## Message 1: setup",
        "",
        "```text",
        f"You are writing an original novel, \"{b['title']}\", in {'Vietnamese' if vi else 'English'}.",
        f"Genre: {b['genre']}. Point of view: {b['pov']}.",
        f"Length: {b['chapter_count']} chapters, {b['words_per_chapter']} words each. I will ask for a few chapters at a time.",
        "",
        "PREMISE (for you only; reveal things only in the chapter where the story bible says so):",
        b["premise"],
        "",
        "STYLE RULES:",
        *[f"- {r}" for r in b["style_rules"]],
        "",
        "CHARACTERS:",
        *[f"- {c['name']}: {c['role']}" for c in b["characters"]],
        "",
        "PLACES:",
        *[f"- {l['name']}: {l['notes']}" for l in b["locations"]],
        "",
        "OUTLINE:",
        *[f"- Ch {o['from']}{'' if o['from'] == o['to'] else '-' + str(o['to'])}: {o['beats']}" for o in b["outline"]],
        "",
        "HARD RULES:",
        f"- Every chapter starts with exactly one H1 heading: {head}. No other H1 headings.",
        "- Each batch lists facts that must appear in a given chapter. Show each fact clearly enough that an",
        "  attentive reader could state it afterwards, but in your own words, never copied from the list.",
        "- Never reveal or hint at a fact before its chapter, except where the outline asks for a clue.",
        "- Facts marked CLAIM are things a character says or believes that are untrue. Write them as that",
        "  character's words or belief; the narration must not confirm them.",
        "- Do not invent major plot facts that contradict the bible. Small invented details are fine.",
        "- Output only the chapters: no notes, summaries or questions.",
        "Reply 'Ready' and wait for the first batch.",
        "```",
    ]
    by_ch = {}
    for f in b["facts"]:
        by_ch.setdefault(f["chapter"], []).append(f)
    n, step = b["chapter_count"], b["batch_size"]
    for i, start in enumerate(range(1, n + 1, step), 2):
        end = min(start + step - 1, n)
        lines += ["", f"## Message {i}: chapters {start}-{end}", "", "```text",
                  f"Write chapters {start} to {end}.", "Facts that must appear:"]
        for c in range(start, end + 1):
            for f in by_ch.get(c, []):
                tag = "CLAIM (untrue): " if f["status"] == "false_claim" else ""
                lines.append(f"- Ch {c}: {tag}{f['content']}")
        if not any(by_ch.get(c) for c in range(start, end + 1)):
            lines.append("- (none; follow the outline)")
        lines.append("```")
    return "\n".join(lines) + "\n"


def main(paths):
    bad = False
    for p in map(Path, paths):
        b = json.loads(p.read_text(encoding="utf-8"))
        errs = validate(b)
        if errs:
            bad = True
            print(f"FAIL {p}")
            print("\n".join(f"  - {e}" for e in errs))
            continue
        (p.parent / "gpt_sol_prompt.md").write_text(render(b), encoding="utf-8")
        print(f"OK   {p}: {len(b['facts'])} facts, {len(b['query_seeds'])} seeds"
              f" (+{len(b.get('cross_lingual_seeds', []))} cross-lingual)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
