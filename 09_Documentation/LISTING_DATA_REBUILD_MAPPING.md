# `listing_data` rebuild — ledsone → order_management_copy mapping proposal

**Status: PROPOSAL FOR REVIEW. Nothing has been written. No production table
has been created, altered or loaded.**

Prepared 2026-12-01 because `order_management_copy.public.listing_data` is
empty and the original external ETL could not be located (see
*Loader search* below). This document is the mapping the authorised owner
must approve **before** any staging rebuild is attempted.

## Why this matters right now

```
public.listing_data                       0 rows  (heap 0 bytes)
  → staging_ai.v_inventory_listing_live   0 rows
  → LPT-032-N1 / LPT-032-V1 / LPT-043-V2 build their test task text as
    'Create a new listing for ' || (SELECT sku FROM v_inventory_listing_live …)
    → NULL → ERROR: null value in column "text" of person_board_post
  → TASK_DOOR_SELFTEST FAIL (288/315)
  → FailureCatch CLOSES KIND:GENERAL and KIND:LISTING_CONTENT
  → every GENERAL and LISTING_CONTENT task is held on arrival, company-wide
```

One held task is already unrecoverable: `TMP-22-0001` → `BP-690381`,
Jubista → Ilakkiya (staff_id 198). A held post spends its `source_ref`
permanently.

## Loader search — the original ETL was NOT found

| Searched | Result |
|---|---|
| Windows Task Scheduler on the operator PC | no `listing_data` job (the 7 listing-named tasks are unrelated dashboards) |
| `staging_ai.job_registry` (in-database scheduler) | no job writes `listing_data`; all listing-named jobs are analytics functions |
| `pg_proc` in `order_management_copy` | 50+ functions **read** `listing_data`; **none writes it** |
| `pg_proc` in `ledsone` | no function mentions `listing_data` or `order_management_copy` |
| `pg_cron` | extension **not installed** |
| `pg_stat_statements` | **not installed** — the original INSERT cannot be recovered |
| `mysql_raw_data` | holds only `sub_source` (~185 rows); no listing source table |
| Filesystem scan of every project folder on the operator PC (`.py .js .ts .sql .json .yml .yaml .ps1 .sh .md .ipynb`) | **zero matches** for `listing_data` outside this repository, which has none either |

**Conclusion:** the loader is an external application, outside both the
operator PC and either database. Elevated database rights do not reveal or
start it. Only its operator can re-run it.

## What IS already in place

* Foreign server **`erp_ledsone`** → `host=169.58.91.229 dbname=ledsone`,
  with the `dblink` extension installed. The copy route exists.
* `ledsone.listings.{ebay,amazon,shopify}_listings` are healthy:
  170,027 / 129,942 / 93,366 rows.

## Confirmed semantics (evidence, not assumption)

* `v_inventory_listing_live` exposes `ch ← which_channel_name`,
  `acct ← channel`, `mp ← market_place`, and filters
  `COALESCE(is_deleted::text,'0') IN ('0','false')` and
  `COALESCE(fulfilment,'merchant') <> 'fba'`.
* The self-tests query `WHERE l.ch = 'amazon'` / `'ebay'`, so
  **`which_channel_name` holds lower-case channel names**.
* `market_place` must match the view's own `site(mp,…)` list
  (`UK, Germany, US, France, Italy, Spain, Netherlands, Ireland, Austria,
  Belgium, Poland, Sweden, Canada, Mexico`). `ledsone`'s `site` column holds
  **exactly those values** — a confirmed 1:1 mapping.
* `sub_source` joins `mysql_raw_data.sub_source.sub_source`.

## The mapping — 44 of 54 columns derive directly

`E` = `listings.ebay_listings`, `A` = `listings.amazon_listings`,
`S` = `listings.shopify_listings`. Blank means the channel has no such
column and the value would be NULL, as it is for that channel today.

