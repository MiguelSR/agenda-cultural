"""Instagram profile data we keep, and Meta's official API with the anonymous page as fallback (no network)."""
import json

import pytest

from agenda import discover, ig, igapi


class Ctx:
    def __init__(self, page):
        self.page = page

    def get_page_data(self, path):
        return self.page


USER = {"username": "salatren", "full_name": "SALA EL TREN", "biography": "", "follower_count": 9,
        "is_private": False, "bio_links": []}


@pytest.fixture
def anon(monkeypatch, tmp_path):
    """The anonymous page, mocked; Meta's API not configured unless a test writes its config."""
    monkeypatch.setattr(igapi, "DIR", tmp_path / "igapi")
    monkeypatch.setattr(igapi, "CONF", tmp_path / "igapi" / "config.json")
    monkeypatch.setattr(igapi, "BROKEN", tmp_path / "igapi" / "broken.json")
    monkeypatch.setattr(igapi, "MIN_GAP", 0)
    user = dict(USER)
    calls = []

    def ctx():
        calls.append(1)
        return Ctx([{"xig_user_by_username": user}])
    monkeypatch.setattr(ig, "_context", ctx)
    monkeypatch.setattr(ig, "_wait_turn", lambda: None)
    monkeypatch.setattr(ig, "_record", lambda ok: None)
    monkeypatch.setattr(ig.budget, "take", lambda kind: None)
    return {"user": user, "calls": calls}


def api_on(monkeypatch, answer):
    igapi.DIR.mkdir(parents=True, exist_ok=True)
    igapi.CONF.write_text(json.dumps({"token": "T", "ig_user": "1"}))
    seen = []

    def get(path, token, version=igapi.VERSION, **params):
        seen.append(params.get("fields", ""))
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(igapi, "_get", get)
    return seen


def test_linked_facebook_page_marks_a_professional_account(con, anon):
    # owner, 2026-12-12: how many tracked accounts are professional (the official API reads only those).
    # Anonymous data has no "is_business"; a linked Facebook page ('Sala El tren') is only possible on one.
    anon["user"]["linked_fb_info"] = {"linked_fb_page": {"name": "Sala El tren", "id": "1"}, "linked_fb_user": None}
    prof = ig.fetch("salatren")
    assert prof.fb_page == "Sala El tren" and prof.via == "anon" and prof.pro is None
    con.execute("INSERT INTO accounts(username) VALUES ('salatren')")
    discover.store_profile(con, prof)
    assert con.execute("SELECT fb_page FROM accounts").fetchone()[0] == "Sala El tren"
    anon["user"]["linked_fb_info"] = None
    assert ig.fetch("salatren").fb_page == ""


def test_official_api_first_for_professional_accounts(con, anon, monkeypatch):
    # owner, 2026-12-12: Business Discovery first (no 90 s pacing, 25 posts), the anonymous page if it fails
    media = [{"caption": "Avulsed + @fleshcrawl_official el 6 de diciembre", "media_type": "IMAGE",
              "media_url": "https://cdn/x.jpg", "permalink": "https://www.instagram.com/p/ABC123/",
              "timestamp": "2026-11-30T09:33:12+0000"},
             {"caption": "", "media_type": "VIDEO", "thumbnail_url": "https://cdn/v.jpg",
              "permalink": "https://www.instagram.com/reel/XYZ/", "timestamp": "2026-11-29T10:00:00+0000"}]
    seen = api_on(monkeypatch, {"business_discovery": {
        "name": "SALA EL TREN", "biography": "Granada", "website": "https://salaeltren.com",
        "followers_count": 100, "media": {"data": media}}})
    prof = ig.fetch("salatren")
    assert prof.via == "api" and prof.pro is True and not anon["calls"]
    assert "business_discovery.username(salatren)" in seen[0]
    assert [p["shortcode"] for p in prof.posts] == ["ABC123", "XYZ"]
    assert prof.posts[0]["mentions"] == ["fleshcrawl_official"] and prof.posts[1]["image_url"] == "https://cdn/v.jpg"
    assert prof.posts[0]["taken_at"] == 1796031192.0 and prof.external_url == "https://salaeltren.com"
    con.execute("INSERT INTO accounts(username) VALUES ('salatren')")
    discover.store_profile(con, prof)
    assert con.execute("SELECT pro FROM accounts").fetchone()[0] == 1
    assert con.execute("SELECT COUNT(*) FROM posts").fetchone()[0] == 2


