"""The pay floor decides which jobs you ever see, so a bad edit to it must fail here.  Run: py test_score.py"""
import job_finder as jf

jf.CFG["salary_min"] = 100000
jf.CFG["col"]["home"] = 100.0  # US average, so the numbers are easy to check
jf.CFG["dream_terms"], jf.CFG["dream_sources"] = [], []  # judge on pay and location only


def make(location, pay):
    return jf.job("Himalayas", "Automation Engineer", "Acme", location, "https://a.b",
                  "Python, PowerShell and REST API automation.", pay - 20000, pay)


def test_pay_floor():
    assert jf.pay_floor(make("San Diego, CA", 150000)) == (112000, "San Diego")  # 100k x 111.887 / 100, rounded
    assert jf.pay_floor(make("Remote: USA", 150000)) == (100000, None)  # remote: you'd still live at home
    assert jf.pay_floor(make("Little Rock, AR", 150000))[0] == 100000  # cheaper than home never lowers the floor


def test_score_uses_floor():
    s, why = jf.score(make("San Diego, CA", 83000))
    assert s is None and why == "pay tops out at $83,000 (needs $112,000 in San Diego)"
    assert jf.score(make("San Diego, CA", 115000))[0] is not None  # on-site is fine when pay clears the city's floor
    assert jf.score(make("Remote: USA", 100000))[0] is not None
    assert jf.score(make("Remote: USA", 95000))[0] is None


if __name__ == "__main__":
    test_pay_floor()
    test_score_uses_floor()
    print("ok")
