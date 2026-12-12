"""Instagram profile data we keep (no network)."""
from agenda import discover, ig


class Ctx:
    def __init__(self, page):
        self.page = page

    def get_page_data(self, path):
        return self.page


def test_linked_facebook_page_marks_a_professional_account(con, monkeypatch):
    # owner, 2026-12-12: how many tracked accounts are professional (the official API reads only those).
    # Anonymous data has no "is_business"; a linked Facebook page ('Sala El tren') is only possible on one.
    user = {"username": "salatren", "full_name": "SALA EL TREN", "biography": "", "follower_count": 9,
            "is_private": False, "bio_links": [],
            "linked_fb_info": {"linked_fb_page": {"name": "Sala El tren", "id": "1"}, "linked_fb_user": None}}
    monkeypatch.setattr(ig, "_context", lambda: Ctx([{"xig_user_by_username": user}]))
    monkeypatch.setattr(ig, "_wait_turn", lambda: None)
    monkeypatch.setattr(ig, "_record", lambda ok: None)
    monkeypatch.setattr(ig.budget, "take", lambda kind: None)
    prof = ig.fetch("salatren")
    assert prof.fb_page == "Sala El tren"
    con.execute("INSERT INTO accounts(username) VALUES ('salatren')")
    discover.store_profile(con, prof)
    assert con.execute("SELECT fb_page FROM accounts").fetchone()[0] == "Sala El tren"
    user["linked_fb_info"] = None
    assert ig.fetch("salatren").fb_page == ""
