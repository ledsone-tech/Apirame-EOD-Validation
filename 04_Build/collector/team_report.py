"""
Self-contained HTML team report with a team selector.

Replaces the team switch the original dashboard lacked: one page, a dropdown
of every team in config/teams.json, and for the chosen team the per-person
EOD validation produced by mcp_summary.py (Apirame's rules engine).

    python -m collector.team_report                     # newest snapshot
    python -m collector.team_report --snapshot <file> --out <file>
    python -m collector.team_report --anonymise         # names/ids hidden

The page makes no network calls and holds no credentials; the data is
embedded as JSON and rendered with textContent only.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import mcp_summary, team_config

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "03_Data"

_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PH EOD Team View</title>
<style>
:root{--bg:#f6f7f9;--card:#fff;--ink:#1c2430;--mut:#5b6677;--line:#dde2ea;--acc:#1f5fbf;
--ok:#1a7f4b;--warn:#a15c00;--bad:#b3261e;--bar:#c9d6ee}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#10151c;--card:#182029;
--ink:#e6ebf2;--mut:#9aa6b8;--line:#2a3441;--acc:#7aa8ee;--ok:#5cc88e;--warn:#e0a24a;--bad:#f08a82;--bar:#2c3f5f}}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,Segoe UI,Roboto,sans-serif}
main{max-width:1180px;margin:0 auto;padding:20px 16px 48px}
h1{font-size:22px;margin:0 0 4px}h2{font-size:17px;margin:28px 0 10px}
.sub{color:var(--mut);margin:0 0 16px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.bar{display:flex;gap:12px;align-items:center;flex-wrap:wrap}
select{font:inherit;padding:8px 10px;border-radius:8px;border:1px solid var(--line);background:var(--card);color:var(--ink);min-width:240px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:14px 0}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 12px}
.kpi b{display:block;font-size:24px}.kpi span{color:var(--mut);font-size:13px}
.wrap{overflow-x:auto;border:1px solid var(--line);border-radius:10px;background:var(--card)}
table{border-collapse:collapse;width:100%;font-size:13.5px}
th,td{padding:8px 10px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}
th:first-child,td:first-child,td.l,th.l{text-align:left}
th{background:var(--bg);color:var(--mut);font-weight:600;position:sticky;top:0}
tr:last-child td{border-bottom:0}
.tag{display:inline-block;padding:1px 7px;border-radius:99px;font-size:12px;border:1px solid var(--line);color:var(--mut)}
.bad{color:var(--bad);font-weight:600}.ok{color:var(--ok);font-weight:600}.warn{color:var(--warn);font-weight:600}
.brk{display:grid;grid-template-columns:230px 1fr 60px;gap:8px;align-items:center;margin:4px 0;font-size:13.5px}
.brk i{display:block;height:12px;background:var(--bar);border-radius:6px}
ul.notes{margin:0;padding-left:20px}ul.notes li{margin:5px 0}
.mut{color:var(--mut)}
</style>
</head>
<body>
<main>
<h1>PH EOD Team View</h1>
<p class="sub" id="sub"></p>
<div class="card bar">
  <label for="team"><b>Team</b></label>
  <select id="team" aria-label="Select team"></select>
  <span class="mut" id="teamnote"></span>
</div>
<h2>All teams at a glance</h2>
<div class="wrap"><table id="glance"></table></div>
<h2 id="th"></h2>
<div class="kpis" id="kpis"></div>
<div class="wrap"><table id="emp"></table></div>
<h2>How the tasks were judged</h2>
<div class="card" id="brk"></div>
<h2>Read this before the numbers</h2>
<div class="card"><ul class="notes" id="notes"></ul></div>
</main>
<script id="data" type="application/json">__DATA__</script>
<script>
const D = JSON.parse(document.getElementById('data').textContent);
const $ = id => document.getElementById(id);
function h(tag, cls, text){const e=document.createElement(tag); if(cls) e.className=cls; if(text!==undefined) e.textContent=text; return e;}
function row(cells, head){const tr=h('tr'); cells.forEach((c,i)=>{const td=h(head?'th':'td', (c&&c.cls)||(i===0?'':'')); td.textContent=(c&&c.t!==undefined)?c.t:c; if(c&&c.cls) td.className=c.cls; tr.appendChild(td);}); return tr;}
const n = v => (v===null||v===undefined)?'\\u2014':String(v);
function glance(){
  const t=$('glance'); t.replaceChildren();
  t.appendChild(row(['Team','Lead','People','Mapped','Update channel readable','Tasks in scope','Assigned today','Carried open','Closed today','System-closed (excluded)','Claimed done','Verified done'],true));
  D.teams.forEach(s=>{const x=s.totals;
    t.appendChild(row([s.team_name,{t:s.lead,cls:'l'},s.members,s.mapped+'/'+s.members,s.claim_channels_readable+'/'+s.members,n(x.tasks_in_scope),n(x.assigned_today),n(x.carried_forward_open),n(x.closed_today),n(x.system_closed_excluded),n(x.claimed_completed),n(x.verified_completed)]));});
}
function show(id){
  const s=D.teams.find(x=>String(x.team_id)===String(id))||D.teams[0];
  $('team').value=String(s.team_id); location.hash='team='+s.team_id;
  $('th').textContent=s.team_name+' \\u2014 per person';
  $('teamnote').textContent='Lead: '+s.lead+' \\u00b7 '+s.members+' people';
  const k=$('kpis'); k.replaceChildren();
  [['People mapped',s.mapped+'/'+s.members],['Update channel readable',s.claim_channels_readable+'/'+s.members],
   ['Tasks in scope',n(s.totals.tasks_in_scope)],['Assigned today',n(s.totals.assigned_today)],
   ['Carried forward open',n(s.totals.carried_forward_open)],['Closed today',n(s.totals.closed_today)],
   ['Closed by system, not credited',n(s.totals.system_closed_excluded)],['Verified completions',n(s.totals.verified_completed)]]
   .forEach(([l,v])=>{const d=h('div','kpi'); d.appendChild(h('b','',v)); d.appendChild(h('span','',l)); k.appendChild(d);});
  const t=$('emp'); t.replaceChildren();
  t.appendChild(row(['Employee','Staff ID','Identity mapping','Updates readable','Tasks','Assigned today','Carried open','Closed today','Claimed done','System-closed','Proof unchecked','No evidence','In progress / blocked','Not verified','Ambiguous','Verified','Score'],true));
  s.employees.forEach(e=>{const c=e.counts;
    const tr=row([e.name+(e.is_lead&&!/lead/i.test(e.name)?' (lead)':''),n(e.staff_id),{t:e.mapping==='UNMAPPED'?'UNMAPPED':'derived, not signed off',cls:e.mapping==='UNMAPPED'?'l bad':'l'},
      {t:e.claim_channel_readable?'yes':'no',cls:e.claim_channel_readable?'ok':'warn'},
      c?c.tasks_in_scope:'\\u2014',c?c.assigned_today:'\\u2014',c?c.carried_forward_open:'\\u2014',c?c.closed_today:'\\u2014',c?c.claimed_completed:'\\u2014',c?c.system_closed_excluded:'\\u2014',c?c.proof_unverified:'\\u2014',c?c.evidence_missing:'\\u2014',c?(c.in_progress+c.blocked):'\\u2014',c?c.not_verified:'\\u2014',c?c.ambiguous:'\\u2014',c?c.verified_completed:'\\u2014',{t:'not available',cls:'l mut'}]);
    tr.firstChild.className='l'; t.appendChild(tr);
    if(e.note){const r=h('tr'); const td=h('td','l mut',e.name+': '+e.note); td.colSpan=17; r.appendChild(td); t.appendChild(r);}
  });
  const b=$('brk'); b.replaceChildren();
  const bd=s.validation_breakdown, mx=Math.max(1,...Object.values(bd));
  Object.entries(bd).sort((a,b2)=>b2[1]-a[1]).forEach(([key,v])=>{
    const r=h('div','brk'); r.appendChild(h('span','',key)); const w=h('span'); const i=h('i'); i.style.width=(100*v/mx)+'%'; w.appendChild(i); r.appendChild(w); r.appendChild(h('span','',String(v))); b.appendChild(r);});
}
function init(){
  $('sub').textContent='Work date '+D.meta.work_date+' \\u00b7 snapshot taken '+D.meta.captured_at_sl.replace('T',' ').slice(0,16)+' (Asia/Colombo) \\u00b7 EOD deadline 15:00, so today is not final';
  const sel=$('team'); D.teams.forEach(s=>{const o=h('option','',s.team_name+' (id '+s.team_id+')'); o.value=String(s.team_id); sel.appendChild(o);});
  sel.addEventListener('change',()=>show(sel.value));
  const m=(location.hash.match(/team=(\\d+)/)||[])[1];
  glance(); show(m||D.default_team_id);
  const ul=$('notes'); D.notes.forEach(t=>ul.appendChild(h('li','',t)));
}
init();
</script>
</body>
</html>
"""

