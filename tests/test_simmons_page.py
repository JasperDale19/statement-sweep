"""The Simmons Bank page logic, in a real Chromium, on stand-in pages.
Every value is invented, in the shape of PaperPull's fixtures."""
import base64
import hashlib
import json
from pathlib import Path
import pytest
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1] / "extension"
BASE = "https://login.simmonsbank.com"
USER = "0a1b2c3d-1111-4222-8333-944455556666"
ACCOUNT = "7e7e7e7e-2222-4333-8444-955566667777"
D1 = "11111111-aaaa-4bbb-8ccc-000000000001"
D2 = "11111111-aaaa-4bbb-8ccc-000000000002"
D3 = "11111111-aaaa-4bbb-8ccc-000000000003"
START = "2023-10-15"
LIST = f"/a/consumer/api/v0/users/{USER}/documents/all"
ACCT = "RE ARM 90000042 (x0042)"
TYPES = {"statement": "Statement", "notice": "Notice", "tax": "Tax"}


def doc(did, kind, title, date):
    return {"documentId": did, "documentType": kind, "documentTitle": title, "description": None,
            "date": date, "documentFilename": "RE-ARM.pdf", "accountIds": [ACCOUNT]}


DOCS = [doc(D2, "notice", "Prime Rate Notice August 2031", "2031-08-20"),
        doc(D1, "statement", "Loan Periodic Statement October 2031", "2031-10-13"),
        doc(D3, "tax", "2030 Tax Reporting January 2031", "2031-01-24")]


def rows(docs, acct=ACCT):
    return [f"{d['documentTitle']} {TYPES[d['documentType']]}, {acct}" for d in docs]


def page_html(texts, asks=True):
    script = """customElements.define('jha-list-item', class extends HTMLElement {
      connectedCallback() { this.attachShadow({mode: 'open'}).innerHTML = '<button>' + this.dataset.t + '</button>'; }});"""
    ask = f"fetch('{LIST}?startDate={START}');" if asks else ""
    items = "".join(f'<jha-list-item role="listitem" data-t="{t}"></jha-list-item>' for t in texts)
    return f"<!doctype html><script>{script}{ask}</script>{items}"


@pytest.fixture(scope="module")
def tab():
    with sync_playwright() as p:
        b = p.chromium.launch()
        t = b.new_page()
        yield t
        b.close()


def load(tab, path, body, answer=None, settings=None, pdf=None):
    answer = {"documents": DOCS} if answer is None else answer
    settings = {"settings": {"documentStartDate": START}} if settings is None else settings

    def route(r):
        url = r.request.url
        if LIST in url:
            if isinstance(answer, dict) and "status" in answer:
                r.fulfill(**answer)
            else:
                r.fulfill(status=200, content_type="application/json", body=json.dumps(answer))
        elif url.endswith("/documents/settings/institution"):
            r.fulfill(status=200, content_type="application/json", body=json.dumps(settings))
        elif f"/users/{USER}/documents/" in url and pdf:
            r.fulfill(**pdf)
        else:
            r.fulfill(status=200, content_type="text/html", body=body)
    tab.goto("about:blank")
    tab.unroute("**/*")
    tab.route("**/*", route)
    tab.goto(BASE + path)
    tab.add_script_tag(content=(ROOT / "providers" / "shared.js").read_text())
    tab.add_script_tag(content=(ROOT / "providers" / "simmons.page.js").read_text())
    if LIST in body:
        tab.wait_for_function("performance.getEntriesByType('resource').some(e => e.name.includes('documents/all'))")


def read(tab):
    return tab.evaluate("__sweep.readList()")


def fetched(tab, doc_id):
    return tab.evaluate("(docId) => __sweep.fetchPdf({id: 'any', docId})", doc_id)


def key(kind, date, last4, sort):
    """sort: the title without month names, numbers or case."""
    return f"{kind}-x{last4}-{date}-t{hashlib.sha256(sort.encode()).hexdigest()[:16]}"


GOOD = page_html(rows(DOCS))