def test_personal_account_falls_back_to_the_anonymous_page(con, anon, monkeypatch):
    api_on(monkeypatch, igapi.ApiError(110, 2207013, "Cannot find User"))
    prof = ig.fetch("sopajervia")
    assert prof.via == "anon" and prof.pro is False and anon["calls"]
    con.execute("INSERT INTO accounts(username) VALUES ('sopajervia')")
    discover.store_profile(con, prof)
    assert con.execute("SELECT pro FROM accounts").fetchone()[0] == 0


def test_api_trouble_never_stops_the_anonymous_path(anon, monkeypatch):
    api_on(monkeypatch, igapi.ApiError(190, None, "Invalid OAuth access token"))  # also rate limits (4, 17)
    prof = ig.fetch("salatren")
    assert prof.via == "anon" and prof.pro is None and anon["calls"]


def test_the_api_goes_up_to_meta_s_hourly_limit_and_waits_only_what_it_must(anon, monkeypatch):
    # owner, 2026-12-22: "¿no lo podemos ajustar un poco más?": 136 calls an hour were made of the 200 allowed
    now = [1_000_000.0]
    monkeypatch.setattr(igapi.time, "time", lambda: now[0])
    monkeypatch.setattr(igapi.time, "sleep", lambda s: now.__setitem__(0, now[0] + s))
    monkeypatch.setattr(igapi, "MIN_GAP", 2)
    made = []
    while len(made) < 500:
        try:
            igapi._wait_turn()
            made.append(now[0])
        except igapi.Full as full:
            now[0] += full.wait
    assert max(sum(t <= x < t + 3600 for x in made) for t in made) <= igapi.CAP < 200  # never over, in any rolling hour
    assert made[-1] - made[0] < 2.2 * 3600  # 190 at once, 190 an hour later, 120 the next
    now[0] += 3700
    igapi._note_usage('{"call_count": 75, "total_cputime": 1, "total_time": 3}')
    igapi._wait_turn()
    igapi._note_usage('{"call_count": 96, "total_cputime": 1, "total_time": 3}')  # someone else spent it (the Mac)
    with pytest.raises(igapi.Full):
        igapi._wait_turn()
    now[0] += igapi.FULL_RETRY + 1
    igapi._wait_turn()


def test_meta_s_too_many_calls_is_waited_for(anon, monkeypatch):
    api_on(monkeypatch, igapi.ApiError(4, None, "Application request limit reached"))
    with pytest.raises(igapi.Full) as e:
        igapi.fetch("salatren")
    assert e.value.wait == 300


def test_invalid_token_turns_the_api_off_and_tells_the_owner(anon, monkeypatch):
    """Owner, 2026-12-12: Facebook put the account through a check and invalidated the token (error 190)."""
    calls = api_on(monkeypatch, igapi.ApiError(190, 460, "Error validating access token"))
    notes = []
    from agenda import telegram
    monkeypatch.setattr(telegram, "notify", lambda t: notes.append(t) or True)
    ig.fetch("salatren")
    ig.fetch("sopajervia")
    assert len(calls) == 1 and len(notes) == 1 and "igapi setup" in notes[0]
    assert not igapi.configured()


def test_two_lanes_api_and_anonymous(anon, monkeypatch):
    """Owner, 2026-12-13: the API and the anonymous page at the same time. Known personal accounts skip the API;
    what the API can't read goes to the anonymous page; every account comes back once."""
    asked = []

    def get(path, token, version=igapi.VERSION, **params):
        u = params["fields"].split("(")[1].split(")")[0]
        asked.append(u)
        if u == "collective":
            raise igapi.ApiError(110, 2207013, "Invalid user id")
        return {"business_discovery": {"username": u, "name": u, "biography": "", "media": {"data": []}}}
    api_on(monkeypatch, {})
    monkeypatch.setattr(igapi, "_get", get)
    got = dict(ig.fetch_many(["salatren", "collective", "sopajervia"], personal={"sopajervia"}))
    assert sorted(asked) == ["collective", "salatren"]
    assert got["salatren"].pro is True and got["collective"].pro is False and got["sopajervia"].pro is False
    assert got["collective"].via == "anon"


def test_a_503_is_not_a_missing_account(anon, monkeypatch):
    """Owner, 2026-12-14: @pecho_cuchillo was marked missing after Instagram answered 503."""
    from instaloader.exceptions import ConnectionException

    class Down:
        def get_page_data(self, path):
            raise ConnectionException("503 Service Unavailable when accessing https://www.instagram.com/x/")
    monkeypatch.setattr(ig, "_context", lambda: Down())
    with pytest.raises(ig.Unreachable):
        ig.fetch_anon("pecho_cuchillo")
