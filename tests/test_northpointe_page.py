"""The Northpointe Bank page logic, in a real Chromium, on stand-in pages.

The stand-in copies what the live site was seen to do, with invented values:
every bank page needs the one-time Token its own links carry; the Documents
page holds a same-origin frame (IMG1151.ashx) with a search form; each search
answer carries a new CSRF token and the old one is refused; a document's
DocID is new on every search; "All Accounts" cannot be searched for EOY forms;
and every answer, good or bad, carries a hidden "Session Expired" line."""
import itertools
import json
import re
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
import pytest
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1] / "extension"
SHARED = (ROOT / "providers" / "shared.js").read_text()
SOURCE = (ROOT / "providers" / "northpointe.page.js").read_text()
HOST = "https://web5.secureinternetbank.com"
LOGIN = "/PBI_PBI1151/Login/072413926"
IMG = "/IMG_IMG1151/IMG1151.ashx"
ACCT_A = "aaaaaaaa-1111-4aaa-8aaa-aaaaaaaaaaaa"   # checking, invented
ACCT_B = "bbbbbbbb-2222-4bbb-8bbb-bbbbbbbbbbbb"   # the All In One Loan, invented
ALL = "-1"
FULL = {ACCT_A: "8880001111", ACCT_B: "8880002222"}   # invented account numbers
LAST4 = {ACCT_A: "1111", ACCT_B: "2222"}
NAME = "PAT EXAMPLE"
TODAY = date.today().strftime("%m/%d/%Y")
PDF = b"%PDF-1.4 stand-in"

TYPES = {
    ACCT_A: [("1525", "Checking eStatements", "12/08/2030"), ("14878", "EOY 1099-INT DDA", "03/14/2029")],
    ACCT_B: [("14882", "EOY 1098", "03/14/2029"), ("1575", "Loan Billing Statements", "12/08/2030"),
             ("1563", "Loan Payment Notices", "12/08/2030")],
}


def row_title(code, what, when, acct):
    return f"{code} - {what} - {when} - {FULL[acct]} - {NAME}"


# What each search finds: (account, type) -> [(title, pdf bytes)], in the order shown.
def found():
    return {
        (ACCT_A, "1525"): [(row_title("304", "Rendered DDA Account Statements", "12/1/2031", ACCT_A), PDF + b" A-dec"),
                           (row_title("304", "Rendered DDA Account Statements", "10/31/2031", ACCT_A), PDF + b" A-oct")],
        (ACCT_B, "1575"): [(row_title("412", "Loan Billing Statement", "11/15/2031", ACCT_B), PDF + b" B-nov-1"),
                           (row_title("413", "Loan Escrow Statement", "11/15/2031", ACCT_B), PDF + b" B-nov-2")],
        (ACCT_B, "14882"): [(row_title("501", "EOY 1098", "1/31/2031", ACCT_B), PDF + b" B-1098")],
    }