def test_the_list_is_read_newest_first_with_the_banks_own_dates(tab):
    load(tab, "/documents", GOOD)
    assert read(tab) == {"state": "ok", "docs": [
        {"id": key("statement", "2031-10-13", "0042", "loan periodic statement"), "docId": D1, "date": "2031-10-13", "kind": "statement",
         "title": "Loan Periodic Statement October 2031", "method": "fetch"},
        {"id": key("notice", "2031-08-20", "0042", "prime rate notice"), "docId": D2, "date": "2031-08-20", "kind": "notice",
         "title": "Prime Rate Notice August 2031", "method": "fetch"},
        {"id": key("tax", "2031-01-24", "0042", "2030 tax reporting 2031"), "docId": D3, "date": "2031-01-24", "kind": "tax",
         "title": "2030 Tax Reporting January 2031", "method": "fetch"}]}


@pytest.mark.parametrize("path", ["/login", "/logout/now", "/signin"])
def test_a_sign_in_address_is_signed_out(tab, path):
    load(tab, path, "<p>Welcome</p>")
    assert read(tab) == {"state": "signed_out"}


def test_a_password_field_inside_a_shadow_root_is_signed_out(tab):
    body = """<x-login></x-login><script>customElements.define('x-login', class extends HTMLElement {
      connectedCallback() { this.attachShadow({mode: 'open'}).innerHTML = '<input type=password>'; }});</script>"""
    load(tab, "/documents", body)
    assert read(tab) == {"state": "signed_out"}


@pytest.mark.parametrize("answer", [
    {"status": 401, "body": ""},
    {"status": 403, "body": ""},
    {"status": 200, "content_type": "text/html", "body": "<html>sign in</html>"}])
def test_a_signed_out_answer_to_the_list_is_signed_out(tab, answer):
    load(tab, "/documents", GOOD, answer=answer)
    assert read(tab) == {"state": "signed_out"}


def test_a_security_check_needs_the_person(tab):
    load(tab, "/documents", "<h1>Enter the code we sent</h1>")
    assert read(tab) == {"state": "challenge"}


def test_a_page_that_never_asked_for_its_list_is_not_the_list_yet(tab):
    load(tab, "/documents", page_html(rows(DOCS), asks=False))
    assert read(tab) == {"state": "no_list"}


def test_another_page_is_not_the_list_yet(tab):
    load(tab, "/dashboard", "<p>hello</p>")
    assert read(tab) == {"state": "no_list"}


@pytest.mark.parametrize("change", [
    lambda d: d.update(date="2031-02-31"),
    lambda d: d.update(date="10/13/2031"),
    lambda d: d.update(date="2020-01-01"),
    lambda d: d.update(documentId="../../etc"),
    lambda d: d.update(documentType="letter"),
    lambda d: d.update(documentFilename="a.html"),
    lambda d: d.update(accountIds=[ACCOUNT, "other"]),
    lambda d: d.update(cursor="more")])
def test_a_document_this_cannot_trust_stops(tab, change):
    bad = json.loads(json.dumps(DOCS))
    change(bad[0])
    load(tab, "/documents", page_html(rows(DOCS)), answer={"documents": bad})
    assert read(tab)["state"] == "stopped"


def test_a_key_that_may_say_there_is_more_stops(tab):
    load(tab, "/documents", GOOD, answer={"documents": DOCS, "nextCursor": "x"})
    assert read(tab)["state"] == "stopped"


OTHER = "7e7e7e7e-2222-4333-8444-955566668888"
ACCT2 = "PERSONAL CHECKING 55501234 (x1234)"
D4 = "11111111-aaaa-4bbb-8ccc-000000000004"
D5 = "11111111-aaaa-4bbb-8ccc-000000000005"


def of(account, d):
    d = json.loads(json.dumps(d))
    d["accountIds"] = [account]
    return d


# A second account with a statement of the same title and date as the loan's.
SECOND = [of(OTHER, doc(D4, "statement", "Loan Periodic Statement October 2031", "2031-10-13")),
          of(OTHER, doc(D5, "statement", "Checking Statement September 2031", "2031-09-30"))]
BOTH = DOCS + SECOND
BOTH_ROWS = rows(DOCS) + rows(SECOND, ACCT2)


def test_every_account_on_the_list_is_read_at_once(tab):
    load(tab, "/documents", page_html(BOTH_ROWS), answer={"documents": BOTH})
    got = read(tab)
    assert got["state"] == "ok" and "more" not in got
    assert {(d["docId"], d["title"]) for d in got["docs"]} == {
        (D1, "Loan Periodic Statement October 2031 (x0042)"), (D2, "Prime Rate Notice August 2031 (x0042)"),
        (D3, "2030 Tax Reporting January 2031 (x0042)"), (D4, "Loan Periodic Statement October 2031 (x1234)"),
        (D5, "Checking Statement September 2031 (x1234)")}
    assert len({d["id"] for d in got["docs"]}) == 5


