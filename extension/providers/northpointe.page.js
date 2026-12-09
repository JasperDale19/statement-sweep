// Runs inside Northpointe Bank's own personal banking page, where the sign-in
// already lives. Reads and downloads only.
//
// Northpointe's personal banking (web5.secureinternetbank.com/PBI_PBI1151)
// needs a one-time Token in every address, which only the bank's own links
// carry. A page asked for without one ends the session ("For security
// reasons, your session has ended"). So this never opens an address: in a
// tab the sweep opened, after you sign in, it presses the bank's own links,
// one at a time and nothing else: an account in the accounts list, then that
// account's Documents tab. In a tab of yours it answers "ready", so the sweep
// carries on in that tab rather than opening a second one.
//
// The Documents tab holds a same-origin frame, the bank's document search
// (/IMG_IMG1151/IMG1151.ashx). It has no list of its own: it shows what a
// search finds. So the list is read the way the page itself reads it, and
// only that:
//
//   * For each account in the search's Account menu (never "All Accounts":
//     the bank refuses it for tax forms), the page's own "DocumentType" POST
//     names the kinds of document that account has, and how far back each
//     can be searched (its FromDate: about a year for statements, nearer
//     three for tax forms).
//   * For each kind, the page's own search POST (IMG1151.ashx?Action=
//     DocumentSearch&SubAction=Submit) with the form's own hidden fields,
//     that account, that kind, and the dates from its FromDate to today, put
//     in the page's ChangedItems list as the page does when the dates are
//     typed. It only reads. Each answer carries the CSRF token the next one
//     needs, so the searches go one at a time, and the list is read once per
//     page.
//
// A document's DocID is new on every search, so a document's id here is
// built from parts every search gives again: the kind's number, the
// account's last four digits, the document's own date and the bank's form
// number at the start of its row. fetchPdf searches that account and kind
// again, finds the same row, and GETs its own GetData address on the same
// host. No account number, name, DocID or token is kept, logged or put in a
// title. Year-end tax forms are named in a note for saving by hand, since
// no live one has yet shown which tax year it is for.
(() => {
  const HOST = "web5.secureinternetbank.com";
  const BANK = "/PBI_PBI1151";
  const IMG = "/IMG_IMG1151/IMG1151.ashx";
  const SEARCH = `${IMG}?Action=DocumentSearch&SubAction=Submit`;
  const GUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
  const ACCOUNT_PATH = /^\/PBI_PBI1151\/Account\/(Detail|Documents)\/([0-9a-f-]{36})$/i;
  const MASKED = /^X+([0-9]{4})$/;
  const KIND = /^[0-9]{1,6}$/;
  const MDY = /^([0-9]{1,2})\/([0-9]{1,2})\/([0-9]{4})$/;
  // "304 - Rendered DDA Account Statements - 12/1/2026 - <account> - <name>"
  // The leading number is the bank's own form number (304 for a checking
  // statement), the same on every search, unlike the row's DocID.
  const ROW = /^([0-9]{1,6}) - .+? - ([0-9]{1,2})\/([0-9]{1,2})\/([0-9]{4}) - ([0-9]{4,20}) - .+$/;
  const DOC_ID = /^([0-9]{1,6})-([0-9]{4})-([0-9]{4}-[0-9]{2}-[0-9]{2})-([0-9]{1,6})$/;
  const NONE_FOUND = /\b0 - No Documents Available\b/i;
  // Year-end tax forms are dated by the bank on the day it issued them, and a
  // tax form is saved under the last day of its tax year. No live row has
  // shown which year one is for, so these are named for saving by hand.
  const YEAR_END = /^EOY\b/i;
  const LIST_KEEP_MS = 3 * 60 * 1000;
  const SIGNED_OUT_PATHS = [`${BANK}/Login`, `${BANK}/Logout`, `${BANK}/Error`];
  const CHALLENGE = ["enter the code", "verification code", "6-digit", "two-factor", "two-step", "authenticator",
    "confirm your identity", "verify your identity", "we sent a code", "one-time passcode", "secure access code",
    "are you a robot", "captcha", "access denied"];
  const PRESS_WAIT_MS = 20000;
  const FRAME_WAIT_MS = 45000;

  const tidy = (s) => String(s || "").replace(/\s+/g, " ").trim();
  const log = (text) => globalThis.__sweepLog && globalThis.__sweepLog(text);
  const stop = (why, docs = []) => ({ state: "stopped", why, docs });
  const pad = (n) => String(n).padStart(2, "0");
  // What lasts while this page does: the recipe file is loaded again before
  // each call, its globals are not.
  const kept = (globalThis.__northpointe = globalThis.__northpointe || {
    queue: Promise.resolve(), lists: new WeakMap(), form: null, formOf: null, kinds: new Map(), pressedAt: 0, waitingSince: 0,
  });

  function iso(m, d, y) {
    const date = new Date(Date.UTC(+y, +m - 1, +d));
    if (date.getUTCFullYear() !== +y || date.getUTCMonth() !== +m - 1 || date.getUTCDate() !== +d) return "";
    return `${y}-${pad(m)}-${pad(d)}`;
  }
  const today = () => { const t = new Date(); return `${pad(t.getMonth() + 1)}/${pad(t.getDate())}/${t.getFullYear()}`; };
  const signedOutPath = (path) => SIGNED_OUT_PATHS.some((p) => path === p || path.startsWith(`${p}/`) || path.startsWith(`${p}?`));
  const sameHost = (url) => { try { return new URL(url, location.href).hostname === HOST; } catch (e) { return false; } };

  // The bank's document search frame, once its form is in.
  function frameDoc() {
    for (const f of document.querySelectorAll("iframe")) {
      let d = null;
      try { d = f.contentDocument; } catch (e) { continue; }
      if (!d || !d.location || d.location.hostname !== HOST) continue;
      if (signedOutPath(d.location.pathname) || endedPage(d)) return { signedOut: true };
      if (d.location.pathname === IMG && d.getElementById("AccountDD") && d.getElementById("CSRFToken")) return { doc: d };
    }
    return {};
  }

  function where() {
    if (location.hostname !== HOST) return "signed_out";
    const path = location.pathname;
    if (signedOutPath(path) || document.querySelector("input[type='password']") || endedPage(document)) return "signed_out";
    if (path !== BANK && !path.startsWith(`${BANK}/`)) return "other";
    const text = tidy(document.body && document.body.innerText).toLowerCase();
    if (CHALLENGE.some((w) => text.includes(w))) return "challenge";
    const frame = frameDoc();
    if (frame.signedOut) return "signed_out";
    const m = ACCOUNT_PATH.exec(path);
    if (m && m[1].toLowerCase() === "documents") return frame.doc ? "docs" : "loading";
    if (document.querySelector(`a[href^="${BANK}/Logout"]`)) return "in";
    return "unknown";
  }

  // One of the bank's own links in this page, with its Token, opening here.
  function ownLink(a) {
    const raw = (a.getAttribute("href") || "").trim();
    if (!raw || /^(javascript|data):/i.test(raw) || !sameHost(raw)) return null;
    const url = new URL(raw, location.href);
    const target = (a.getAttribute("target") || "").toLowerCase();
    if (target && target !== "_self") return null;
    if (!url.searchParams.get("Token")) return null;
    const m = ACCOUNT_PATH.exec(url.pathname);
    return m && GUID.test(m[2]) ? m[1].toLowerCase() : null;
  }

  function press(a, what) {
    a.scrollIntoView({ block: "center", inline: "nearest" });
    const box = a.getBoundingClientRect();
    if (!box.width || !box.height) return stop(`Northpointe's ${what} link is not shown, so it was not pressed.`);
    const top = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2);
    if (!top || (top !== a && !a.contains(top))) return stop(`Something covers Northpointe's ${what} link, so it was not pressed.`);
    kept.pressedAt = Date.now();
    log(`Pressed the bank's own ${what} link.`);
    a.click();
    return { state: "walking" };
  }

  // Toward the Documents tab: an account's own Documents tab if this is an
  // account's page, or else the first account in the accounts list.
  function walkOn() {
    if (kept.pressedAt) {
      if (Date.now() - kept.pressedAt < PRESS_WAIT_MS) return { state: "walking" };
      return stop("Northpointe did not open the page its own link leads to, so nothing was read.");
    }
    const links = [...document.querySelectorAll("a[href]")];
    const docsTab = links.filter((a) => tidy(a.textContent) === "Documents" && ownLink(a) === "documents");
    if (docsTab.length === 1) return press(docsTab[0], "Documents");
    if (docsTab.length > 1) return stop("Northpointe's page shows more than one Documents link, so none was pressed.");
    // The home page names an account by its name alone, its masked number
    // beside the link, not in it.
    const account = links.find((a) => ownLink(a) === "detail");
    if (!account) return stop("No Northpointe account was on this page to open, so nothing was read.");
    return press(account, "account");
  }

  // The page's own requests, one at a time, since each search answer holds
  // the only token the next one may use.
  function inTurn(work) {
    const run = kept.queue.then(work, work);
    kept.queue = run.catch(() => {});
    return run;
  }

  const field = (doc, id) => { const el = doc.getElementById(id); return el ? String(el.value || "") : ""; };
  const answeredSignedOut = (r) => {
    try { return r.status === 401 || r.status === 403 || signedOutPath(new URL(r.url).pathname); } catch (e) { return false; }
  };
  // The page the bank's redirect lands on when a session ends. The hidden
  // "Session Expired" line every search answer carries is not it.
  const ENDED = /for security reasons, your session has ended/i;
  const endedPage = (doc) => ENDED.test(tidy(doc && doc.body && doc.body.textContent));

  // The kinds of document one account has: [{kind, name, from}], or {signedOut} / {why}.
  async function kindsOf(account) {
    const form = kept.form;
    const body = new URLSearchParams({ Action: "DocumentType", XMLGuid: field(form, "XMLGuid"), CSRFToken: field(form, "CSRFToken"), AccountId: account.guid });
    let r, answer;
    try {
      r = await fetch(IMG, { method: "POST", credentials: "same-origin", headers: { "X-Requested-With": "XMLHttpRequest" }, body });
      if (answeredSignedOut(r)) return { signedOut: true };
      answer = JSON.parse(await r.text());
    } catch (e) {
      return { why: `Northpointe did not say which documents account x${account.last4} has.` };
    }
    if (answer && answer.IsSessionAlive === false) return { signedOut: true };
    if (!answer || answer.Success !== true || !Array.isArray(answer.DocumentTypes)) {
      return { why: `Northpointe did not say which documents account x${account.last4} has.` };
    }
    const kinds = [];
    for (const t of answer.DocumentTypes) {
      const name = tidy(t && t.DisplayValue);
      const from = MDY.exec(String((t && t.FromDate) || ""));
      if (!KIND.test(String((t && t.Value) || "")) || !name || name.length > 60 || !from || !iso(from[1], from[2], from[3])) {
        return { why: `A kind of document for account x${account.last4} could not be read.` };
      }
      kinds.push({ kind: String(t.Value), name, from: from[0] });
    }
    return { kinds };
  }

  // One search, as the page's own Submit sends it: {doc} with the answer, or {signedOut} / {why}.
  async function search(account, k) {
    const form = kept.form;
    const through = today();
    const changed = `<ChangedItems>\n<Item Path="DateThrough">${through}</Item><Item Path="DateFrom">${k.from}</Item>\n</ChangedItems>`;
    const body = new URLSearchParams({
      PageName: field(form, "PageName"), XMLGuid: field(form, "XMLGuid"), ChangedItems: changed, CSRFToken: field(form, "CSRFToken"),
      AccountDD: account.guid, DocumentTypeNumberDD: k.kind, DateFrom: k.from, DateThrough: through,
    });
    const what = `${k.name} for account x${account.last4}`;
    let r, html;
    try {
      r = await fetch(SEARCH, { method: "POST", credentials: "same-origin", body });
      if (answeredSignedOut(r)) return { signedOut: true };
      html = await r.text();
    } catch (e) {
      return { why: `Northpointe's search for ${what} did not answer.` };
    }
    if (!r.ok) return { why: `Northpointe's search for ${what} answered ${r.status}.` };
    const doc = new DOMParser().parseFromString(html, "text/html");
    if (endedPage(doc)) return { signedOut: true };
    // The search form comes back with every good answer, found or not.
    if (!doc.getElementById("AccountDD") || !field(doc, "CSRFToken")) {
      return { why: `Northpointe could not search ${what}, so the rest were not read.` };
    }
    kept.form = doc;
    return { doc };
  }

  // The rows one search found, in the order shown: [{date, form, href}], or
  // {why} and none. One row it cannot read drops them all, since that row
  // could be the twin that makes another ambiguous. An answer that shows
  // neither rows nor the bank's own "No Documents Available" is a layout
  // this does not know.
  function rowsOf(doc, account, k) {
    const rows = [];
    const links = [...doc.querySelectorAll("a[href]")].filter((a) => {
      const href = a.getAttribute("href") || "";
      return /[?&]Action=GetData(&|$)/.test(href) && !/[?&]fs=1(&|$)/.test(href);
    });
    if (!links.length && !NONE_FOUND.test(tidy(doc.body && doc.body.textContent))) {
      return { why: `Northpointe's answer for ${k.name} (x${account.last4}) was not a list this reads.`, rows: [] };
    }
    for (const a of links) {
      const m = ROW.exec(tidy(a.getAttribute("title") || a.textContent));
      const date = m && iso(m[2], m[3], m[4]);
      if (!date || !m[5].endsWith(account.last4)) return { why: `A ${k.name} row for account x${account.last4} could not be read, so none of them were saved.`, rows: [] };
      rows.push({ date, form: m[1], href: a.getAttribute("href") });
    }
    return { rows };
  }

  // Each row's id and title. Its id is the kind, the account's last four,
  // its date and its form number, all of which a new search gives again.
  // Two rows those cannot tell apart are not listed, since a later search
  // could show them the other way round.
  function named(rows, account, k) {
    const key = (r) => `${r.date}-${r.form}`;
    const same = new Map();
    const onDay = new Map();
    for (const r of rows) {
      same.set(key(r), (same.get(key(r)) || 0) + 1);
      onDay.set(r.date, (onDay.get(r.date) || 0) + 1);
    }
    const docs = [];
    let why = "";
    for (const r of rows) {
      if (same.get(key(r)) > 1) {
        why = why || `Northpointe shows two ${k.name} for account x${account.last4} on ${r.date} that cannot be told apart, so neither was saved.`;
        continue;
      }
      docs.push({
        id: `${k.kind}-${account.last4}-${key(r)}`,
        date: r.date,
        title: `${k.name} x${account.last4}${onDay.get(r.date) > 1 ? ` ${r.form}` : ""}`,
        method: "fetch",
        href: r.href,
      });
    }
    return { docs, why };
  }

  // The accounts in the search's Account menu, or {why}. Its empty first
  // choice and "All Accounts" are passed over; any other choice this cannot
  // read, or two accounts ending in the same four digits, stop the list.
  function accountsOf(frame) {
    const out = [];
    for (const o of frame.getElementById("AccountDD").options) {
      const text = tidy(o.textContent);
      if (!text && (!o.value || o.value === "EMPTY")) continue;
      if (text === "All Accounts" && /^-?[0-9]+$/.test(o.value)) continue;
      const m = MASKED.exec(text);
      if (!m || !GUID.test(o.value)) return { why: "An account in Northpointe's document search could not be read, so nothing was read." };
      out.push({ guid: o.value, last4: m[1] });
    }
    if (new Set(out.map((a) => a.last4)).size !== out.length) {
      return { why: "Two Northpointe accounts end in the same four digits, so their documents could not be told apart." };
    }
    return { accounts: out };
  }

  // The newest search answer holds the only token still good, so the frame's
  // own form is used only until this page's first search.
  function formFor(frame) {
    if (kept.formOf !== frame) { kept.form = frame; kept.formOf = frame; }
  }

  async function readAll(frame) {
    formFor(frame);
    kept.kinds = new Map();
    const read = accountsOf(frame);
    if (read.why) return stop(read.why);
    const accounts = read.accounts;
    if (!accounts.length) return stop("Northpointe's document search names no account, so nothing was read.");
    const docs = [];
    const byHand = [];
    let why = "";
    let searched = 0;
    for (const account of accounts) {
      const kinds = await kindsOf(account);
      if (kinds.signedOut) return { state: "signed_out" };
      if (kinds.why) { why = why || kinds.why; continue; }
      kept.kinds.set(account.last4, { account, kinds: kinds.kinds });
      for (const k of kinds.kinds) {
        const found = await search(account, k);
        if (found.signedOut) return { state: "signed_out" };
        if (found.why) {
          log(`A search was refused after ${searched} searches.`);
          return stop(withByHand(found.why, byHand), sortNewest(docs));
        }
        searched += 1;
        const rows = rowsOf(found.doc, account, k);
        if (rows.why) why = why || rows.why;
        if (YEAR_END.test(k.name)) {
          if (rows.rows.length) byHand.push(`${k.name} (x${account.last4})`);
          continue;
        }
        const listed = named(rows.rows, account, k);
        if (listed.why) why = why || listed.why;
        docs.push(...listed.docs.map(({ href, ...doc }) => doc));
      }
    }
    log(`Document search: ${accounts.length} account(s), ${searched} search(es), ${docs.length} document(s), ${byHand.length} year-end kind(s) by hand.`);
    if (why) return stop(withByHand(why, byHand), sortNewest(docs));
    const note = withByHand("", byHand);
    return { state: "ok", docs: sortNewest(docs), ...(note ? { note } : {}) };
  }

  // The engine shows a note beside an ok list only, so with a stop the
  // forms to save by hand go in its reason.
  function withByHand(why, byHand) {
    const hand = byHand.length ? `Northpointe lists ${byHand.join(", ")}. Save year-end tax forms by hand from Documents.` : "";
    return [why, hand].filter(Boolean).join(" ");
  }

  const sortNewest = (docs) => docs.slice().sort((a, b) => (a.date < b.date ? 1 : a.date > b.date ? -1 : 0));

  async function readList({ walk = false } = {}) {
    const state = where();
    if (state === "signed_out") return { state: "signed_out" };
    if (state === "challenge") return { state: "challenge" };
    if (state === "other") return stop("This page is not Northpointe Bank's personal banking.");
    // Never no_list: that answer sends the tab to an address, and an address
    // the bank's own link did not give ends the session.
    if (state === "unknown") return stop("This Northpointe page is not one this knows, so nothing was read.");
    if (state === "loading") {
      kept.waitingSince = kept.waitingSince || Date.now();
      if (Date.now() - kept.waitingSince > FRAME_WAIT_MS) return stop("Northpointe's document search did not open, so nothing was read.");
      return walk ? { state: "walking" } : { state: "ready", why: "Signed in to Northpointe Bank in this tab." };
    }
    if (state === "in") return walk ? walkOn() : { state: "ready", why: "Signed in to Northpointe Bank in this tab." };
    // Read once for a sweep (its look for a tab, then its list), and again
    // for a later sweep, or once a sign-in that ended is back.
    const frame = frameDoc().doc;
    const had = kept.lists.get(frame);
    if (!had || Date.now() - had.at > LIST_KEEP_MS) kept.lists.set(frame, { at: Date.now(), answer: inTurn(() => readAll(frame)) });
    const answer = await kept.lists.get(frame).answer;
    if (answer.state === "signed_out") kept.lists.delete(frame);
    return answer;
  }

  async function fetchPdf(doc) {
    const m = DOC_ID.exec(String((doc && doc.id) || ""));
    if (!m || doc.method !== "fetch" || doc.date !== m[3]) return { ok: false, why: "not a Northpointe document" };
    const state = where();
    if (state === "signed_out") return { ok: false, signedOut: true, why: "The tab is not signed in." };
    if (state !== "docs") return { ok: false, why: "The tab is not on Northpointe's Documents page." };
    const frame = frameDoc().doc;
    formFor(frame);
    const entry = kept.kinds.get(m[2]);
    const k = entry && entry.kinds.find((x) => x.kind === m[1]);
    const now = accountsOf(frame).accounts || [];
    if (!entry || !k || YEAR_END.test(k.name) || !now.some((a) => a.guid === entry.account.guid)) {
      return { ok: false, why: "This Northpointe document was not listed on this page. Sweep again." };
    }
    return inTurn(async () => {
      const found = await search(entry.account, k);
      if (found.signedOut) return { ok: false, signedOut: true, why: "Northpointe asked for a sign-in." };
      if (found.why) return { ok: false, why: found.why };
      const read = rowsOf(found.doc, entry.account, k);
      if (read.why) return { ok: false, why: read.why };
      const row = named(read.rows, entry.account, k).docs.find((d) => d.id === doc.id);
      if (!row) return { ok: false, why: "Northpointe no longer lists this document." };
      const url = new URL(row.href, location.origin);
      if (url.hostname !== HOST || url.pathname !== IMG || url.searchParams.get("Action") !== "GetData"
        || !GUID.test(url.searchParams.get("DocID") || "")) {
        return { ok: false, why: "This document's address is not one Northpointe's search gives." };
      }
      let r;
      try { r = await fetch(url, { credentials: "same-origin" }); } catch (e) { return { ok: false, why: "Northpointe did not send the document." }; }
      if (answeredSignedOut(r)) return { ok: false, signedOut: true, why: "Northpointe asked for a sign-in." };
      if (!r.ok) return { ok: false, why: `Northpointe sent ${r.status}.` };
      const bytes = new Uint8Array(await r.arrayBuffer());
      if (!globalThis.__sweepPdf.isPdf(bytes) && endedPage(new DOMParser().parseFromString(new TextDecoder().decode(bytes.slice(0, 20000)), "text/html"))) {
        return { ok: false, signedOut: true, why: "Northpointe asked for a sign-in." };
      }
      return globalThis.__sweepPdf.pdfResult(bytes);
    });
  }

  globalThis.__sweep = { readList, fetchPdf };
})();