class Bank:
    """The stand-in bank: tokens, searches and documents, and what was asked."""

    def __init__(self, results=None):
        self.results = found() if results is None else results
        self.n = itertools.count(1)
        self.csrf = None            # the one token the next search may use
        self.docs = {}              # DocID -> pdf bytes, from any search so far
        self.asked = []             # (method, path, fields)
        self.searches = []          # (account, type, from, through)
        self.end_session_after: int | None = None
        self.unable = set()         # (account, type) answered "Unable to Process Request"
        self.alive = True
        self.pdf_status = 200

    def token(self):
        self.csrf = f"csrf{next(self.n):04d}"
        return self.csrf

    def frame(self, results_html=""):
        accounts = "".join(f'<option value="{a}" label="XXXX{LAST4[a]}">XXXX{LAST4[a]}</option>' for a in (ACCT_A, ACCT_B))
        types = "".join(f'<option value="{v}" rel="{f}">{t}</option>' for v, t, f in TYPES[ACCT_B])
        return f"""<!doctype html><html><head><title>Imaging - Document Search</title></head><body>
<div id="divBody"><form name="frmMain" id="frmMain" method="post">
<input type="hidden" name="PageName" id="PageName" value="DocumentSearch">
<input type="hidden" name="XMLGuid" id="XMLGuid" value="cccccccc-3333-4ccc-8ccc-cccccccccccc">
<input type="hidden" name="ChangedItems" id="ChangedItems" value="">
<input type="hidden" name="CSRFToken" id="CSRFToken" value="{self.token()}">
<table><tr><td><label class="ITIWebUILabel">Error</label></td></tr>
<tr><td><a class="ITIWebUILink">Session Expired: Return to Login Page and Retry Request</a></td></tr>
<tr><td><label class="ITIWebUILabel">Document Search</label></td></tr>
<tr><td><select name="AccountDD" id="AccountDD"><option value="EMPTY"></option>
<option value="{ALL}" label="All Accounts" selected>All Accounts</option>{accounts}</select>
<select name="DocumentTypeNumberDD" id="DocumentTypeNumberDD">{types}</select>
<input name="DateFrom" id="DateFrom" type="text"><input name="DateThrough" id="DateThrough" type="text">
<button type="button" id="Submit" onclick="window.pressed.push('Submit')">Submit</button></td></tr>
<tr><td><label class="ITIWebUILabel">Available Documents</label></td></tr>
<tr><td><div class="ITIWebUIGroupBox">{results_html or '0 - No Documents Available'}</div></td></tr>
</table></form></div></body></html>"""

    def results_html(self, acct, kind):
        rows = []
        for title, pdf in self.results.get((acct, kind), []):
            doc_id = f"dddddddd-{next(self.n):04d}-4ddd-8ddd-dddddddddddd"
            self.docs[doc_id] = pdf
            href = f"/IMG_IMG1151/IMG1151.ashx?Action=GetData&amp;DocID={doc_id}&amp;XMLGuid=cccccccc-3333-4ccc-8ccc-cccccccccccc"
            rows.append(f'<a target="_blank" href="{href}" title="{title}" class="ITIWebUILink" onclick="window.pressed.push(\'row\')">{title}</a>'
                        f'<a href="{href}&amp;fs=1" class="ITIWebUILink"><img alt="Save" title="Save"></a><br><br>')
        return "".join(rows)

    def respond(self, route):
        req = route.request
        url = urlsplit(req.url)
        if f"{url.scheme}://{url.netloc}" != HOST:
            return route.abort()
        q = parse_qs(url.query)
        fields = {k: v[0] for k, v in parse_qs(req.post_data or "").items()} if req.method == "POST" else {}
        self.asked.append((req.method, url.path, q, fields))
        def html(body, status=200):
            return route.fulfill(status=status, content_type="text/html; charset=utf-8", body=body)

        path = url.path
        if path.startswith("/PBI_PBI1151/") and path != LOGIN and "Token" not in q:
            return html(SECURITY_PAGE)
        if path == LOGIN:
            return html(LOGIN_PAGE)
        if path == "/PBI_PBI1151/Error/Security":
            return html(SECURITY_PAGE)
        if path == "/PBI_PBI1151":
            return html(home())
        if path.startswith("/PBI_PBI1151/Account/Detail/"):
            return html(detail(path.rsplit("/", 1)[1]))
        if path.startswith("/PBI_PBI1151/Account/Documents/"):
            return html(documents(path.rsplit("/", 1)[1]))
        if path == IMG and q.get("Action") == ["DocumentSearch"] and req.method == "GET":
            return html(self.frame())
        if path == IMG and req.method == "POST" and fields.get("Action") == "DocumentType":
            if fields.get("CSRFToken") != self.csrf:
                return html("Bad Request", 400)
            acct = fields.get("AccountId") or ""
            types = [{"DisplayValue": t, "Value": v, "FromDate": f, "Number": 365, "IsSelected": False} for v, t, f in TYPES.get(acct, [])]
            body = {"DocumentTypes": types, "Success": self.alive, "IsSessionAlive": self.alive, "Error": None}
            return route.fulfill(status=200, content_type="application/json", body=json.dumps(body))
        if path == IMG and req.method == "POST" and q.get("Action") == ["DocumentSearch"] and q.get("SubAction") == ["Submit"]:
            if fields.get("CSRFToken") != self.csrf:
                return html("Bad Request", 400)
            self.csrf = None
            acct, kind = fields.get("AccountDD"), fields.get("DocumentTypeNumberDD")
            self.searches.append((acct, kind, fields.get("DateFrom"), fields.get("DateThrough"), fields.get("ChangedItems")))
            # The live bank sends a redirect to /PBI_PBI1151/Error/Security; a
            # stand-in redirect would leave the test's routes, so the page it
            # lands on is answered here.
            if self.end_session_after is not None and len(self.searches) > self.end_session_after:
                return html(SECURITY_PAGE)
            if acct == ALL or (acct, kind) in self.unable:
                return html(UNABLE)
            return html(self.frame(self.results_html(acct, kind)))
        if path == IMG and q.get("Action") == ["GetData"]:
            doc = q.get("DocID", [""])[0]
            if self.pdf_status != 200:
                return html("<p>no</p>", self.pdf_status)
            if doc not in self.docs:
                return html("<p>Document not found</p>")
            return route.fulfill(status=200, content_type="application/pdf", body=self.docs[doc])
        return html("<h1>Not here</h1>", 404)


