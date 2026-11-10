# Team lead guide: your daily EOD sheet

**For:** team leads. No technical knowledge needed. You only open a Google Sheet.

## What it is

Every day, your team's end-of-day (EOD) updates are checked against the task records. The result appears in **your own Google Sheet**, with one row per person. Only you can see your team's sheet.

## How to read it, top to bottom

```
┌──────────────────────────────────────────────────────────────────────────┐
│ Data as of 2026-11-09 11:55 (Asia/Colombo)              ← 1. How fresh   │
│ 'We couldn't check this' means we lack the data.        ← 2. Please read │
│ It does not mean the person did nothing.                                 │
│ [Needs a look: 4] [We couldn't check this: 1] [No issues found: 0]  ← 3. │
├────────┬──────────────┬──────────────────────┬────────────────────┬─────┤
│ Person │ Status       │ Reason               │ What to do next    │ ... │
├────────┼──────────────┼──────────────────────┼────────────────────┼─────┤
│ Asha   │ Needs a look │ 15 tasks marked DONE │ Ask them to add    │     │ ← 4.
│        │   (red)      │ with no proof link   │ proof links in K   │     │
│ Ben    │ We couldn't  │ No sheet update was  │ Check they have    │     │
│        │ check (amber)│ found on any of 17   │ filled in their    │     │
│        │              │ tasks                │ My Work sheet      │     │
└────────┴──────────────┴──────────────────────┴────────────────────┴─────┘
```

1. **Data as of**: when the information was last refreshed.
2. **The note**: keep this in mind every time (see "Important" below).
3. **Three counts**: how many people fall into each colour.
4. **One row per person**: people who need you most are listed first.

## The three colours

| Colour and words | What it means | What you do |
|---|---|---|
| 🔴 **Needs a look** | Something in their update should be checked by a person. | Read the *Reason* and do the *What to do next*. |
| 🟡 **We couldn't check this** | The information needed to check them wasn't available. | Usually check their My Work sheet is filled in. It is **not** a finding about their work. |
| 🟢 **No issues found** | Their update could be read and nothing needs attention. | Nothing. |

The colour is always shown **with the words**, so it still makes sense if you can't see colours.

## The columns

| Column | Meaning |
|---|---|
| Tasks in scope | Tasks counted for the person on that day. |
| Claimed done | Tasks they marked DONE. |
| Done with no proof | Marked DONE but no proof link in column K. |
| Blocked | Tasks they reported as blocked. |
| Closed automatically | Tasks the system closed itself. These are **not credited** to anyone, in either direction. |

A **blank** cell means "not known", never zero.

## Important

- **"We couldn't check this" does not mean the person did nothing.** It means the system lacked the data.
- **"Not linked to a staff record"** means the person has no staff-record link yet. Nothing could be read, and the fix is with the data owner.
- **No marks or scores are given.** The sheet does not grade anyone. Management has not approved a scoring method.
- **"Link provided, not yet checked"** means a proof link exists but nobody has opened it. A link alone is not proof.

## If you see a red banner at the top

```
Update failed at 2026-11-12 09:30: The data is out of date ... Showing data from 2026-11-09 11:55.
```

The automatic update didn't work. The rows below are the **last good data**, from the time shown. Tell the system owner. You don't need to do anything else.

## When does it update?

Twice a day, at about **09:30** and **15:30** (Sri Lanka time). The 15:30 update is the one to trust for the day's final picture, because the EOD deadline is 15:00.

## Questions

- *"Why is someone amber when I know they worked?"* The tool only sees what reached the database. Check their My Work sheet.
- *"Can I change the sheet?"* Please don't. It is rewritten at each update. Keep your own notes in another sheet or tab.