| # | `listing_data` column | E | A | S | Source / rule |
|---|---|---|---|---|---|
| 3 | `sku` | ✓ | ✓ | ✓ | `sku` |
| 4 | `mapped_sku` | | ✓ | ✓ | `mapped_sku` |
| 29 | `parent_sku` | ✓ | ✓ | ✓ | `parent_sku` |
| 15 | `price` | ✓ | ✓ | ✓ | `price` |
| 30 | `compare_price` | | | ✓ | `compare_price` |
| 16 | `currency` | ✓ | ✓ | ✓ | `currency` |
| 17 | `title` | ✓ | ✓ | ✓ | `title` |
| 18 | `product_description` | ✓ | ✓ | ✓ | `product_description` |
| 19 | `product_type` | ✓ | ✓ | ✓ | `product_type` |
| 9 | `quantity` | ✓ | ✓ | ✓ | `quantity` |
| 31 | `quantity_sold` | ✓ | | | `quantity_sold` |
| 10 | `list_qty` | ✓ | ✓ | ✓ | `listing_max_platform_stock` |
| 26 | `main_image_url` | ✓ | ✓ | ✓ | `main_image_url` |
| 27 | `status` | ✓ | ✓ | ✓ | `status` |
| 38 | `listing_url` | ✓ | ✓ | ✓ | `listing_url` |
| 39 | `selected_variations` | ✓ | ✓ | ✓ | `selected_variations::text` (jsonb → text) |
| 12 | `is_parent` | ✓ | ✓ | ✓ | `is_parent` |
| 13 | `is_child` | ✓ | ✓ | ✓ | `is_child` |
| 40 | `all_list` | ✓ | ✓ | ✓ | `all_list` |
| 11 | `wrong_sku` | ✓ | ✓ | ✓ | `wrong_sku` |
| 49 | `is_ended` | ✓ | ✓ | | `is_ended` |
| 47 | `end_date` | ✓ | ✓ | | `end_date` |
| 32 | `category_id` | ✓ | ✓ | | `category_id` |
| 33 | `shop_cate_id` | ✓ | | | `shop_cate_id` |
| 41 | `img_type` | ✓ | | | `img_type` |
| 8 | `fulfilment` | | ✓ | | `fulfilment` (drives the `<> 'fba'` filter) |
| 21 | `shipping_id` | | ✓ | | `shipping_id` |
| 34 | `region` | | ✓ | | `region` |
| 35 | `region_id` | | ✓ | | `region_id` |
| 20 | `shopify_handle` | | | ✓ | `shopify_handle` |
| 37 | `channel` | | | ✓ | `channel` (the view's `acct`) |
| 43 | `image_id` | | | ✓ | `image_id` |
| 44 | `image_pos` | | | ✓ | `image_pos` |
| 52 | `alt_text` | | | ✓ | `alt_text` |
| 46 | `shop_inv_item_id` | | | ✓ | `shop_inv_item_id` |
| 45 | `alt_warehouse` | ✓ | ✓ | ✓ | `alternative_warehouse` |
| 7 | `sub_source` | ✓ | ✓ | ✓ | `sub_source` |
| 53 | `created_at` | ✓ | ✓ | ✓ | `created_at` |
| 54 | `updated_at` | ✓ | ✓ | ✓ | `updated_at` |
| 6 | `market_place` | ✓ | ✓ | ✓ | `site` — **confirmed 1:1** with the view's list |
| 2 | `ref_id` | ✓ | ✓ | ✓ | `E.item_id` / `A.asin` / `S.item_id` — inferred from index `idx_ebay_prod_ref_channel_valid(ref_id, which_channel…)` |
| 5 | `which_channel_name` | ✓ | ✓ | ✓ | literal `'ebay'` / `'amazon'` / `'shopify'` — **confirmed** by the self-test predicate `l.ch = 'amazon'` |
| 25 | `sub_source_name` | ✓ | ✓ | ✓ | `mysql_raw_data.sub_source.ss_name` joined on `sub_source` |
| 42 | `is_deleted` | ✓ | ✓ | ✓ | literal `0`. The view reads NULL as `'0'`, so this is safe either way |

## The 10 columns that CANNOT be derived — owner input required

These have no source in `ledsone` and must not be invented. Each would be
left NULL unless the owner supplies the rule.

| # | Column | Why it is a blocker |
|---|---|---|
| 1 | `id` | `bigint`, not nullable in practice. Per-channel `id` values **collide** across the three tables. The original surrogate key rule is unknown. |
| 22 | `which_channel` | `integer` channel code. **The code values are unknown** — the table is empty, so no sample survives. Several downstream functions filter on it. |
| 36 | `which_channel_new` | second integer channel code; relationship to `which_channel` unknown |
| 14 | `is_offer` | no source |
| 28 | `offer_id` | no source |
| 23 | `profile_name` | no source |
| 24 | `price_per_order` | no source |
| 48 | `row_update` | no source; semantics (load stamp?) unknown |
| 50 | `sys_mapped_sku` | no source; presumably system-derived |
| 51 | `temp_check` | no source |

**`which_channel` is the one that matters most.** It is indexed
(`idx_ebay_prod_ref_channel_valid`) and read by downstream consumers. A
guessed code would make them silently wrong.

## Risk the owner is being asked to weigh

`v_inventory_listing_live` needs only **12** of the 54 columns
(`channel, fulfilment, id, is_deleted, is_ended, mapped_sku, market_place,
quantity, sku, status, sub_source, which_channel_name`). A 12-column load
would reopen the permits.

It would also leave the other ~42 columns wrong or empty for **20+ consumers**
— `fn_content_brief_v2`, `fn_gap_catalogue_scan`,
`fn_balance_price_sku_propose`, `fn_aios_rebuild_sku_league` and others.
A source that answers *incorrectly* is worse than one that does not answer,
which is the founding rule of this project. **A partial load is therefore not
recommended**, and is not what this proposal asks approval for.

## Proposed procedure, if approved

Nothing below touches the live table until the final step, which is a
separate approval.

1. Create `public.listing_data_rebuild`, `LIKE public.listing_data`.
   Isolated; no view, function or consumer points at it.
2. Load it from `erp_ledsone` via `dblink`, per the mapping above, with the
   10 unknown columns NULL unless the owner supplies rules.
3. **Source reconciliation** — per channel and marketplace, compare row
   counts against `ledsone` (expect 170,027 / 129,942 / 93,366) and
   reconcile `sku` sets; report every difference.
4. **Downstream validation** — point a *copy* of
   `v_inventory_listing_live` at the staging table and confirm it returns
   usable rows for `(ch='amazon', mp='UK')` and `(ch='ebay', mp='UK')`,
   which is what the three failing tests need.
5. Report the reconciliation and validation results and **stop**.
6. Production swap only on a further explicit approval. The empty original
   is retained for rollback.

## Rollback

The live table is untouched through steps 1–5. If a swap is later approved
and must be reversed, the original (empty) table is retained under a dated
name and restored by rename; no consumer definition changes, because the
rebuild is `LIKE` the original.

## Exact next action

**Preferred — no rebuild needed.** The external ETL operator re-runs the
original loader. That restores all 54 columns correctly, including the 10
this proposal cannot derive, and the permits reopen by themselves once
`TASK_DOOR_SELFTEST` passes.

**Only if that operator cannot be found:** the authorised owner approves
this mapping, supplies the rules for `id`, `which_channel` and
`which_channel_new`, and provides write access for the staging rebuild
through a secure channel — never in chat.

Until either happens, `KIND:GENERAL` and `KIND:LISTING_CONTENT` stay closed,
no PH task is published, and `send_permit` is not touched.
