"""Offline tests: no network, no email, no API key needed."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
import digest_agent as da  # noqa: E402

URLS = [f"https://example.com/story-{i}" for i in range(8)]
TOPICS = ["Market Research", "Market Research", "CTV", "Web", "Curation"]


class Resp:
    def __init__(self, status=200, text="", content=None):
        self.status_code, self.text = status, text
        self._content = content

    def json(self):
        return {"choices": [{"message": {"content": self._content}}]}


QUOTE = "Spending on the platform rose to $45 million, up 12% from a year earlier."
SOURCES = [{"name": "AdExchanger", "url": URLS[0], "text": "t" * 400 + " " + QUOTE, "kind": "story"}]


def make_pick(n=5):
    topics = (TOPICS + ["Apps", "Demand", "Publisher"])[:n]
    return {"digest_headline": "Theme", "picks": [{"id": i, "topic": t} for i, t in enumerate(topics)]}


def make_article(**changes):
    return {"title": "Story", "in_short": "Short.", "summary": "word " * 230, "context": "", "why_it_matters": "Because.",
            "key_takeaways": ["a", "b", "c"], "watch_next": "", "sources_used": [0], "theme_tag": "tag",
            "stats": [{"value": "$45M", "label": "spend", "quote": QUOTE, "source": 0}], "chart": None, **changes}


def make_digest():
    return {"digest_headline": "Theme", "scanned": 8, "mentions": [], "articles": [
        {**make_article(), "topic": t, "url": URLS[i], "source": "AdExchanger", "published": "today",
         "sources": [{"name": "AdExchanger", "url": URLS[i]}]} for i, t in enumerate(TOPICS)]}


@pytest.fixture(autouse=True)
def setup(monkeypatch, tmp_path):
    for name in ("CLAUDE_CODE_OAUTH_TOKEN", "LLM_API_URL", "LLM_API_KEY", "LLM_MODELS", "ALERT_EMAIL", "GITHUB_RUN_ID"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("FAST_ROUTER_API_KEY", "fr-secret-key")
    monkeypatch.setenv("EMAIL_ADDRESS", "owner@example.com")
    monkeypatch.setenv("EMAIL_APP_PASSWORD", "app pass")
    monkeypatch.setenv("RECIPIENT_EMAIL", "reader1@example.com, reader2@example.com")
    monkeypatch.setattr(da, "HISTORY_FILE", tmp_path / "history.json")
    monkeypatch.setattr(da, "PREVIEW_DIR", tmp_path / "preview")
    monkeypatch.setattr(da.time, "sleep", lambda s: None)
    monkeypatch.setattr(da, "collect_candidates", lambda h: [
        {"source": "AdExchanger", "title": f"S{i}", "url": u, "published": "x",
         "age_hours": 1, "snippet": "s" * 200} for i, u in enumerate(URLS)])
    monkeypatch.setattr(da, "fetch_article_text", lambda u: "t" * 400)
    monkeypatch.setattr(da.research, "gather_all", lambda stories: [[dict(x) for x in SOURCES] for _ in stories])


@pytest.fixture
def mail(monkeypatch):
    sent = []

    class SMTP:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def login(self, *a): pass
        def close(self): pass
        def sendmail(self, sender, to, msg): sent.append((to, msg))
    monkeypatch.setattr(da.smtplib, "SMTP_SSL", SMTP)
    return sent


def llm(monkeypatch, *responses):
    calls, queue = [], list(responses)

    def post(url, headers, json, timeout):
        calls.append((url, headers["Authorization"], json["model"]))
        return queue.pop(0) if len(queue) > 1 else queue[0]
    monkeypatch.setattr(da.requests, "post", post)
    return calls


def good_model(monkeypatch, **changes):
    """First call picks, every later call writes."""
    return llm(monkeypatch, Resp(content=json.dumps(make_pick())), Resp(content=json.dumps(make_article(**changes))))


def test_full_run_sends_and_remembers(monkeypatch, mail, capsys):
    good_model(monkeypatch)
    assert da.main([]) == 0
    assert mail[0][0] == ["reader1@example.com", "reader2@example.com"]
    assert len(da.load_history()["articles"]) == 5
    assert "@example.com" not in "".join(capsys.readouterr())


def test_ip_block_stops_at_once_and_alerts_owner_only(monkeypatch, mail, capsys):
    """The outage of Nov-Dec 2026: every run failed and nobody was told."""
    calls = llm(monkeypatch, Resp(403, '{"error":{"code":"ip_not_allowed","ip":"20.1.2.3"}}'))
    assert da.main([]) == 1
    assert len(calls) == 1
    assert len(mail) == 1 and mail[0][0] == ["owner@example.com"]
    assert not da.HISTORY_FILE.exists()
    assert "approved IP addresses" in capsys.readouterr().err


def test_model_level_403_falls_through_to_next_model(monkeypatch):
    calls = llm(monkeypatch, Resp(403, "model not enabled"), Resp(content="hi"))
    assert da.call_llm("x") == "hi"
    assert [c[2] for c in calls] == da.MODEL_CANDIDATES[:2]


def test_transient_error_retries_same_model(monkeypatch):
    calls = llm(monkeypatch, Resp(503, "busy"), Resp(content="hi"))
    assert da.call_llm("x") == "hi"
    assert calls[0][2] == calls[1][2]


def test_time_budget_stops_the_run(monkeypatch):
    llm(monkeypatch, Resp(content="hi"))
    with pytest.raises(RuntimeError, match="Ran out of time"):
        da.call_llm("x", deadline=da.time.monotonic() - 1)


def test_custom_provider_is_used(monkeypatch):
    monkeypatch.setenv("LLM_API_URL", "https://llm.example/v1/chat/completions")
    monkeypatch.setenv("LLM_API_KEY", "own-key")
    monkeypatch.setenv("LLM_MODELS", "model-a, model-b")
    calls = llm(monkeypatch, Resp(content="hi"))
    da.call_llm("x")
    assert calls == [("https://llm.example/v1/chat/completions", "Bearer own-key", "model-a")]


def test_partial_provider_config_never_sends_the_key(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "own-key")
    calls = llm(monkeypatch, Resp(content="hi"))
    with pytest.raises(da.ConfigError, match="LLM_API_URL, LLM_MODELS"):
        da.call_llm("x")
    assert calls == []


def test_dry_run_sends_nothing(monkeypatch, mail):
    good_model(monkeypatch)
    assert da.main(["--dry-run"]) == 0
    assert mail == [] and not da.HISTORY_FILE.exists()
    assert (da.PREVIEW_DIR / "digest.html").exists()


def test_check_sends_nothing(monkeypatch, mail):
    llm(monkeypatch, Resp(content="OK"))
    assert da.main(["--check"]) == 0
    assert mail == []


def test_bad_pick_goes_back_with_the_problem(monkeypatch):
    llm(monkeypatch, Resp(content=json.dumps(make_pick(3))), Resp(content=json.dumps(make_pick())),
        Resp(content=json.dumps(make_article())))
    assert len(da.research_digest({"articles": []})["articles"]) == 5


def test_pick_rules():
    def stories(topics): return [{"topic": t, "url": URLS[i]} for i, t in enumerate(topics)]
    assert da.validate_picks(stories(TOPICS)) == []
    assert any("need 5 to 7" in p for p in da.validate_picks(stories(TOPICS + ["Apps", "Demand", "Publisher"])))
    assert any("Duplicate topic" in p for p in da.validate_picks(stories(TOPICS[:4] + ["CTV"])))
    messy = stories(["CTV", "CTV", "Weather", "Web", "Market Research", "Market Research"])
    assert [s["topic"] for s in da.drop_rule_breakers(messy)] == ["CTV", "Web", "Market Research", "Market Research"]


def test_a_day_without_product_launches_still_sends(monkeypatch, mail):
    """1 Jan 2027: no launches in the news, and a hard rule for two stopped the digest."""
    quiet = {"digest_headline": "Quiet", "picks": [{"id": i, "topic": t} for i, t in enumerate(["CTV", "Web", "Apps", "Demand", "Curation"])]}
    calls = llm(monkeypatch, Resp(content=json.dumps(quiet)), Resp(content=json.dumps(quiet)), Resp(content=json.dumps(make_article())))
    assert da.main([]) == 0
    assert len(mail) == 1 and len(calls) == 7  # asked twice for a pick, then wrote 5


def test_a_bad_pick_is_trimmed_instead_of_stopping_the_digest(monkeypatch):
    picks = {"picks": [{"id": i, "topic": t} for i, t in enumerate(["CTV", "CTV", "Web", "Apps", "Demand"])]}
    bad = Resp(content=json.dumps(picks))
    llm(monkeypatch, bad, bad, bad, Resp(content=json.dumps(make_article())))
    assert [a["topic"] for a in da.research_digest({"articles": []})["articles"]] == ["CTV", "Web", "Apps", "Demand"]


def test_one_story_that_fails_does_not_stop_the_rest(monkeypatch):
    good_model(monkeypatch)
    real = da.write_story

    def flaky(story, sources, deadline):
        if story["title"] == "S1":
            raise RuntimeError("timed out")
        return real(story, sources, deadline)
    monkeypatch.setattr(da, "write_story", flaky)
    assert len(da.research_digest({"articles": []})["articles"]) == 4


def test_one_busy_feed_does_not_crowd_out_the_rest():
    busy = [{"source": "Busy", "n": i} for i in range(40)]
    quiet = [{"source": "Quiet", "n": i} for i in range(3)]
    picked = da.spread(busy + quiet)
    assert len(picked) == da.MAX_CANDIDATES_TO_LLM
    assert [c for c in picked if c["source"] == "Quiet"] == quiet


def test_invented_numbers_are_rejected(monkeypatch, mail):
    assert da.validate_article(make_article(), SOURCES) == []
    made_up = make_article(why_it_matters="Worth $97 million.")
    assert any("97" in p for p in da.validate_article(made_up, SOURCES))
    good_model(monkeypatch, why_it_matters="Worth $97 million.")
    assert da.main([]) == 1
    assert [m[0] for m in mail] == [["owner@example.com"]]


def test_figures_need_an_exact_quote():
    wrong = [{"value": "$45M", "label": "x", "quote": "Spending reached $45 million this year.", "source": 0},
             {"value": "$46M", "label": "x", "quote": QUOTE, "source": 0},
             {"value": "$45M", "label": "x", "quote": QUOTE, "source": 7}]
    a = make_article(stats=wrong + make_article()["stats"])
    assert [s["value"] for s in da.research.keep_verified(a, SOURCES)["stats"]] == ["$45M"]


def test_a_chart_with_one_bad_bar_is_dropped():
    good = {"label": "Spend", "value": 45, "quote": QUOTE, "source": 0}
    other = {"label": "Growth", "value": 12, "quote": QUOTE, "source": 0}
    assert da.research.keep_verified(make_article(chart={"bars": [good, other]}), SOURCES)["chart"]
    assert not da.research.keep_verified(make_article(chart={"bars": [good, {**other, "value": 13}]}), SOURCES)["chart"]


def test_research_adds_linked_documents_and_other_outlets(monkeypatch):
    long = "<p>" + "Real sentence about the launch of the product. " * 20 + "</p>"
    pages = {"https://trade.example/a": f"<article>{long}<p>See the <a href='https://maker.example/press/launch-notes'>release</a> "
                                        "and <a href='https://x.com/maker/status/1'>post</a> for more on this launch.</p></article>",
             "https://maker.example/press/launch-notes": long, "https://other.example/story": long}
    rss = ("<rss version='2.0'><channel><item><title>Maker unveils Kestrel bidder</title>"
           "<link>https://www.bing.com/news/apiclick.aspx?url=https%3a%2f%2fother.example%2fstory&amp;c=1</link></item>"
           "<item><title>Unrelated weather report</title><link>https://weather.example/today-report</link></item></channel></rss>")

    class Page:
        def __init__(self, text): self.text, self.content = text, text.encode()
        def raise_for_status(self): pass
    monkeypatch.setattr(da.research.requests, "get", lambda url, **k: Page(rss if "bing.com" in url else pages[url]))
    found = da.research.gather_sources({"url": "https://trade.example/a", "source": "Trade", "title": "Maker launches Kestrel bidder", "snippet": ""})
    assert [(x["name"], x["kind"]) for x in found] == [("Trade", "story"), ("maker.example", "primary"), ("other.example", "coverage")]


def claude(monkeypatch, *answers):
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "sk-ant-oat-test")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "paid-key")
    calls, queue = [], list(answers)

    def run(cmd, **k):
        calls.append((cmd, k["env"]))
        return da.subprocess.CompletedProcess(cmd, 0, json.dumps(queue.pop(0) if len(queue) > 1 else queue[0]), "")
    monkeypatch.setattr(da.subprocess, "run", run)
    monkeypatch.setattr(da.requests, "post", lambda *a, **k: pytest.fail("used a paid key"))
    return calls


def test_subscription_token_never_touches_a_paid_key(monkeypatch):
    calls = claude(monkeypatch, {"is_error": False, "result": "OK"})
    assert da.call_llm("x") == "OK"
    cmd, environment = calls[0]
    assert "ANTHROPIC_API_KEY" not in environment
    assert cmd[cmd.index("--tools") + 1] == ""


def test_refused_token_says_what_to_do(monkeypatch):
    calls = claude(monkeypatch, {"is_error": True, "api_error_status": 401, "result": "Not logged in"})
    with pytest.raises(da.ConfigError, match="claude setup-token"):
        da.call_llm("x")
    assert len(calls) == 1


def test_plan_limit_stops_without_falling_back(monkeypatch):
    claude(monkeypatch, {"is_error": True, "api_error_status": 429, "result": "limit reached"})
    with pytest.raises(RuntimeError, match="usage limit"):
        da.call_llm("x")


def test_fullest_email_fits_in_gmail():
    d = make_digest()
    big = {"summary": ("word " * 150 + "\n\n") * 3, "context": "word " * 80, "why_it_matters": "word " * 90,
           "stats": make_article()["stats"] * 3, "chart": {"title": "T", "unit": "%", "bars": [{"label": "L", "value": n} for n in range(1, 7)]},
           "sources": [{"name": "site.example", "url": "https://site.example/" + "p" * 120 + str(n)} for n in range(4)]}
    d["articles"] = [{**d["articles"][0], **big} for _ in range(7)]
    assert len(da.render_html(d).encode()) < da.GMAIL_LIMIT


def test_model_output_is_escaped_in_email():
    d = make_digest()
    d["articles"][0]["title"] = "<script>alert(1)</script>"
    assert "<script>" not in da.render_html(d)


def test_scrub_removes_secrets():
    out = da.scrub("key fr-secret-key from 20.1.2.3 for owner@example.com")
    assert out == "key [secret] from [ip] for [email]"
