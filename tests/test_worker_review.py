"""Worker hardening from review: enqueue failures, beat expiry, subject sanitising."""

from types import SimpleNamespace

from app import worker
from app.services.proactive import Search


def search(model="Civic"):
    return Search(
        "craigslist", "Honda", model, "94568", 50, "sfbay", None, None, None, None, ["p1"]
    )


def test_a_broker_blip_while_enqueueing_does_not_stop_or_retry_paid_work(monkeypatch):
    calls = []

    def delay(arg):
        calls.append(arg)
        if len(calls) == 2:
            raise ConnectionError("broker down")

    monkeypatch.setattr(worker, "run", lambda job: [search("A"), search("B"), search("C")])
    monkeypatch.setattr(worker.scrape_search, "delay", delay)
    worker.scrape_listings.run()  # would raise (and autoretry) if the failure escaped
    assert len(calls) == 3


def test_enqueue_failure_in_scrape_search_continues(monkeypatch):
    payload = SimpleNamespace(model_dump=lambda: {})
    calls = []

    def delay(*a):
        calls.append(a)
        if len(calls) == 1:
            raise ConnectionError("broker down")

    monkeypatch.setattr(worker, "run", lambda job: [payload, payload])
    monkeypatch.setattr(worker.score_listing, "delay", delay)
    worker.scrape_search.run(search().as_dict())
    assert len(calls) == 2


def test_beat_entry_expires_after_one_interval():
    entry = worker.celery.conf.beat_schedule["proactive-search"]
    assert entry["options"] == {"expires": entry["schedule"]}


def test_smtp_starttls_verifies_the_certificate(monkeypatch):
    import ssl

    from app.clients import email

    seen = {}

    class FakeSMTP:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def starttls(self, **kw):
            seen.update(kw)

        def login(self, *a):
            pass

        def send_message(self, m):
            pass

    monkeypatch.setattr(email.smtplib, "SMTP", FakeSMTP)
    email.Mailer("h", 587, "u", "p", "me@x.com").send("a@x.com", "s", "b")
    assert isinstance(seen["context"], ssl.SSLContext)
