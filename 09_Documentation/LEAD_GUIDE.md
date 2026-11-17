# Team lead guide: your daily EOD sheet

**For:** team leads. No technical knowledge needed. You only open a Google Sheet.

## What it is

Every day, your team's end-of-day (EOD) updates are checked against the task records. The result appears in **your own Google Sheet**, with one row per person. Only you can see your team's sheet.

## How to read it, top to bottom

```
┌──────────────────────────────────────────────────────────────────────────┐
│ Data as of 2026-11-09 11:55 (Asia/Colombo)              ← 1. How fresh   │
│ 'No update found' means no update was found to check.   ← 2. Please read │
│ It does not mean the person did nothing. 'Nothing to review' is not an   │
│ approval.                                                                │
│ [Review needed: 4] [No update found: 1] [Nothing to review: 0]  ← 3. │
├────────┬──────────────┬──────────────────────┬────────────────────┬─────┤
│ Person │ Status       │ Reason               │ What to do next    │ ... │
├────────┼──────────────┼──────────────────────┼────────────────────┼─────┤
│ Asha   │ Review needed │ 15 tasks marked DONE │ Ask them to add    │     │ ← 4.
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
| 🔴 **Review needed** | Something in their update should be checked by a person. | Read the *Reason* and do the *What to do next*. |
| 🟡 **No update found** | No update from them was found, so there was nothing to check. | Usually check their My Work sheet is filled in. It is **not** a finding about their work. |
| 🟢 **Nothing to review** | Their update could be read and nothing needs a person's attention. This is **not an approval**. | Nothing. |

The colour is always shown **with the words**, so it still makes sense if you can't see colours.

## The columns

Some sheets show only four columns (Person, Status, Reason, What to do next) and put the numbers on a second tab, **EOD Details**. Older-format sheets show everything on one tab. The numbers mean the same in both.

The last column on the main tab, **My Work sheet**, opens that person's own My Work sheet. You need access to it: if Google shows "Request access", ask the sheet's owner. A blank cell means no sheet is on record for that person.

**Which tasks are counted?** For one work date, a task is counted if it was **created that day**, **closed that day**, or **created earlier and still open**. It is not the week's or month's total.

| Column | Meaning |
|---|---|
| Total tasks counted | Everything counted for that work date (see above). |
| New today | Tasks created (assigned) on the work date. |
| Carried over | Created before the work date and still open. |
| Closed today | Tasks closed on the work date. A task created and closed the same day appears here **and** in "New today", so the three columns can add up to more than the total. |
| Claimed done | Tasks they marked DONE. |
| Done with no proof | Marked DONE but no proof link in column K. |
| Blocked | Tasks they reported as blocked. |
| Auto-closed (not credited) | Tasks the system closed itself. They are part of the total but **not credited** to anyone, in either direction. |

(The older format calls the total "Tasks in scope" and the last column "Closed automatically".)

A **blank** cell means "not known", never zero.

## Important

- **"No update found" does not mean the person did nothing.** It means no update from them could be found to check.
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
