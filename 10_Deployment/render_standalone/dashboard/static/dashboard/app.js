/* Dashboard shell: theme, scrollable tables, filtering, sorting.
 *
 * Progressive enhancement, deliberately. Every page here is server-rendered
 * and correct before this file runs; if it fails to load, is blocked, or
 * throws, the pages stay complete and usable - they simply stop being
 * sortable. Nothing below fetches data, and nothing writes anywhere.
 *
 * No framework, because there is nothing here a framework would do better:
 * the whole file is three enhancements over markup that already exists, and
 * a second frontend stack would have to be kept in step with the Django
 * templates that remain the source of the HTML.
 *
 * One rule worth stating, because it is a judgement and not a detail: a cell
 * whose text is not a number (NOT VERIFIED, UNAVAILABLE, an em dash) sorts to
 * the END in both directions. Treating it as zero would rank a team with no
 * reading below a team that genuinely did nothing, which is the same mistake
 * the rest of this application exists to avoid.
 */
(function () {
    "use strict";

    var THEME_KEY = "ph-theme";
    var FILTER_MIN_ROWS = 8;   // below this a search box is just clutter

    /* --- theme ----------------------------------------------------------- */

    function storedTheme() {
        try { return window.localStorage.getItem(THEME_KEY); }
        catch (e) { return null; }       // private mode, or storage disabled
    }

    function storeTheme(value) {
        try {
            if (value) { window.localStorage.setItem(THEME_KEY, value); }
            else { window.localStorage.removeItem(THEME_KEY); }
        } catch (e) { /* not fatal: the theme simply will not persist */ }
    }

    function systemPrefersDark() {
        return !!(window.matchMedia &&
                  window.matchMedia("(prefers-color-scheme: dark)").matches);
    }

    function currentlyDark() {
        var set = document.documentElement.getAttribute("data-theme");
        if (set === "dark") { return true; }
        if (set === "light") { return false; }
        return systemPrefersDark();
    }

    function applyTheme(value) {
        if (value) { document.documentElement.setAttribute("data-theme", value); }
        else { document.documentElement.removeAttribute("data-theme"); }
    }

    function syncToggleState(buttons) {
        // The template ships aria-pressed="false" because it cannot know the
        // theme: the choice lives in localStorage and in the OS setting, and
        // the server sees neither. Syncing it here is what makes the
        // attribute true rather than decorative.
        //
        // Found by probing the rendered page: with dark mode active the
        // button still reported aria-pressed="false", so a screen reader was
        // told the toggle was off while the dark theme was plainly on. The
        // click handler was correct; nothing had ever set the initial value.
        var pressed = currentlyDark() ? "true" : "false";
        Array.prototype.forEach.call(buttons, function (button) {
            button.setAttribute("aria-pressed", pressed);
        });
    }

    function wireThemeToggle() {
        var buttons = document.querySelectorAll("[data-theme-toggle]");
        if (!buttons.length) { return; }
        syncToggleState(buttons);
        Array.prototype.forEach.call(buttons, function (button) {
            button.addEventListener("click", function () {
                // Toggle against what is on screen now, so the first click
                // always visibly changes something even when the OS and the
                // stored preference disagree.
                var next = currentlyDark() ? "light" : "dark";
                applyTheme(next);
                storeTheme(next);
                syncToggleState(buttons);
            });
        });

        // Follow the OS while the user has expressed no preference of their
        // own. Without this the label goes stale the moment someone's
        // machine switches to dark in the evening.
        if (window.matchMedia) {
            var media = window.matchMedia("(prefers-color-scheme: dark)");
            var onChange = function () {
                if (!storedTheme()) { syncToggleState(buttons); }
            };
            if (media.addEventListener) {
                media.addEventListener("change", onChange);
            } else if (media.addListener) {
                media.addListener(onChange);
            }
        }
    }

    /* --- tables ---------------------------------------------------------- */

    function textOf(cell) {
        return (cell.textContent || "").replace(/\s+/g, " ").trim();
    }

    /** A number, or null when the cell does not hold one. */
    function numberOf(text) {
        if (!text) { return null; }
        // Strip thousands separators, currency and percent so "1,234" and
        // "£1,234" and "92%" all compare as numbers.
        var cleaned = text.replace(/[,\s£$€%]/g, "");
        if (cleaned === "" || !/^-?\d*\.?\d+$/.test(cleaned)) { return null; }
        var n = parseFloat(cleaned);
        return isNaN(n) ? null : n;
    }

    function bodyRows(table) {
        var body = table.tBodies[0];
        return body ? Array.prototype.slice.call(body.rows) : [];
    }

    function wrapForScrolling(table) {
        var parent = table.parentNode;
        if (!parent || parent.classList.contains("table-scroll")) { return; }
        var box = document.createElement("div");
        box.className = "table-scroll";
        // Reachable by keyboard only when it can actually scroll, so a
        // tab-through does not stop on every table on the page.
        parent.insertBefore(box, table);
        box.appendChild(table);
        if (box.scrollWidth > box.clientWidth) {
            box.setAttribute("tabindex", "0");
            box.setAttribute("role", "region");
            box.setAttribute("aria-label", "Scrollable table");
        }
    }

    function addFilter(table, rows) {
        var head = table.tHead;
        if (!head) { return; }

        var tools = document.createElement("div");
        tools.className = "table-tools";

        var id = "tf-" + Math.random().toString(36).slice(2, 9);
        var label = document.createElement("label");
        label.className = "sr-only";
        label.setAttribute("for", id);
        label.textContent = "Filter rows";

        var input = document.createElement("input");
        input.type = "search";
        input.id = id;
        input.placeholder = "Filter rows\u2026";
        input.autocomplete = "off";

        var count = document.createElement("span");
        count.className = "table-count";
        count.setAttribute("aria-live", "polite");
        count.textContent = rows.length + " rows";

        var none = document.createElement("p");
        none.className = "table-no-match";
        none.hidden = true;
        none.textContent = "No row matches that filter.";

        tools.appendChild(label);
        tools.appendChild(input);
        tools.appendChild(count);

        var scroll = table.parentNode;                 // .table-scroll
        var card = scroll.parentNode;
        card.insertBefore(tools, scroll);
        card.insertBefore(none, scroll.nextSibling);

        // Cache each row's searchable text once rather than per keystroke.
        var haystacks = rows.map(function (row) {
            return textOf(row).toLowerCase();
        });

        function run() {
            var q = input.value.toLowerCase().trim();
            var shown = 0;
            for (var i = 0; i < rows.length; i++) {
                var hit = !q || haystacks[i].indexOf(q) !== -1;
                rows[i].hidden = !hit;
                if (hit) { shown++; }
            }
            count.textContent = q
                ? shown + " of " + rows.length + " rows"
                : rows.length + " rows";
            none.hidden = shown !== 0;
        }

        input.addEventListener("input", run);
        // Escape clears, which is what a search field is expected to do.
        input.addEventListener("keydown", function (event) {
            if (event.key === "Escape" && input.value) {
                event.preventDefault();
                input.value = "";
                run();
            }
        });
    }

    function addSorting(table, rows) {
        var head = table.tHead;
        if (!head || !head.rows.length) { return; }
        // The last header row carries the column labels; earlier rows are
        // group headers that must not become sort controls.
        var headerRow = head.rows[head.rows.length - 1];
        var cells = Array.prototype.slice.call(headerRow.cells);

        cells.forEach(function (cell, index) {
            if (cell.colSpan > 1) { return; }
            cell.classList.add("sortable");
            cell.setAttribute("tabindex", "0");
            cell.setAttribute("role", "button");

            function sort() {
                var was = cell.getAttribute("aria-sort");
                var dir = was === "ascending" ? "descending" : "ascending";
                cells.forEach(function (other) { other.removeAttribute("aria-sort"); });
                cell.setAttribute("aria-sort", dir);

                var sign = dir === "ascending" ? 1 : -1;
                var keyed = rows.map(function (row, position) {
                    var target = row.cells[index];
                    var text = target ? textOf(target) : "";
                    return {
                        row: row,
                        text: text.toLowerCase(),
                        number: numberOf(text),
                        blank: text === "" || numberOf(text) === null,
                        position: position
                    };
                });

                var numeric = keyed.some(function (k) { return k.number !== null; });

                keyed.sort(function (a, b) {
                    if (numeric) {
                        // Absent values last in BOTH directions - see the
                        // note at the top of this file.
                        if (a.number === null && b.number === null) {
                            return a.position - b.position;
                        }
                        if (a.number === null) { return 1; }
                        if (b.number === null) { return -1; }
                        if (a.number !== b.number) {
                            return (a.number - b.number) * sign;
                        }
                        return a.position - b.position;
                    }
                    if (a.text === b.text) { return a.position - b.position; }
                    if (a.text === "") { return 1; }
                    if (b.text === "") { return -1; }
                    return a.text.localeCompare(b.text) * sign;
                });

                var body = table.tBodies[0];
                var fragment = document.createDocumentFragment();
                keyed.forEach(function (k) { fragment.appendChild(k.row); });
                body.appendChild(fragment);
            }

            cell.addEventListener("click", sort);
            cell.addEventListener("keydown", function (event) {
                if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    sort();
                }
            });
        });
    }

    function enhanceTables() {
        var tables = document.querySelectorAll("table.data");
        Array.prototype.forEach.call(tables, function (table) {
            if (table.hasAttribute("data-no-enhance")) { return; }
            var rows = bodyRows(table);
            if (!rows.length) { return; }
            wrapForScrolling(table);
            addSorting(table, rows);
            if (rows.length >= FILTER_MIN_ROWS) { addFilter(table, rows); }
        });
    }


    /* ----------------------------------------------------------------
       Combined detail counter.

       The publisher's quality gate joins Instructions, Deliverable and
       Acceptance Criteria and measures the RESULT. People read three boxes
       and assume three separate rules, so they write a long first box and
       two short ones, or three short ones that look complete, and only find
       out after submitting. This counts what the gate counts, as they type.

       The number comes from the server (`data-detail-min`), not from here.
       Nothing is enforced client-side: the server still decides, and with
       JavaScript off the page behaves exactly as before.
    ---------------------------------------------------------------- */

    function wireDetailCounter() {
        var grid = document.querySelector("[data-detail-min]");
        if (!grid) { return; }
        var minimum = parseInt(grid.getAttribute("data-detail-min"), 10);
        if (!minimum || minimum < 1) { return; }

        var parts = grid.querySelectorAll("[data-detail-part]");
        var readouts = grid.querySelectorAll("[data-detail-total]");
        if (!parts.length || !readouts.length) { return; }

        function update() {
            var total = 0;
            Array.prototype.forEach.call(parts, function (box) {
                total += box.value.trim().length;
            });
            var short = total < minimum;
            var text = short
                ? ("All three together: " + total + " of " + minimum +
                   " characters the gate needs.")
                : ("All three together: " + total + " characters. The gate's "
                   + "minimum of " + minimum + " is met.");
            Array.prototype.forEach.call(readouts, function (out) {
                out.textContent = text;
                out.hidden = false;
                out.classList.toggle("is-short", short);
            });
        }

        Array.prototype.forEach.call(parts, function (box) {
            box.addEventListener("input", update);
        });
        update();
    }

    function start() {
        try { wireThemeToggle(); } catch (e) { /* keep going */ }
        try { enhanceTables(); } catch (e) { /* page remains usable */ }
        try { wireDetailCounter(); } catch (e) { /* server still decides */ }
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", start);
    } else {
        start();
    }
}());