def nav():
    return ('<nav class="navbar navbar--menu"><a href="/PBI_PBI1151?Token=T1">Home</a>'
            '<a href="/PBI_PBI1151/Account/Detail?Token=T1">Accounts</a>'
            '<a href="/PBI_PBI1151/Transfer?Token=T1" onclick="window.pressed.push(\'Transfer\');return false">Transfer</a>'
            '<a href="/PBI_PBI1151/CheckFreeBuilder?Token=T1" onclick="window.pressed.push(\'Bill Payment\');return false">Bill Payment</a>'
            '<a href="/PBI_PBI1151/Account/Create?Token=T1" onclick="window.pressed.push(\'Add account\');return false">Add account Open a new account</a>'
            '<a href="/PBI_PBI1151/Logout?Token=T1" onclick="window.pressed.push(\'Log out\');return false">Log out</a></nav>')


def accounts():
    return ('<ul class="list--unstyled">'
            f'<li><a href="{HOST}/PBI_PBI1151/Account/Detail/{ACCT_A}?Token=T2">ALL IN ONE CHECKING &ndash; XXXX1111</a></li>'
            f'<li><a href="{HOST}/PBI_PBI1151/Account/Detail/{ACCT_B}?Token=T3">All In One Loan &ndash; XXXX2222</a></li></ul>')


def page(title, body):
    return (f"<!doctype html><html><head><title>Northpointe Bank | {title}</title></head><body>{nav()}<main>{body}</main>"
            '<div role="dialog" style="display:none"><h3>Session expiration warning</h3>'
            '<button onclick="window.pressed.push(\'Continue session\')">Continue session</button></div>'
            "<script>window.pressed = window.pressed || [];</script></body></html>")


def home():
    # As the live home page shows them: the account's name alone as the link,
    # its masked number beside it, not in it.
    tiles = "".join(
        f'<div class="tile"><a href="{HOST}/PBI_PBI1151/Account/Detail/{a}?Token=T{n}">{name}</a>'
        f'<dl><dt>Account</dt><dd>XXXX{LAST4[a]}</dd></dl></div>'
        for a, n, name in ((ACCT_A, 2, "ALL IN ONE CHECKING"), (ACCT_B, 3, "All In One Loan")))
    return page("Home", f"<h1>Home</h1><h2>Accounts</h2>{tiles}")


def detail(acct):
    return page("Loan account", f'<h1>All In One Loan &ndash; XXXX{LAST4.get(acct, "0000")}</h1>{accounts()}'
                f'<ul class="navbar nav--pills"><li><a href="/PBI_PBI1151/Account/Detail/{acct}?Token=T4">Details</a></li>'
                f'<li><a href="/PBI_PBI1151/Account/Documents/{acct}?Token=T5">Documents</a></li>'
                f'<li><a href="/PBI_PBI1151/Account/Categorize/{acct}?Token=T6">Categorize</a></li></ul>'
                '<h2>Transactions</h2><a href="/PBI_PBI1151/Launch/ViewTransaction/x?Token=T7">Finance Charge</a>')


