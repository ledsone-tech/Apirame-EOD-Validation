"""The dashboard shell: dark mode, responsive tables, enhancement contract.

Two things here are easy to break without noticing, so both are pinned.

1. **The JS and the CSS are one feature in two files.** `app.js` creates
   elements and gives them class names; `app.css` is the only thing that
   makes them look like anything. A class renamed on one side leaves a
   filter box with no styling, which looks like a rendering bug rather than
   a missing rule.

2. **`department_eod` must keep shipping no stylesheet.** The module is
   vendored into another Django project and inherits that host's CSS
   vocabulary. The moment one of its templates links a stylesheet or carries
   a `<style>` block, the vendored copy starts fighting its host - and that
   failure appears in the OTHER repository, where nobody is looking.
"""

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
HOST = REPO / "10_Deployment" / "render_standalone" / "dashboard"
CSS = HOST / "static" / "dashboard" / "app.css"
JS = HOST / "static" / "dashboard" / "app.js"
BASE = HOST / "templates" / "dashboard" / "base.html"
MODULE_TEMPLATES = REPO / "04_Build" / "department_eod" / "templates"


@pytest.fixture(scope="module")
def css():
    return CSS.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def js():
    return JS.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def base():
    return BASE.read_text(encoding="utf-8")


# --- the JS/CSS contract -----------------------------------------------------

def test_every_class_the_js_creates_is_styled(css, js):
    names = set()
    for blob in re.findall(r'className = "([a-z0-9\- ]+)"', js):
        names.update(blob.split())
    names.update(re.findall(r'classList\.add\("([a-z0-9\-]+)"\)', js))
    assert names, "no classes found - did the JS change shape?"
    missing = sorted(n for n in names if f".{n}" not in css)
    assert not missing, f"the JS creates unstyled classes: {missing}"


def test_the_filter_label_is_hidden_without_being_removed(css, js):
    """`sr-only`, not `display: none`: the label still has to be announced."""
    assert 'className = "sr-only"' in js
    block = css[css.index(".sr-only"):css.index(".sr-only") + 400]
    assert "clip:" in block or "clip-path" in block
    assert "display: none" not in block


# --- dark mode ---------------------------------------------------------------

def test_dark_mode_follows_the_system(css):
    assert "prefers-color-scheme: dark" in css


def test_dark_mode_can_be_overridden_in_both_directions(css):
    """A toggle that cannot disagree with the OS is not a toggle."""
    assert '[data-theme="dark"]' in css
    assert '[data-theme="light"]' in css


def test_the_system_rule_yields_to_an_explicit_light_choice(css):
    """Without `:not([data-theme="light"])`, choosing light on a dark OS
    would be silently ignored."""
    assert ':root:not([data-theme="light"])' in css


def test_dark_mode_redefines_tokens_rather_than_rules(css):
    """The whole point: no rule above had to change. If the dark block
    contains ordinary declarations it has started duplicating layout."""
    start = css.index(':root[data-theme="dark"]')
    block = css[start:css.index("}", start)]
    # Comments out first. A `/* ... */` lands inside whichever
    # split(";") chunk it sits in, so an explanatory note beside a token
    # read as a non-token declaration and failed this - which says
    # nothing about whether dark mode is redefining layout. Stripping
    # them keeps the check on declarations, where it belongs: a real
    # `background: red;` in this block still fails.
    block = re.sub(r"/\*.*?\*/", "", block, flags=re.S)
    # Drop the selector itself before splitting. It used to be skipped
    # by discarding any chunk containing ":root" - but the selector
    # lives in the FIRST split(";") chunk, so that also discarded the
    # first declaration of the block. A `background: red;` written
    # directly under the opening brace was never examined.
    block = block[block.index("{") + 1:]
    declarations = [d.strip() for d in block.split(";") if ":" in d]
    non_token = [d for d in declarations
                 if not d.lstrip().startswith("--")
                 and not d.lstrip().startswith("color-scheme")]
    assert not non_token, f"dark mode is doing more than tokens: {non_token}"


def _dark_tokens(css, marker):
    start = css.index(marker)
    block = css[start:css.index("}", start)]
    return dict(re.findall(r"(--[a-z0-9\-]+):\s*([^;]+);", block))


def test_both_dark_selectors_carry_the_same_token_names(css):
    assert set(_dark_tokens(css, ':root[data-theme="dark"]')) == set(
        _dark_tokens(css, ':root:not([data-theme="light"])'))


def test_both_dark_selectors_carry_the_same_token_VALUES(css):
    """Names matching is not enough, and this caught a real one.

    `--surface-2` was written `#16203442` under `prefers-color-scheme` and
    `#162034` under `[data-theme]` - an eight-digit hex, so semi-transparent
    in one dark mode and opaque in the other. Identical token names, two
    different surfaces, and visible only to someone whose OS setting
    disagrees with their toggle.
    """
    system = _dark_tokens(css, ':root:not([data-theme="light"])')
    explicit = _dark_tokens(css, ':root[data-theme="dark"]')
    differing = {k: (system[k].strip(), explicit[k].strip())
                 for k in system
                 if system[k].strip() != explicit[k].strip()}
    assert not differing, f"the two dark modes disagree: {differing}"


