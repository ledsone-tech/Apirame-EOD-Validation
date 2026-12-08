# A faithful stand-in for the host Django project

`department_eod` runs inside Tamilselvan's `digitweb-eod` application, which
is a different repository. To test the module's Django layer here, the two
host helpers it borrows are reproduced in this folder **verbatim from
`digitweb-eod` branch `prod`, HEAD `63b7463`, read 2026-12-08**:

* `apps/dashboard/access.py` - `signed_in`, the host's whole authorization
  model.
* `apps/dashboard/views.py` - `page_context`, the shell context.
* `apps/dashboard/templates/dashboard/base.html` - a reduced base carrying
  only the blocks the module's templates extend (`title`, `breadcrumbs`,
  `content`), so a template error in this module is not masked by the host's
  markup.

This is a copy, so it can drift. `test_department_eod_host_parity.py` reads
the real files out of the `digitweb-eod` worktree when one is present and
fails if they have changed; where no worktree is present it skips, and says
so, rather than passing quietly.