def documents(acct):
    return page("Documents", f'<h1>All In One Loan &ndash; XXXX{LAST4.get(acct, "0000")}</h1>'
                f'<h2>Documents</h2><iframe src="{IMG}?Action=DocumentSearch&amp;XMLGuid=cccccccc-3333-4ccc-8ccc-cccccccccccc&amp;Token=T8" style="width:600px;height:400px"></iframe>')


LOGIN_PAGE = ('<!doctype html><title>Northpointe Bank | Log In</title><form><input name="user">'
              '<input type="password" name="password"><button>Log in</button></form>')
SECURITY_PAGE = "<!doctype html><title>Error</title><p>For security reasons, your session has ended. Log in again.</p>"
UNABLE = ('<!doctype html><title>Imaging - Document Search</title><div id="divBody"><input type="hidden" id="PageName" value="DocumentSearch">'
          '<label class="ITIWebUILabel">Error</label><label>Unable to Process Request</label></div>')


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


@pytest.fixture()
def tab(browser):
    t = browser.new_page()
    yield t
    t.close()


def open_at(tab, path, bank):
    tab.unroute("**/*")
    tab.route("**/*", bank.respond)
    tab.goto(HOST + path)
    tab.wait_for_load_state()
    if tab.query_selector("iframe"):
        tab.wait_for_function("() => { const f = document.querySelector('iframe'); return f && f.contentDocument && f.contentDocument.getElementById('AccountDD'); }")
    inject(tab)


def inject(tab):
    tab.add_script_tag(content=SHARED)
    tab.add_script_tag(content=SOURCE)


def call(tab, name, arg=None):
    return tab.evaluate("async ([n, a]) => globalThis.__sweep[n](a)", [name, arg])


def pressed(tab):
    return tab.evaluate("window.pressed || []")


def documents_page(acct=ACCT_B):
    return f"/PBI_PBI1151/Account/Documents/{acct}?Token=T5"


# --- where it is -------------------------------------------------------------

def test_the_sign_in_page_is_signed_out(tab):
    open_at(tab, LOGIN, Bank())
    assert call(tab, "readList", {"walk": True}) == {"state": "signed_out"}


def test_the_security_page_is_signed_out(tab):
    bank = Bank()
    open_at(tab, "/PBI_PBI1151/Error/Security", bank)
    assert call(tab, "readList", {"walk": True})["state"] == "signed_out"


def test_signed_in_in_a_tab_of_yours_is_ready_and_presses_nothing(tab):
    bank = Bank()
    open_at(tab, "/PBI_PBI1151?Token=T1", bank)
    asked = len(bank.asked)
    got = call(tab, "readList", {"walk": False})
    assert got["state"] == "ready"
    assert pressed(tab) == [] and len(bank.asked) == asked and "/PBI_PBI1151?Token=T1" in tab.url


def test_a_walk_follows_the_banks_own_links_to_documents_and_reads_them(tab):
    bank = Bank()
    open_at(tab, "/PBI_PBI1151?Token=T1", bank)
    with tab.expect_navigation():
        assert call(tab, "readList", {"walk": True}) == {"state": "walking"}
    assert re.search(r"/PBI_PBI1151/Account/Detail/[0-9a-f-]{36}\?Token=T[23]$", tab.url)
    inject(tab)
    with tab.expect_navigation():
        assert call(tab, "readList", {"walk": True}) == {"state": "walking"}
    assert "/PBI_PBI1151/Account/Documents/" in tab.url and tab.url.endswith("Token=T5")
    tab.wait_for_function("() => document.querySelector('iframe')?.contentDocument?.getElementById('AccountDD')")
    inject(tab)
    got = call(tab, "readList", {"walk": True})
    assert got["state"] == "ok" and len(got["docs"]) == 4
    # Never an address without the bank's own token: that ends the session.
    assert all(m == "POST" or p == LOGIN or "Token" in q or p == IMG for m, p, q, _ in bank.asked), bank.asked
    assert pressed(tab) == []


