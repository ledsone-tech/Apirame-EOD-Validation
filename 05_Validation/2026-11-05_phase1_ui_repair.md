# Phase 1 — UI repair: root cause, fix and visual QA

**Date:** 2026-11-05, Asia/Colombo. **App:** http://localhost:3977
**Reported symptom:** the Listing Optimisation page loaded data but rendered
as unstyled HTML; navigation overlapped, cards and tables were unstyled.

---

## 1. Root cause — a stale server process, not Tailwind

The brief warned against assuming Tailwind config. That was correct: **the
Tailwind setup was never broken.**

Diagnostic chain:

| Step | Observation |
|---|---|
| Checked `postcss.config.mjs` | `plugins: ["@tailwindcss/postcss"]` — correct for v4 |
| Checked `package.json` | `tailwindcss ^4`, `@tailwindcss/postcss ^4` — correct |
| Checked `globals.css` | `@import "tailwindcss";` present — correct |
| Checked the served HTML | `<link rel="stylesheet" href="/_next/static/css/0b34dd29df9748e5.css">` — a stylesheet **was** linked |
| **Fetched that stylesheet** | **HTTP 400 Bad Request, 2,022 bytes of HTML error page** |
| Listed `.next/static/css/` on disk | only `0bdaf03aa77952c4.css`, 27,042 bytes — **a different hash** |
| Read the server log | `⨯ Failed to start server — Error: listen EADDRINUSE: address already in use :::3977` |

**Root cause.** A `next start` process from an *earlier* build was still
holding port 3977. `next start` keeps the build manifest it booted with, so it
kept serving HTML that referenced the old CSS hash. A later `npm run build`
replaced `.next` on disk, so that old file no longer existed and every request
for it returned 400. The restart attempt failed with `EADDRINUSE` and the
stale process simply survived — the failure was silent because the port still
answered.

Tailwind had compiled correctly the whole time: 27,042 bytes of real
utilities sat on disk, unreachable.

## 2. Second, genuine Tailwind bug — runtime-constructed class names

Found while verifying the compiled CSS rather than assuming it was fine.

`src/components/ui.tsx` built alignment classes by interpolation:

```tsx
className={`... px-3 py-2 text-${align} ...`}
```

Tailwind scans source files for **literal** class strings, so `text-left` and
`text-right` were never generated. Confirmed against the compiled stylesheet:

```
.text-right        ** MISSING **
.text-left         ** MISSING **
.text-center       PRESENT        (matched a literal elsewhere)
```

Every right-aligned number in every evidence table was silently rendering
left-aligned. This would have survived the server fix.

**Fix:** a static lookup so the literals appear in source.

```tsx
const ALIGN = { left: "text-left", right: "text-right", center: "text-center" };
// ...
className={`... ${ALIGN[align]} ...`}
```

## 3. Files changed

| File | Change |
|---|---|
| `04_Build/webapp/src/components/ui.tsx` | `ALIGN` lookup replaces interpolated classes in `TH`/`TD`; sticky styled table headers; `Table` wrapper scrolls horizontally within its own container |
| `04_Build/webapp/src/app/globals.css` | Rewritten: theme tokens, dark mode, `overflow-wrap: anywhere` on cells, visible focus rings, slim scrollbars, and a full `@media print` block for the PDF export |
| `04_Build/webapp/src/components/NavLink.tsx` | **New** — active-state navigation that preserves the selected report date across pages |
| `04_Build/webapp/src/app/layout.tsx` | Nav uses `NavLink` in `Suspense`, scrolls horizontally instead of wrapping |
| `04_Build/webapp/scripts/serve.mjs` | **New** — frees the port before starting, so a stale manifest can never be served again |
| `04_Build/webapp/package.json` | Added `serve` and `serve:fresh` scripts |
| `04_Build/webapp/public/_measure.html` | **New** — QA harness that renders the app in a fixed-width iframe to measure real responsive overflow |

**No business data, validation rule, classifier or threshold was changed.**

## 4. Verification

### CSS now loads

```
referenced: /_next/static/css/5a6e0fc4ad098ad0.css
status=200 bytes=29303 type=text/css; charset=UTF-8
```

Utilities confirmed present in the **served** stylesheet, including the two
that were previously missing:

```
flex PRESENT · grid PRESENT · rounded-xl PRESENT · text-sm PRESENT
bg-white PRESENT · tabular-nums PRESENT · overflow-x-auto PRESENT
text-right PRESENT · text-left PRESENT · text-center PRESENT
sticky PRESENT · break-inside PRESENT · @media print PRESENT
```

### Page-by-page UI QA

Captured in a real Chrome browser (headless), evidence in
`07_Evidence/ui_screenshots/`.

| # | Page | Route | Page | CSS | Visual result |
|---|---|---|---|---|---|
| 1 | Overview | `/` | 200 | 200 | **PASS** — styled stat cards, coloured badges, red zero-completions notice, source table |
| 2 | Employees | `/employees` | 200 | 200 | **PASS** — roster table, identity badges, per-employee counts aligned |
| 3 | Task Validation | `/tasks` | 200 | 200 | **PASS** — filters render, rows styled, drill-down opens |
| 4 | Listing Optimisation | `/listings` | 200 | 200 | **PASS** — *the originally broken page*; matrix right-aligned, caveat notices styled |
| 5 | Correction Quality | `/quality` | 200 | 200 | **PASS** — blocker notice and NOT VERIFIED badges render |
| 6 | EOD Reports | `/reports` | 200 | 200 | **PASS** — export bar, eight report sections |
| 7 | QA & Errors | `/qa` | 200 | 200 | **PASS** — QA register with severity badges |
| 8 | Employee drill-down | `/employees/136` | 200 | 200 | **PASS** — per-employee stats and task list |

### Responsive

Headless Chrome enforces a minimum window width, so a 390px screenshot is
**not** valid evidence — it crops a wider render and falsely looks broken.
Measured instead inside a fixed-width iframe at a true 390px viewport:

```
{"viewport":390, "scrollWidth":390, "overflowBy":0,
 "widest":"A|...nav link...", "widestWidth":141}
```

**No horizontal page overflow.** The only element extending beyond the
viewport is a navigation link inside the deliberately horizontally-scrollable
nav. Evidence: `09_mobile_390_in_iframe.png`, `10_tablet_820.png`.

### Build and regression

```
npx tsc --noEmit        -> clean
npm run build           -> Compiled successfully, 10 routes
python automation/run_pilot.py
  rules-engine tests : 62 passed
  live checks        : 15/15 passed, 0 critical failures
  overall            : PASS
```

All 8 routes return 200 **and** their stylesheet returns 200.

## 5. Conclusion

**PHASE 1: PASS.**

Two defects found and fixed — one environmental (stale server serving a dead
build manifest), one real code defect (interpolated Tailwind classes). The UI
is visually verified in a real browser across all seven pages plus the
employee drill-down, at desktop, tablet and a true mobile width.

**Recurrence prevention:** use `npm run serve` (or `npm run serve:fresh`),
which frees the port before starting. A plain `npm start` after a rebuild is
what caused this and will do so again.
