"""Setup wizard, install helpers and pronouns. Run: python test_setup.py"""
import re

import letters
import triage


def test_he_is_unchanged():
    for t in (triage.RULES, letters.WRITE_RULES, letters.WHY_RULES, *letters.FOLLOWUP_RULES.values()):
        assert letters.for_reader(t, "he") == t


def test_they_and_she():
    out = letters.for_reader(triage.RULES, "they")
    assert not re.search(r"\b(he|him|his)\b", out, re.I), out
    assert "do they meet" in out and "they lack" in out and "they want" in out
    assert "something they are ready to learn" in letters.for_reader(letters.WRITE_RULES, "they")
    she = letters.for_reader(letters.WRITE_RULES, "she")
    assert "her chosen story if she gave one" in she and not re.search(r"\b(he|him|his)\b", she)
    for t in (letters.WHY_RULES, *letters.FOLLOWUP_RULES.values()):
        assert not re.search(r"\b(he|him|his)\b", letters.for_reader(t, "they"), re.I)


def test_triage_cache_key_unchanged_for_author():
    # the cache key hashes the rules text; with no "pronoun" in config it must be the original text
    assert "pronoun" not in letters.jf.CFG or letters.jf.CFG["pronoun"] == "he"
    assert letters.for_reader(triage.RULES) == triage.RULES


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("ok")