def test_a_walk_on_a_page_with_no_account_stops(tab):
    bank = Bank()
    tab.route("**/*", bank.respond)
    tab.goto(HOST + "/PBI_PBI1151?Token=T1")
    tab.evaluate("document.querySelectorAll('.tile').forEach((t) => t.remove())")
    inject(tab)
    got = call(tab, "readList", {"walk": True})
    assert got["state"] == "stopped" and "account" in got["why"].lower()
    assert pressed(tab) == []


# --- the list ------------------------------------------------------------------

def test_the_list_is_every_account_and_kind_newest_first(tab):
    bank = Bank()
    open_at(tab, documents_page(), bank)
    got = call(tab, "readList", {"walk": True})
    assert got["state"] == "ok"
    assert [(d["id"], d["date"], d["title"], d["method"]) for d in got["docs"]] == [
        ("1525-1111-2031-12-01-304", "2031-12-01", "Checking eStatements x1111", "fetch"),
        ("1575-2222-2031-11-15-412", "2031-11-15", "Loan Billing Statements x2222 412", "fetch"),
        ("1575-2222-2031-11-15-413", "2031-11-15", "Loan Billing Statements x2222 413", "fetch"),
        ("1525-1111-2031-10-31-304", "2031-10-31", "Checking eStatements x1111", "fetch"),
    ]
    # A year-end tax form's tax year is not shown, so it is named for saving by hand.
    assert got["note"] == "Northpointe lists EOY 1098 (x2222). Save year-end tax forms by hand from Documents."
    assert pressed(tab) == []


def test_each_account_and_kind_is_searched_alone_from_its_own_oldest_day_to_today(tab):
    bank = Bank()
    open_at(tab, documents_page(), bank)
    call(tab, "readList", {"walk": True})
    wanted = {(a, v, f) for a, kinds in TYPES.items() for v, _, f in kinds}
    assert {(a, k, f) for a, k, f, _, _ in bank.searches} == wanted
    assert all(t == TODAY for _, _, _, t, _ in bank.searches)
    assert all(a != ALL for a, *_ in bank.searches)
    # The dates go in the page's own ChangedItems list, as the page sends them.
    for _, _, f, t, changed in bank.searches:
        assert f'<Item Path="DateFrom">{f}</Item>' in changed and f'<Item Path="DateThrough">{t}</Item>' in changed


def test_nothing_of_the_account_holder_is_kept(tab):
    bank = Bank()
    open_at(tab, documents_page(), bank)
    got = call(tab, "readList", {"walk": True})
    text = json.dumps(got)
    for secret in [*FULL.values(), NAME, ACCT_A, ACCT_B, "dddddddd", "csrf"]:
        assert secret not in text


def test_the_list_is_read_once_per_page(tab):
    bank = Bank()
    open_at(tab, documents_page(), bank)
    first = call(tab, "readList", {"walk": True})
    n = len(bank.searches)
    inject(tab)   # the engine loads the recipe again before each call
    assert call(tab, "readList", {"walk": True}) == first
    assert len(bank.searches) == n


def test_a_row_this_cannot_read_stops_with_the_rest(tab):
    results = found()
    results[(ACCT_A, "1525")].append(("Statement for you", PDF))
    bank = Bank(results)
    open_at(tab, documents_page(), bank)
    got = call(tab, "readList", {"walk": True})
    # Every row of that search goes, since the one unread could be a twin.
    assert got["state"] == "stopped" and "could not be read" in got["why"]
    assert [d["id"] for d in got["docs"]] == ["1575-2222-2031-11-15-412", "1575-2222-2031-11-15-413"]
    assert got["why"].endswith("Save year-end tax forms by hand from Documents.")