_NOTES = [
    "A task closed by the system (quality hold, superseded, withdrawn, lead-rejected) is not an employee completion. "
    "It is counted separately and never credited.",
    "NOT VERIFIED means the evidence did not reach this tool, not that the person did nothing. It is never shown as zero.",
    "UNMAPPED means the person has no staff_id bridge row, so nothing can be read for them. That is not zero work.",
    "Identity mappings are all 'derived, not signed off': nobody has confirmed them yet (Apirame's blocker B-07).",
    "Verified completions stay at 0: a verified completion needs an independent outcome check or a staff closure with checked "
    "evidence. Listing outcome checks were not run in this snapshot.",
    "No score is shown. The scoring policy is not approved (blocker B-05).",
    "EOD timeliness is not shown: it needs update timestamps, which this snapshot does not carry, and the 15:00 deadline "
    "has not passed yet.",
    "Figures come from read-only queries through the MCP bridge, grouped and judged by Apirame's own rules engine "
    "(rules.py). They are an aggregate view, not a row-by-row audit trail.",
]


def anonymise(summaries: list[dict]) -> list[dict]:
    """Hide every identifying detail: names, team names, staff ids.

    Team names are lead names ("<lead> Team"), so they are replaced too. All
    figures are unchanged; only labels differ.
    """
    out = []
    for s in summaries:
        members = 0
        employees = []
        for e in s["employees"]:
            if e["is_lead"]:
                label = "Team lead"
            else:
                members += 1
                label = f"Member {members}"
            employees.append({**e, "name": label, "staff_id": None,
                              "staff_user_id": None, "match_basis": None})
        out.append({**s, "team_name": f"Team {s['team_id']}",
                    "lead": "Team lead", "employees": employees})
    return out