def test_the_ids_of_one_account_stay_the_same_with_a_second_account(tab):
    load(tab, "/documents", GOOD)
    alone = {d["id"]: d["date"] for d in read(tab)["docs"]}
    load(tab, "/documents", page_html(BOTH_ROWS), answer={"documents": BOTH})
    both = {d["id"]: d["date"] for d in read(tab)["docs"]}
    assert alone.items() <= both.items()


def test_a_walk_reads_the_same_and_presses_nothing(tab):
    load(tab, "/documents", page_html(BOTH_ROWS) + "<script>window.pressed = []; document.addEventListener('click', (e) => pressed.push(1), true);</script>",
         answer={"documents": BOTH})
    plain = read(tab)
    walked = tab.evaluate("__sweep.readList({walk: true})")
    assert walked == plain and walked["state"] == "ok"
    assert tab.evaluate("window.pressed") == []


def test_a_second_account_the_page_does_not_draw_stops(tab):
    load(tab, "/documents", GOOD, answer={"documents": BOTH})
    assert read(tab)["state"] == "stopped"


def test_rows_under_the_wrong_account_stop(tab):
    swapped = rows(DOCS[:1], ACCT2) + rows(DOCS[1:]) + rows(SECOND[:1]) + rows(SECOND[1:], ACCT2)
    load(tab, "/documents", page_html(swapped), answer={"documents": BOTH})
    got = read(tab)
    assert got["state"] == "stopped" and "not the rows" in got["why"]


def test_two_accounts_that_cannot_be_told_apart_stop(tab):
    twin = [of(OTHER, dict(d, documentId=d["documentId"][:-1] + "9")) for d in DOCS[:1]]
    load(tab, "/documents", page_html(rows(DOCS[:1]) + rows(twin, ACCT2)), answer={"documents": DOCS[:1] + twin})
    got = read(tab)
    assert got["state"] == "stopped" and "told apart" in got["why"]


def test_two_accounts_with_one_last_four_stop(tab):
    load(tab, "/documents", page_html(rows(DOCS) + rows(SECOND, "PERSONAL CHECKING 90010042 (x0042)")),
         answer={"documents": BOTH})
    got = read(tab)
    assert got["state"] == "stopped" and "four digits" in got["why"]


def test_a_list_asked_from_a_later_day_than_the_banks_stops(tab):
    load(tab, "/documents", GOOD, settings={"settings": {"documentStartDate": "2020-01-01"}})
    assert "first day" in read(tab)["why"]


def test_rows_that_do_not_match_the_answer_stop(tab):
    load(tab, "/documents", page_html(rows(DOCS[:2])))
    assert read(tab)["state"] == "stopped"


def test_a_row_whose_text_cannot_be_read_stops(tab):
    load(tab, "/documents", page_html(rows(DOCS) + ["Something odd (x0042)"]))
    assert read(tab)["state"] == "stopped"


def test_an_official_pdf_comes_back_whole(tab):
    data = b"%PDF-1.7 " + bytes(range(256)) * 400
    load(tab, "/documents", GOOD, pdf=dict(status=200, content_type="application/pdf", body=data))
    got = fetched(tab, D1)
    assert got["ok"] and base64.b64decode(got["base64"]) == data and got["size"] == len(data)


def test_html_labelled_as_a_pdf_is_not_kept(tab):
    load(tab, "/documents", GOOD, pdf=dict(status=200, content_type="application/pdf", body=b"<html>sign in</html>"))
    assert fetched(tab, D1)["ok"] is False


def test_a_refused_pdf_says_signed_out(tab):
    load(tab, "/documents", GOOD, pdf=dict(status=401, body=""))
    assert fetched(tab, D1) == {"ok": False, "signedOut": True, "why": "The site asked for a sign-in."}


def test_a_bad_id_is_refused_before_any_request(tab):
    load(tab, "/documents", GOOD)
    assert fetched(tab, "../../etc")["ok"] is False


def test_ids_stay_the_same_when_the_bank_hands_out_new_document_ids(tab):
    """Simmons gives every document a new id each session. The sweep must
    know a statement it saved before, so its id comes from what lasts."""
    load(tab, "/documents", GOOD)
    first = {d["id"] for d in read(tab)["docs"]}
    renamed = [dict(d, documentId="3" + d["documentId"][1:]) for d in DOCS]
    load(tab, "/documents", GOOD, answer={"documents": renamed})
    again = read(tab)["docs"]
    assert {d["id"] for d in again} == first
    assert {d["docId"] for d in again} == {d["documentId"] for d in renamed}


