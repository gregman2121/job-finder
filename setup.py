"""First-run setup: a few questions -> my_config.json, which job_finder.py layers over config.json.

    py setup.py

Re-run it any time to change your answers. config.json stays untouched, so the defaults are always there.
"""
import json
import os
import re
from pathlib import Path

HERE = Path(__file__).parent
CFG = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
PACKS = sorted(p.stem for p in (HERE / "packs").glob("*.json"))


def ask(prompt, default=""):
    ans = input(f"{prompt}" + (f" [{default}]" if default else "") + ": ").strip()
    return ans or default


def words(text):
    """'DevOps Engineer, SRE' -> ['devops engineer', 'sre']"""
    return [w.strip().lower() for w in text.split(",") if w.strip()]


def money(text):
    """'115k', '$115,000', '115000' -> 115000"""
    t = text.lower().replace("$", "").replace(",", "").strip()
    return int(float(t[:-1]) * 1000) if t.endswith("k") else int(float(t))


def allowed_exclusions(exclude, titles):
    """Drop the default title exclusions that appear in your own titles, as whole words (same rule as job_finder.has).

    >>> allowed_exclusions(["marketing", "manager", "intern", "vp "], ["marketing manager", "vp of finance"])
    ['intern']
    >>> allowed_exclusions(["marketing", "sales"], ["automation engineer"])
    ['marketing', 'sales']
    """
    def in_titles(w):
        return any(re.search(r"(?<![a-z0-9])" + re.escape(w.strip()) + r"(?![a-z0-9])", t) for t in titles)
    return [w for w in exclude if not in_titles(w)]


PRONOUNS = ["he", "she", "they"]  # how the AI prompts refer to you (letters themselves are first person)


def build_config(answers, cfg):
    """Answers (strings, plus relocate as a bool) -> the my_config.json keys. Used by the CLI and the wizard."""
    mine = {}
    titles = words(answers["titles"])
    mine["title_tiers"] = {"40": titles}  # your titles score highest; the default tiers below still apply
    mine["searches"] = titles  # what the search APIs are asked for
    mine["title_exclude"] = allowed_exclusions(cfg["title_exclude"], titles)  # "marketing manager" can't be filtered out
    mine["salary_min"] = money(answers["salary_min"])
    state = answers["state"].strip().upper()
    col = cfg["col"]
    mine["col"] = {"home": col["states"].get(state, col["default"]), "home_name": state}  # unknown: US average
    if answers["relocate"]:
        places = words(answers["places"])
        mine["preferred_places"] = places  # preferred places get a scoring bonus
        mine["preferred_label"] = places[0].title() if len(places) == 1 else ("your preferred places" if places else "")
    else:
        mine["preferred_places"] = [f", {state.lower()}"]  # home state is the only on-site bonus
        mine["preferred_label"] = state
    industry = answers["industry"].strip()
    if industry.lower() in PACKS:
        mine["packs"] = [industry.lower()]  # the pack brings its own boards, keywords and label
    else:
        terms = words(industry)
        mine["packs"] = []
        mine["dream_terms"] = terms  # dream-industry jobs always get listed, with a bonus
        mine["dream_label"] = terms[0] if terms else ""  # blank hides the dream-industry section
    mine["skills"] = words(answers["skills"])  # each one found in a posting adds points
    mine["gaps"] = words(answers["gaps"])
    mine["pronoun"] = answers.get("pronoun") if answers.get("pronoun") in PRONOUNS else "he"
    return mine


def save_config(new, path):
    """Merge new keys into the JSON file at path (other keys, like auto_rules, stay), swapped in whole."""
    mine = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    mine.update(new)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(mine, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def main():
    print("Job finder setup. Press Enter to keep the value in [brackets].\n")
    a = {"titles": ask("1. What job titles are you looking for? (comma-separated)", "automation engineer, devops engineer"),
         "salary_min": ask("2. Minimum yearly pay (USD), where you live now", "100k"),
         "state": ask("3. What state do you live in now? (2-letter code)", "UT")}
    if a["state"].upper() not in CFG["col"]["states"]:
        print(f"   No cost-of-living figure for {a['state'].upper()}; using the US average.")
    a["relocate"] = ask("4. Willing to relocate? (y/n)", "n").lower().startswith("y")
    a["places"] = ask("   Where would you most like to move? (cities or states, comma-separated, blank = anywhere)",
                      "") if a["relocate"] else ""
    print(f"5. Dream industry? Built-in packs: {', '.join(PACKS) or 'none'}.")
    a["industry"] = ask("   Type a pack name, your own keywords (comma-separated), or leave blank", "")
    a["skills"] = ask("6. Your main skills and tools (comma-separated)", ", ".join(CFG["skills"]))
    a["gaps"] = ask("7. Tools you DON'T know that should lower a job's score (comma-separated, blank = none)", "")
    a["pronoun"] = ask("8. How should the AI refer to you? (he/she/they)", "he").lower()
    save_config(build_config(a, CFG), HERE / "my_config.json")
    print("\nSaved my_config.json. Run: py job_finder.py")


if __name__ == "__main__":
    main()
