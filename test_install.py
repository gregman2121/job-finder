"""install.ps1 copies new app files in and never touches your data. Run: python test_install.py (Windows only)."""
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).parent
DATA = {"tracker.csv": "id\n1\n", "tracker.csv.bak": "old", "my_config.json": '{"pronoun": "she"}',
        "my_facts.md": "## Current role\n- mine", "seen.json": "[]", "jobs_cache.json": "{}", "triage.json": "{}",
        "daily.log": "ran", "kits/a.md": "kit", "letters/a.docx": "doc", "reports/2026-12-10.md": "report",
        "drafts/x.md": "draft", ".venv/pyvenv.cfg": "home = C:\\Python"}


def write(root, files):
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")


def copy(src, dst):
    script = f". '{HERE / 'install.ps1'}'; Copy-AppFiles -From '{src}' -To '{dst}'"
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_update_keeps_data():
    with tempfile.TemporaryDirectory() as d:
        src, dst = pathlib.Path(d, "src"), pathlib.Path(d, "dst")
        write(dst, {**DATA, "dashboard.py": "old"})
        # a source tree with new app files, plus data-named files that must never win
        write(src, {"dashboard.py": "new", "README.md": "readme", "packs/golf.json": "{}", ".git/HEAD": "ref",
                    "my_config.json": "{}", "tracker.csv": "", "kits/a.md": "x"})
        copy(src, dst)
        for rel, text in DATA.items():
            assert (dst / rel).read_text(encoding="utf-8") == text, rel
        assert (dst / "dashboard.py").read_text(encoding="utf-8") == "new"
        assert (dst / "README.md").exists() and (dst / "packs/golf.json").exists()
        assert not (dst / ".git").exists()


def test_fresh_install_into_missing_folder():
    with tempfile.TemporaryDirectory() as d:
        src, dst = pathlib.Path(d, "src"), pathlib.Path(d, "new", "JobFinder")
        write(src, {"dashboard.py": "new", "assets/dashboard.ico": "ico"})
        copy(src, dst)
        assert (dst / "dashboard.py").read_text(encoding="utf-8") == "new" and (dst / "assets/dashboard.ico").exists()


if __name__ == "__main__":
    if sys.platform != "win32":
        print("skipped (Windows only)")
        sys.exit()
    test_update_keeps_data()
    test_fresh_install_into_missing_folder()
    print("ok")
