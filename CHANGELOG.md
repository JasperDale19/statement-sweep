# Changelog

What changed for people using Statement Sweep, newest first. The version is
`manifest.json`'s.

## Unreleased

- Spectrum Mobile statements are found again at Spectrum's new address. When
  Spectrum cannot load its Internet statements, the popup says so and the
  Mobile ones are still saved.
- The popup lists sites in order of name, under each of its headings.
- A site with several accounts is due when any one of them is. A new checking
  statement no longer hides a card that is behind.
- Chase Business reaches every account. It waited about 16 seconds on each
  year with no statements, and could stall in a background tab before it got
  to the business card. Empty years are now passed at once, and a list Chase
  never drew stops with a reason instead of counting as empty.
- Interactive Brokers no longer signs you out right after you sign in. The
  sync left IBKR's home page for Statements before that page was ready, and
  could also give up while Statements was still loading. It now waits for both.
- Bilt Card statements are found again. Bilt's wallet stopped showing the
  card's last four digits, which Statement Sweep looked for.
- A site whose sync saved something and then stopped partway is no longer
  called up to date. It says "Last sync did not finish", and Get New
  Documents runs it again until a sync of it finishes.
- TriNet takes you to its sign-in page when you are signed out. Its Paychecks
  page stays blank with no way to sign in, so a sync waited there until it
  gave up. The sweep's own TriNet tab now goes to TriNet's sign-in, and the
  sync carries on once you are in.
- Coinbase waits for its Statements page while the page is still loading,
  up to 45 seconds, instead of stopping after 12 seconds with "showed no
  months". A sync with many sites at once had made it miss new statements.
- Robinhood Crypto account statements are saved. They open from a second
  Robinhood storage address, which Statement Sweep did not trust, so each
  was refused (and Chrome left a copy in Downloads) and the site stopped
  after three.
- Simmons Bank no longer saves every document again on each sync. Simmons
  gives its documents new ids each time you sign in, so a sync could not
  tell what it had already saved and saved it all again as a copy. Each
  document is now known by its kind, date, account and title (two that
  are alike in all of these may still be saved again, never skipped). The first
  sync after this update may save the list once more, as it cannot match
  what was recorded under the old ids; after that only new documents are
  saved.
- Northpointe Bank (personal banking) is a new site. Sign in once in its
  tab, and Statement Sweep opens Documents there by itself and saves each
  account's statements, notices and tax forms, All In One Loan included.
  Northpointe's search reaches back about a year for statements and three
  years for tax forms, so the first sync saves only that much; anything
  older has to be saved by hand. Each statement can take most of a minute
  to arrive. Year-end tax forms (such as the 1098) are named beside the
  count for now, to save by hand, until one shows which tax year it is for.
- Settings is shorter and calmer. File naming is two menus and an example:
  each menu shows what its choices give when opened, the pattern box and
  its tools appear only for Custom, and rules for one site wait behind
  "Different names for one site…" unless a site already has its own. The
  Save bar appears only when there is something to save, empty rows stay
  hidden, and every explanation is a line or two.
- Import History says plainly that it can bring in which sites are switched
  off, not only folder and file names, and a fresh copy takes the file's
  settings unless you untick the box. Before, a copy loaded from a new
  folder came back with every site switched on.
- The extension now lives in the repository's `extension` folder. If you
  load it unpacked from a clone, export your history first (Settings →
  History), then load the `extension` folder in `chrome://extensions` and
  import it there. Chrome treats a copy from a new folder as a new
  extension, so its history and settings start empty.
- TriNet W-2 starts from TriNet's own W-2 link, as its Taxes page does.
  The sign-on link it used before was turned down by PaperlessEmployee,
  and the sweep then waited for a sign-in that could never finish. If the
  hand-off fails, the tab is sent through TriNet once more, then the sweep
  stops and says why.
- Security fixes from a full review:
  - TriNet W-2 places its free order only when the review page plainly
    shows nothing to pay, online delivery, and only that one form.
  - A download that is not a PDF is no longer counted as saved, so it is
    tried again next time.
  - A site that hangs no longer leaves a sync stuck: each step has a time
    limit, and Stop cuts short a list read.
  - Logs drop the query part of document addresses and mask account
    numbers written in groups; Apple's run log no longer names orders.
  - Added sites send cookies only to their own site, refuse more links
    that act (order, request, send, schedule and others), and the picker
    is drawn only on the site you allowed.
  - Only Statement Sweep's own pages can start a sync, and very long or
    very many document ids from a site are refused.
- TriNet W-2: your W-2s from PaperlessEmployee, where TriNet's Taxes page
  sends you. Each W-2 is a free online-download order on that site;
  Statement Sweep places it only when the review is free, online and names
  that one form, and saves the PDF while its link works.
- W-2s now count as tax forms, so a site with them is flagged in tax season
  until last year's is saved. Before, a title like "W-2" was missed.
- TriNet: every paycheck stub, off-cycle ones too, from TriNet's HR
  Platform, for each company that paid you through TriNet.

## 0.4.0 · 2026-11-10

- Add This Site: teach Statement Sweep a site that is not built in, on its
  own statements page, by clicking one statement link. It finds the others
  like it, reads their dates, and the site then syncs with the rest. Chrome
  asks for access to that one site when you add it. Settings lists the sites
  you added, picks again, and removes them.
- The popup at rest lists only what needs a look: sites that may have
  something new, that stopped, or whose card offers need you. The rest fold
  into one row that says when the next is due. Each site has one line, and
  the button says how many sites it will run.
- While syncing, each site has a progress bar and the whole sync has one,
  with "about" totals from past syncs until a site's list is read. Stop
  ends the sync and keeps what was saved, and sites keep one order while
  it runs.
- Card offers: a site's first sync adds every offer it has, and later
  syncs add only new ones. Settings can still limit it to 10 or 25 a sync.
- Sites that post statements days after their date (PayPal mid-month,
  NetBenefits weeks after the quarter, Venmo, Robinhood and others) are no
  longer flagged as due before their statement can be there.
- Card offers for American Express, Chase and Chase Business, off until
  turned on per site in Settings.
- New-tab and print-to-PDF saving, per-site run logs, and an on-screen guide
  for sites that need you first.
- TreasuryDirect, Interactive Brokers and Apple Card carry on in the tab you
  signed in to.
- Shelby County remembers your parcel. Spectrum saves both statements of a
  month with two, one from each account. Fixes for Chase, IBKR, State Farm
  and others against the live sites.
- The popup ticks only the sites that need updating. Possible gaps can be
  dismissed, and sites switched off in Settings.
- A site checked with nothing new waits a few days before it is flagged
  again, and each site learns how long after their date its statements post.
- CI runs every test, the site-list check and a privacy check on each pull
  request. Contributor rules, a security policy and issue forms.

## 0.3.0 · 2026-11-09

- Save to any folder you choose, and a harder sweep.
- Chrome Web Store assets.

## 0.2.0 · 2026-11-09

- Twenty-six recipes, and a sweep that walks accounts and years.
- American Express goes through each card.
- Settings for folders and file names. The popup and Settings follow Apple's
  interface guidelines.

## 0.1.0 · 2026-11-08

- First release: save official statements from inside your own browser,
  with recipes based on PaperPull.
