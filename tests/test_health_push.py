from sonfack_sfk.journal import Journal
from sonfack_sfk.push import ensure_vapid, public_key, save_subscription


def test_vapid_key_is_stable(tmp_path):
    journal = Journal(tmp_path / "j.sqlite")
    first = public_key(journal)
    second = ensure_vapid(journal)["public"]
    assert first == second
    assert len(first) > 40


def test_push_subscription_replaces_same_endpoint(tmp_path):
    journal = Journal(tmp_path / "j.sqlite")
    save_subscription(journal, {"endpoint": "https://push.example/a", "keys": {}})
    save_subscription(journal, {"endpoint": "https://push.example/a", "keys": {"auth": "x"}})
    subs = journal.get_kv("push_subs")
    assert len(subs) == 1
    assert subs[0]["keys"]["auth"] == "x"
