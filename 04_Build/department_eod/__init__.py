"""Department EOD Validation - a read-only view for the digitweb-eod Django app.

Read this before changing anything here.

The module adds five tabs (Department Overview, PH / Utharsika, Amazon AH,
eBay, Graphic Designing) to Tamilselvan's existing Django application at
https://eod.ledsone.co.uk. It **stores nothing**: there is no model, no
migration and no table, because the numbers it shows are already produced
daily by an existing collector - `staging_ai.eod_task_alignment_daily` in
`order_management_copy`. Duplicating that collector was explicitly out of
scope, and a dashboard that owns no data cannot corrupt any.

Layout, and why it is split this way:

    contracts.py   the department registry and the SQL. Configuration, not
                   literals buried in a view.
    alignment.py   the semantics: what a column means, and what it does NOT
                   mean. Pure Python, no Django, no database - so every rule
                   is testable without either.
    access.py      who may see which department. Default deny.
    readonly.py    the statement guard, mirrored from collector.sources and
                   held to it by a parity test.
    views.py       a thin Django adapter. The only file that imports Django.
    urls.py, apps.py, templates/

The house rules in CLAUDE.md apply in full. Three of them shaped this module:

* **Read-only against every database.** Every statement goes through
  `readonly.assert_read_only` before it reaches a cursor.
* **Missing data is NOT VERIFIED, never zero.** No score, rank or PASS is
  issued anywhere here: management has approved no scoring policy, and -
  verified on 2026-12-08 - all 113 BLOS keys under `department = 'eod engine'`
  are still `status = 'proposed'` with no management approval, so there is no
  approved threshold to judge against.
* **A source that did not answer has no rows, and no rows is not zero rows.**
  If the alignment source is unreachable the tabs say so and show the reason.
  They never render an empty table that reads like a quiet day.
"""
