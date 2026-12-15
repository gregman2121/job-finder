"""AI-writing tell checker in letters.py. Run: python test_style.py"""
import letters as L

# catches the classic tells, dashes and contrasts
assert L.tell_hits("I leveraged ServiceNow — a pivotal tool.") == ["leveraged", "pivotal", "—"]
assert L.tell_hits("It's not just uptime, but trust.") == ["not just uptime, but"]
assert L.tell_hits("I chose PowerShell rather than Python.") == ["rather than"]
# leaves literal sysadmin wording alone
assert L.tell_hits("I unlocked accounts, granted elevated access and filed an enhancement request.") == []
assert L.tell_hits("I maintain the HL7 interface for 40 clinics.") == []

# curly quotes get straightened without a model call
calls = []
L.llm = lambda *a, **k: calls.append(a) or "unused"
text, left = L.humanize("“It works,” he said. Don’t.", "RULES", print, {})
assert text == '"It works," he said. Don\'t.' and left == [] and calls == []

# a tell triggers exactly one rewrite; what survives it becomes a flag
L.llm = lambda system, prompt, **k: calls.append(prompt) or "I run the ServiceNow queue."
text, left = L.humanize("I meticulously ran the queue.", "RULES", lambda m: None, {})
assert text == "I run the ServiceNow queue." and left == [] and len(calls) == 1 and "meticulously" in calls[0]

L.llm = lambda system, prompt, **k: "I delve into tickets."
text, left = L.humanize("I delve into tickets.", "RULES", lambda m: None, {})
assert left == ["delve"] and L.style_flag(left)[0]["sentence"] == "(style)"
assert L.style_flag([]) == []

# the rules reach every prompt that writes to an employer
assert L.STYLE_RULES in L.WRITE_RULES and L.STYLE_RULES in L.WHY_RULES
assert all(L.STYLE_RULES in r for r in L.FOLLOWUP_RULES.values())
print("test_style: all passed")
