"""/acerca/ and /directorio/, pages of their own (sections.py; owner, 2026-12-28)."""
import re

from agenda import config, sections


def test_the_about_page_has_the_templates_text_and_no_address(site):
    _, out, _ = site
    h = (out / "acerca" / "index.html").read_text()
    assert "Por qué «underground»" in h and "noindex" not in h and "${" not in h and "`" not in h
    assert "/\\blame\\b/" in h and "/\\\\blame" not in h  # one bar, as the page shows it
    assert 'href="/directorio/"' in h and 'class="mailto"' in h
    text = re.sub(r"<(script|style)\b.*?</\1>", "", h, flags=re.S)
    assert "mailto:" not in h and "@agendaunderground.es" not in text


def test_the_page_puts_the_address_together(site, page):
    page.goto(site[0] + "acerca/")
    links = page.locator('.about a[href^="mailto:"]')
    assert links.count() >= 1 and all("@" in links.nth(i).inner_text() for i in range(links.count()))


def test_what_depends_on_the_bot_and_the_counter(monkeypatch):
    t = (config.ROOT / "agenda" / "templates" / "index.html").read_text()
    monkeypatch.setattr(config, "FOLLOW_BOT", "UnBot"), monkeypatch.setattr(config, "GOATCOUNTER", "codigo")
    h = sections.about_html(t)
    assert "@UnBot" in h and "El responsable de esos datos es" in h and "https://codigo.goatcounter.com/" in h
    monkeypatch.setattr(config, "FOLLOW_BOT", ""), monkeypatch.setattr(config, "GOATCOUNTER", "")
    h = sections.about_html(t)
    assert "Avisos por Telegram" not in h and "GoatCounter" not in h


def test_the_directory_page_leads_to_each_province(site):
    _, out, _ = site
    h = (out / "directorio" / "index.html").read_text()
    assert 'href="/?prov=granada#directorio">Granada</a>' in h and "noindex" not in h
    assert all(f"agendaunderground.es/{p}/</loc>" in (out / "sitemap.xml").read_text() for p in ("acerca", "directorio"))
    assert "/directorio/)" in (out / "llms.txt").read_text()


def test_the_footer_links_are_pages_but_a_click_stays_here(site, page):
    page.goto(site[0])
    page.wait_for_selector("#list article.ev")
    assert page.locator("#aboutLink").get_attribute("href") == "acerca/" and page.locator("#dirLink").get_attribute("href") == "directorio/"
    page.evaluate("document.getElementById('dirLink').click()")
    assert page.locator("#directory").is_visible() and page.url.endswith("#directorio")


def test_the_about_tab_keeps_the_header(site, page):
    # owner, 2026-12-28: "perdemos parte del header, ¿por qué?"
    page.goto(site[0])
    page.wait_for_selector("#list article.ev")
    page.click("#aboutTop")
    assert page.locator("#tabDir").is_visible() and page.locator("#aboutTop").get_attribute("aria-pressed") == "true"
    assert not page.locator("#filters").is_visible() and page.locator("#tabAgenda").get_attribute("aria-pressed") == "false"
    page.click("#tabDir")
    assert page.locator("#directory").is_visible() and not page.locator("#about").is_visible() and page.url.endswith("#directorio")
    assert page.locator("#kindRow").is_visible()
    page.click("#aboutTop")
    assert not page.locator("#kindRow").is_visible() and not page.locator("#directory").is_visible()
    page.click("#tabAgenda")
    assert page.locator("#list article.ev").first.is_visible() and "#" not in page.url
