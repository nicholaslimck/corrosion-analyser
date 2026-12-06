"""Browser-level invariants that unit tests cannot see.

Two fixes in this repo were reported as verified and then defeated by the
cascade once merged: a Dash callback lost the aria-modal race with Bootstrap's
JS, and an ``h1`` rule lost to the Bootswatch stylesheet that loads after the
assets. Neither is visible to pytest, flake8, or a code read - only a rendered
page tells the truth.

Run against a live app (any merged state):

    LOG_LEVEL=WARNING PYTHONPATH=. .venv/bin/python -m src.app &
    UI_BASE_URL=http://localhost:8050 .venv/bin/python -m pytest tests/unittests/test_ui_invariants.py -v

Skipped by default so the suite stays browser-free in CI unless opted in.
"""
import json
import os
import subprocess

import pytest

BASE_URL = os.environ.get('UI_BASE_URL')
RAMPS = '/home/hermes/cognote/node_modules/playwright'
CHROMIUM = '/home/hermes/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome'

pytestmark = pytest.mark.skipif(
    not BASE_URL or not os.path.exists(RAMPS),
    reason='set UI_BASE_URL and install the playwright harness to run browser invariants',
)


def _run(script: str) -> dict:
    """Execute a Playwright snippet and return its printed JSON payload."""
    path = '/tmp/ui-invariants-probe.js'
    with open(path, 'w') as handle:
        handle.write(script)
    result = subprocess.run(
        ['node', path],
        capture_output=True, text=True, timeout=180,
        env={**os.environ, 'BASE_URL': BASE_URL},
    )
    if result.returncode != 0:
        pytest.fail(f'probe failed: {result.stderr[-800:]}')
    for line in reversed(result.stdout.strip().splitlines()):
        if line.startswith('{'):
            return json.loads(line)
    pytest.fail(f'no JSON in probe output: {result.stdout[-500:]}')


def _probe(body: str) -> str:
    return f"""
const pw = require('{RAMPS}');
(async () => {{
  const b = await pw.chromium.launch({{ executablePath: '{CHROMIUM}', args: ['--no-sandbox'] }});
  const p = await b.newPage({{ viewport: {{ width: 1440, height: 900 }} }});
  await p.goto(process.env.BASE_URL + '/defect-analysis', {{ waitUntil: 'networkidle' }});
  await p.waitForTimeout(6000);
  {body}
  await b.close();
}})().catch(e => {{ console.error(e); process.exit(1); }});
"""


def test_skip_link_is_legible():
    """A focused skip link must not render its text on its own fill colour."""
    out = _run(_probe("""
  await p.keyboard.press('Tab');
  for (let i = 0; i < 40; i++) {
    if (await p.evaluate("document.activeElement && document.activeElement.className.includes('skip-link')")) break;
    await p.keyboard.press('Tab');
  }
  console.log(JSON.stringify(await p.evaluate(`(() => {
    const e = document.querySelector('.skip-link'); const c = getComputedStyle(e);
    return {color: c.color, bg: c.backgroundColor};
  })()`)));
"""))
    assert out['color'] != out['bg'], 'skip link text matches its background (1.00:1)'


def test_docked_panel_is_not_modal():
    """The docked panel is a region; Bootstrap re-applies dialog/true on open."""
    out = _run(_probe("""
  console.log(JSON.stringify(await p.evaluate(`(() => {
    const e = document.getElementById('input_sidebar');
    return e ? {role: e.getAttribute('role'), modal: e.getAttribute('aria-modal')} : {};
  })()`)));
"""))
    assert out['role'] == 'region', f"panel role is {out.get('role')!r}"
    assert out['modal'] == 'false', f"panel aria-modal is {out.get('modal')!r}"


def test_verdict_outranks_the_page_title():
    """The decision must not be the smaller type on its own screen."""
    out = _run(_probe("""
  await p.click('#single_defect_table_analyse');
  await p.waitForTimeout(4500);
  console.log(JSON.stringify(await p.evaluate(`(() => {
    const h1 = document.querySelector('h1');
    const v = document.querySelector('.verdict-card h2') || document.querySelector('.verdict-card h5');
    return {h1: h1 ? parseFloat(getComputedStyle(h1).fontSize) : null,
            verdict: v ? parseFloat(getComputedStyle(v).fontSize) : null};
  })()`)));
"""))
    assert out['h1'] is not None and out['verdict'] is not None
    assert out['verdict'] >= out['h1'], f"verdict {out['verdict']}px < title {out['h1']}px"


def test_first_paint_publishes_no_verdict():
    """An exportable pass before anyone pressed Analyse is the P1 this guards."""
    out = _run(_probe("""
  console.log(JSON.stringify(await p.evaluate(`(() => ({
    body: document.getElementById('single_defect_table_evaluation').innerText,
    print: document.getElementById('print-button').disabled,
    md: document.getElementById('download-markdown-button').disabled,
    json: document.getElementById('download-json-button').disabled,
    storeEmpty: !document.getElementById('report-store')
  }))()`)));
"""))
    assert 'not yet assessed' in out['body'].lower(), f"first paint shows: {out['body'][:120]!r}"
    assert out['print'] and out['md'] and out['json'], 'exports enabled before any run'


def test_export_enables_only_after_a_run():
    out = _run(_probe("""
  await p.click('#single_defect_table_analyse');
  await p.waitForTimeout(4500);
  console.log(JSON.stringify(await p.evaluate(`(() => ({
    verdict: document.querySelector('.verdict-card') ? document.querySelector('.verdict-card').innerText : '',
    md: document.getElementById('download-markdown-button').disabled
  }))()`)));
"""))
    assert 'Corrosion is' in out['verdict'], 'no verdict after pressing Analyse'
    assert out['md'] is False, 'exports stayed disabled after a successful run'


def test_panel_does_not_cover_results_at_tablet_width():
    """768-1200px used to be a gap: overlay drawer, no auto-close, no dock."""
    script = f"""
const pw = require('{RAMPS}');
(async () => {{
  const b = await pw.chromium.launch({{ executablePath: '{CHROMIUM}', args: ['--no-sandbox'] }});
  const p = await b.newPage({{ viewport: {{ width: 1024, height: 768 }} }});
  await p.goto(process.env.BASE_URL + '/defect-analysis', {{ waitUntil: 'networkidle' }});
  await p.waitForTimeout(6000);
  console.log(JSON.stringify(await p.evaluate(`(() => {{
    const s = document.getElementById('input_sidebar');
    const v = document.getElementById('single_defect_table_evaluation');
    if (!s || !v) return {{panel: !!s, verdict: !!v}};
    const sr = s.getBoundingClientRect(), vr = v.getBoundingClientRect();
    return {{panel: true, verdict: true, overlap: Math.max(0, Math.round(sr.right - vr.left))}};
  }})()`)));
  await b.close();
}})().catch(e => {{ console.error(e); process.exit(1); }});
"""
    out = _run(script)
    assert out.get('overlap') == 0, f"panel overlaps the verdict by {out.get('overlap')}px at 1024px"