def test_two_documents_alike_in_all_but_their_bank_id_keep_the_banks_ids(tab):
    """Alike in all that lasts, neither may be taken for the other: each
    keeps its bank id, so a reordered list can never skip one unsaved."""
    twin = D1[:-1] + "9"
    twice = DOCS + [dict(DOCS[1], documentId=twin)]
    load(tab, "/documents", page_html(rows(twice)), answer={"documents": twice})
    got = read(tab)
    alike = key("statement", "2031-10-13", "0042", "loan periodic statement")
    assert got["state"] == "ok"
    assert key("notice", "2031-08-20", "0042", "prime rate notice") in {d["id"] for d in got["docs"]}
    one_word = lambda u: u.replace("-", "")  # noqa: E731
    assert sorted(d["id"] for d in got["docs"] if d["id"].startswith(alike)) == sorted(
        [f"{alike}-b{one_word(D1)}", f"{alike}-b{one_word(twin)}"])


def test_a_title_that_looks_like_a_repeat_is_its_own_document(tab):
    titles = ["Rate Update", "Rate Update", "Rate Update:2"]
    three = [doc(D1[:-1] + str(i + 4), "notice", t, "2031-05-01") for i, t in enumerate(titles)]
    load(tab, "/documents", page_html(rows(three)), answer={"documents": three})
    got = read(tab)
    assert got["state"] == "ok" and len({d["id"] for d in got["docs"]}) == 3


def test_no_title_is_in_an_id(tab):
    load(tab, "/documents", GOOD)
    assert all("Statement" not in d["id"] and "Notice" not in d["id"] for d in read(tab)["docs"])


def test_one_accounts_statements_share_a_series_and_tax_forms_read_as_tax(tab):
    """cadence.js takes the date out of an id to group one account's
    statements, and looks for "tax" in it."""
    months = [doc(D1, "statement", "Loan Periodic Statement October 2031", "2031-10-13"),
              doc(D2, "statement", "Loan Periodic Statement Sept. 2031", "2031-09-11"),
              doc(D3, "tax", "Annual Summary", "2031-01-24")]
    load(tab, "/documents", page_html(rows(months)), answer={"documents": months})
    ids = sorted(d["id"] for d in read(tab)["docs"])
    assert ids == sorted([key("statement", "2031-09-11", "0042", "loan periodic statement"),
                          key("statement", "2031-10-13", "0042", "loan periodic statement"),
                          key("tax", "2031-01-24", "0042", "annual summary")])


def test_a_retitled_document_on_the_same_day_is_a_new_one(tab):
    load(tab, "/documents", GOOD)
    before = {d["id"] for d in read(tab)["docs"]}
    retitled = [dict(DOCS[1], documentTitle="Corrected Loan Statement October 2031")] + [DOCS[0], DOCS[2]]
    load(tab, "/documents", page_html(rows(retitled)), answer={"documents": retitled})
    after = {d["id"] for d in read(tab)["docs"]}
    assert len(after - before) == 1


def test_forms_for_different_years_on_one_day_stay_apart(tab):
    forms = [doc(D1, "tax", "2029 Tax Reporting January 2031", "2031-01-24"),
             doc(D2, "tax", "2030 Tax Reporting January 2031", "2031-01-24")]
    load(tab, "/documents", page_html(rows(forms)), answer={"documents": forms})
    ids = [d["id"] for d in read(tab)["docs"]]
    assert len(set(ids)) == 2 and not any("-b" in i for i in ids)


def test_a_tax_form_for_another_year_listed_alone_later_is_a_new_one(tab):
    """Simmons may list last year's form, then this year's in its place
    on the same date: the second must not be taken for the first."""
    first = [doc(D1, "tax", "2030 Tax Reporting", "2031-12-31")]
    load(tab, "/documents", page_html(rows(first)), answer={"documents": first})
    before = read(tab)["docs"][0]["id"]
    later = [doc(D2, "tax", "2031 Tax Reporting", "2031-12-31")]
    load(tab, "/documents", page_html(rows(later)), answer={"documents": later})
    assert read(tab)["docs"][0]["id"] != before