def test_the_theme_is_applied_before_first_paint(base):
    """A deferred script would flash a light page on a dark screen."""
    head = base[:base.index("</head>")]
    assert "ph-theme" in head
    assert "data-theme" in head
    assert "defer" not in head[head.index("ph-theme") - 200:head.index("ph-theme")]


def test_the_prepaint_script_survives_blocked_storage(base):
    """localStorage throws in some private modes; a theme is not worth a
    blank page."""
    head = base[:base.index("</head>")]
    assert "try" in head and "catch" in head


def test_the_enhancement_script_is_deferred(base):
    """Nothing on the page waits for it, so it must not block parsing."""
    assert re.search(r"app\.js'[^>]*defer|defer[^>]*app\.js", base)


def test_the_toggle_reports_its_state_rather_than_the_templates_guess(js):
    """Found by probing the rendered page, not by reading the code.

    With dark mode active the button still reported `aria-pressed="false"`,
    so a screen reader was told the toggle was off while the dark theme was
    plainly on. The click handler had always been right; nothing had ever
    set the INITIAL value, and the template cannot - it ships a literal
    because the server sees neither localStorage nor the OS setting.
    """
    assert "syncToggleState" in js
    wiring = js[js.index("function wireThemeToggle"):]
    # Everything before the first listener is the startup path.
    body = wiring[:wiring.index("addEventListener")]
    assert "syncToggleState(buttons)" in body, (
        "the toggle's state is never synced before the first click")


def test_the_toggle_follows_the_os_until_the_user_chooses(js):
    """Otherwise the label goes stale when a machine switches to dark in the
    evening and the user has expressed no preference of their own."""
    assert "prefers-color-scheme: dark" in js
    assert "storedTheme()" in js


def test_the_toggle_exists_and_is_labelled(base):
    assert "data-theme-toggle" in base
    assert "aria-label" in base[base.index("data-theme-toggle") - 300:
                                base.index("data-theme-toggle") + 300]


# --- responsive and accessible ----------------------------------------------

@pytest.mark.parametrize("width", ["640px", "860px"])
def test_there_is_a_breakpoint_for_small_screens(css, width):
    assert f"max-width: {width}" in css


def test_a_data_table_scrolls_rather_than_reflowing(css):
    """Reflowing a data table loses the row relationships that make it
    readable, so it scrolls sideways inside its card instead."""
    assert ".table-scroll" in css
    block = css[css.index(".table-scroll"):css.index(".table-scroll") + 300]
    assert "overflow-x: auto" in block


def test_table_headers_stay_visible_while_scrolling(css):
    assert "position: sticky" in css


def test_the_spinner_respects_reduced_motion(css):
    assert "prefers-reduced-motion" in css


def test_sort_state_is_exposed_to_assistive_technology(css, js):
    assert 'aria-sort' in css and 'aria-sort' in js


def test_sortable_headers_are_keyboard_reachable(js):
    assert 'setAttribute("tabindex", "0")' in js
    assert '"Enter"' in js and '" "' in js


def test_the_row_count_is_announced_as_it_changes(js):
    assert 'aria-live' in js


def test_print_hides_the_chrome_and_keeps_the_data(css):
    assert "@media print" in css
    block = css[css.index("@media print"):]
    for chrome in (".nav", ".table-tools", ".theme-toggle"):
        assert chrome in block


# --- the vendoring contract --------------------------------------------------

def test_the_module_still_ships_no_stylesheet():
    """department_eod inherits its host's CSS. If that stops being true the
    breakage shows up in the OTHER repository it is vendored into."""
    offenders = []
    for path in MODULE_TEMPLATES.rglob("*.html"):
        text = path.read_text(encoding="utf-8")
        if "<style" in text or re.search(r'<link[^>]+stylesheet', text):
            offenders.append(path.name)
    assert not offenders, f"module templates now carry CSS: {offenders}"


def test_the_module_ships_no_javascript_either():
    module = REPO / "04_Build" / "department_eod"
    assert not list(module.rglob("*.js"))


def test_the_shell_classes_live_in_the_host_not_the_module(css):
    """These are host-level concerns, which is why every module page gains
    them without a template edit."""
    for name in (".table-scroll", ".theme-toggle", ".kpi", ".state-error"):
        assert name in css


# --- the judgement call, pinned ---------------------------------------------

def test_a_non_numeric_cell_sorts_last_in_both_directions(js):
    """NOT VERIFIED must not sort as zero. Treating it as zero would rank a
    team with no reading below a team that genuinely did nothing - the same
    mistake the rest of the application exists to avoid."""
    assert "a.number === null) { return 1" in js
    assert "b.number === null) { return -1" in js


def test_sorting_is_stable_on_equal_keys(js):
    """Otherwise rows shuffle on every re-sort and the table looks broken."""
    assert "a.position - b.position" in js


def test_an_absent_kpi_value_is_not_styled_like_a_figure(css):
    """NOT VERIFIED set in 1.5rem reads as a headline result."""
    assert ".kpi-value.is-absent" in css


def test_the_enhancement_cannot_break_the_page(js):
    """Every entry point is wrapped: the pages are server-rendered and
    correct before this file runs."""
    start = js.index("function start()")
    block = js[start:start + 400]
    assert block.count("try {") >= 2