def test_a_search_the_bank_cannot_answer_stops_with_the_rest(tab):
    bank = Bank()
    bank.unable.add((ACCT_B, "1563"))
    open_at(tab, documents_page(), bank)
    got = call(tab, "readList", {"walk": True})
    assert got["state"] == "stopped" and got["docs"]
    assert "Loan Payment Notices" in got["why"]


def test_a_session_ended_mid_list_is_signed_out(tab):
    bank = Bank()
    bank.end_session_after = 1
    open_at(tab, documents_page(), bank)
    assert call(tab, "readList", {"walk": True})["state"] == "signed_out"


def test_a_session_the_bank_says_is_over_is_signed_out(tab):
    bank = Bank()
    bank.alive = False
    open_at(tab, documents_page(), bank)
    assert call(tab, "readList", {"walk": True})["state"] == "signed_out"


# --- one PDF ------------------------------------------------------------------

def listed(tab, bank):
    open_at(tab, documents_page(), bank)
    return {d["id"]: d for d in call(tab, "readList", {"walk": True})["docs"]}


def pdf_of(got):
    import base64
    return base64.b64decode(got["base64"])


def test_each_pdf_is_found_again_by_a_new_search_and_fetched(tab):
    bank = Bank()
    docs = listed(tab, bank)
    for doc_id, want in [("1575-2222-2031-11-15-413", b" B-nov-2"), ("1575-2222-2031-11-15-412", b" B-nov-1"),
                         ("1525-1111-2031-10-31-304", b" A-oct")]:
        got = call(tab, "fetchPdf", docs[doc_id])
        assert got["ok"], got
        assert pdf_of(got) == PDF + want
    gets = [q for m, p, q, _ in bank.asked if q.get("Action") == ["GetData"]]
    assert all("fs" not in q for q in gets)
    assert pressed(tab) == []


def test_a_pdf_that_is_not_one_is_not_kept(tab):
    results = found()
    results[(ACCT_A, "1525")][0] = (results[(ACCT_A, "1525")][0][0], b"<html>sign in</html>")
    bank = Bank(results)
    docs = listed(tab, bank)
    got = call(tab, "fetchPdf", docs["1525-1111-2031-12-01-304"])
    assert got["ok"] is False


def test_a_pdf_whose_session_ended_says_so(tab):
    bank = Bank()
    docs = listed(tab, bank)
    bank.end_session_after = len(bank.searches)
    got = call(tab, "fetchPdf", docs["1525-1111-2031-12-01-304"])
    assert got["ok"] is False and got.get("signedOut") is True


def test_a_pdf_no_longer_listed_is_not_guessed(tab):
    bank = Bank()
    docs = listed(tab, bank)
    bank.results[(ACCT_A, "1525")] = bank.results[(ACCT_A, "1525")][:1]
    got = call(tab, "fetchPdf", docs["1525-1111-2031-10-31-304"])
    assert got["ok"] is False and "no longer" in got["why"]


@pytest.mark.parametrize("doc", [
    {"id": "../../x", "date": "2031-12-01", "method": "fetch"},
    {"id": "1525-1111-2031-12-01-304", "date": "2031-12-02", "method": "fetch"},
    {"id": "1525-9999-2031-12-01-304", "date": "2031-12-01", "method": "fetch"},
    {"id": "1525-1111-2031-12-01", "date": "2031-12-01", "method": "fetch"},
    {"id": "14882-2222-2031-01-31-501", "date": "2031-01-31", "method": "fetch"},
    None,
])
def test_a_doc_this_did_not_list_is_refused_without_asking_the_bank(tab, doc):
    bank = Bank()
    listed(tab, bank)
    n = len(bank.asked)
    got = call(tab, "fetchPdf", doc)
    assert got["ok"] is False
    assert len(bank.asked) == n


# --- what the review asked for ----------------------------------------------

def test_an_id_finds_the_same_pdf_when_the_bank_shows_rows_the_other_way_round(tab):
    bank = Bank()
    docs = listed(tab, bank)
    bank.results[(ACCT_B, "1575")].reverse()
    assert pdf_of(call(tab, "fetchPdf", docs["1575-2222-2031-11-15-412"])) == PDF + b" B-nov-1"
    assert pdf_of(call(tab, "fetchPdf", docs["1575-2222-2031-11-15-413"])) == PDF + b" B-nov-2"