def build_html(summaries: list[dict], snapshot: dict, default_team_id: int,
               anonymised: bool = False) -> str:
    meta = snapshot["meta"]
    notes = _NOTES + [f"Snapshot limit: {x}." for x in meta["limits"]]
    if anonymised:
        summaries = anonymise(summaries)
        notes.insert(0, "Names, team names and staff ids are hidden in this "
                        "version. Teams are shown by id; members are numbered.")
    payload = {
        "meta": {"work_date": meta["work_date"],
                 "captured_at_sl": meta["captured_at_sl"]},
        "default_team_id": default_team_id,
        "teams": summaries,
        "notes": notes,
    }
    data = json.dumps(payload, ensure_ascii=True).replace("</", "<\\/")
    return _PAGE.replace("__DATA__", data)


def newest_snapshot() -> Path:
    found = sorted(DATA.glob("mcp_snapshot_*.json"))
    if not found:
        raise SystemExit(f"no mcp_snapshot_*.json in {DATA}")
    return found[-1]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--snapshot", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--anonymise", action="store_true",
                    help="hide names, team names and staff ids")
    args = ap.parse_args()

    path = args.snapshot or newest_snapshot()
    snapshot = mcp_summary.load_snapshot(path)
    teams = team_config.load_teams()
    html = build_html(mcp_summary.summarise_all(snapshot, teams), snapshot,
                      team_config.default_team_id(),
                      anonymised=args.anonymise)
    suffix = "_anon" if args.anonymise else ""
    out = args.out or (DATA / f"team_report_{snapshot['meta']['work_date']}"
                       f"{suffix}.html")
    out.write_text(html, encoding="utf-8")
    print(f"snapshot {path.name} -> {out}")
    print(f"{len(teams)} teams, "
          f"{sum(len(t.members) for t in teams.values())} people")


if __name__ == "__main__":
    main()