def test_a_new_document_leaves_the_ids_already_saved_alone(tab):
    bank = Bank()
    before = set(listed(tab, bank))
    bank.results[(ACCT_A, "1525")].append((row_title("305", "Rendered DDA Notice", "12/1/2031", ACCT_A), PDF + b" A-new"))
    tab.evaluate("globalThis.__northpointe.lists = new WeakMap()")
    after = {d["id"] for d in call(tab, "readList", {"walk": True})["docs"]}
    assert before < after and after - before == {"1525-1111-2031-12-01-305"}


def test_two_rows_that_cannot_be_told_apart_are_not_listed(tab):
    results = found()
    results[(ACCT_A, "1525")].append((row_title("304", "Rendered DDA Account Statements", "12/1/2031", ACCT_A), PDF + b" A-twin"))
    bank = Bank(results)
    open_at(tab, documents_page(), bank)
    got = call(tab, "readList", {"walk": True})
    assert got["state"] == "stopped" and "told apart" in got["why"]
    assert [d["id"] for d in got["docs"]] == ["1575-2222-2031-11-15-412", "1575-2222-2031-11-15-413", "1525-1111-2031-10-31-304"]


def _frame_change(tab, js):
    tab.evaluate("(js) => new Function('d', js)(document.querySelector('iframe').contentDocument)", js)


def test_two_accounts_ending_in_the_same_four_digits_stop(tab):
    bank = Bank()
    open_at(tab, documents_page(), bank)
    _frame_change(tab, "d.getElementById('AccountDD').options[3].textContent = 'XXXX1111'")
    got = call(tab, "readList", {"walk": True})
    assert got["state"] == "stopped" and "same four digits" in got["why"] and bank.searches == []


def test_an_account_this_cannot_read_stops_rather_than_being_left_out(tab):
    bank = Bank()
    open_at(tab, documents_page(), bank)
    _frame_change(tab, "d.getElementById('AccountDD').options[3].textContent = 'Home Equity Line'")
    got = call(tab, "readList", {"walk": True})
    assert got["state"] == "stopped" and "could not be read" in got["why"]


def test_an_answer_with_neither_rows_nor_none_found_stops(tab):
    bank = Bank()
    real = bank.frame
    bank.frame = lambda results_html="": real(results_html).replace("0 - No Documents Available", "Please try later")
    open_at(tab, documents_page(), bank)
    got = call(tab, "readList", {"walk": True})
    assert got["state"] == "stopped" and "not a list this reads" in got["why"]


def test_a_later_sweep_searches_again(tab):
    bank = Bank()
    open_at(tab, documents_page(), bank)
    call(tab, "readList", {"walk": True})
    n = len(bank.searches)
    bank.results[(ACCT_A, "1525")].insert(0, (row_title("304", "Rendered DDA Account Statements", "12/31/2031", ACCT_A), PDF))
    tab.evaluate("(() => { const k = globalThis.__northpointe; k.lists.get(document.querySelector('iframe').contentDocument).at -= 4 * 60 * 1000; })()")
    got = call(tab, "readList", {"walk": True})
    assert len(bank.searches) > n and got["docs"][0]["id"] == "1525-1111-2031-12-31-304"


def test_a_pdf_is_not_fetched_once_its_search_holds_a_row_this_cannot_read(tab):
    bank = Bank()
    docs = listed(tab, bank)
    bank.results[(ACCT_A, "1525")].insert(1, ("Statement for you", PDF + b" odd"))
    bank.results[(ACCT_A, "1525")].insert(2, (row_title("304", "Rendered DDA Account Statements", "12/1/2031", ACCT_A), PDF + b" twin"))
    got = call(tab, "fetchPdf", docs["1525-1111-2031-12-01-304"])
    assert got["ok"] is False and "could not be read" in got["why"]
