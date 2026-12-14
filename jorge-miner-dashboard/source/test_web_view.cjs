// The web page draws the display view (/api/view) and nothing else. These
// draw view_fixture.json (built by display_view.py, see view_fixtures.py) with
// the page's own code. The display rules themselves are tested in Python
// (test_display_view.py); test_view_parity.py checks the TUI shows the same.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {test} = require('node:test');
const {draw, webPage} = require('./web_view_text.cjs');

const fixture = JSON.parse(fs.readFileSync(path.join(__dirname, 'view_fixture.json'), 'utf8'));

test('fleet: one row per view row, values and tones as given', () => {
    const web = draw(fixture.live).fleet;
    assert.equal(web.rows.length, fixture.live.fleet.rows.length);
    const bitaxe6 = web.rows.find(row => row.miner.text === 'Bitaxe6');
    assert.deepEqual(bitaxe6.state, {text: '●', tone: 'alert'});
    assert.deepEqual(bitaxe6.thermal, {text: 'NOT HASHING', tone: 'alert'});
    assert.equal(web.summary, 'Active 6/9 | Health 82% | Alerts 3');
    assert.equal(web.head, 'State Miner TH/s ASIC VR MHz Thermal');
    assert.equal(web.thermal_counts, 'STABLE 2 HOLDING 0 COOLING 1 MAX COOLING 0');
    assert.deepEqual(web.thermal_count_tones, ['good', 'warn', 'alert', 'bad']);
});

test('fleet: names are escaped and offline rows are dimmed', () => {
    const {node, context} = webPage();
    context.renderView(fixture.live);
    const html = node('minerGrid').innerHTML;
    assert.ok(html.includes('Bitaxe&lt;b&gt;'));
    assert.ok(!html.includes('Bitaxe<b>'));
    assert.ok(/live-fleet-row is-local is-inactive" data-miner="BitaxeDown"/.test(html));
});

test('health: services, events and averages; no repeat of page 1', () => {
    const web = draw(fixture.live).health;
    assert.equal(web.services, 'Thermal Management ● Online Miner Logging ● Online Office Pi ● Fresh');
    const html = require('fs').readFileSync(require('path').join(__dirname, 'static/dashboard.html'), 'utf8');
    assert.ok(!html.includes('id="healthTotal"'));
    assert.ok(!html.includes('id="thermalStrip"'));
    assert.equal(web.events.length, 3);
    assert.equal(web.averages.length, fixture.live.health.averages.length);
    assert.equal(draw(fixture.empty).health.events_text, 'No thermal events in the recent log.');
});

test('mining: allocation shows every pool and sums to 100%', () => {
    const web = draw(fixture.live).mining;
    assert.ok(Math.abs(web.allocation_widths.reduce((a, b) => a + b, 0) - 100) < 1e-9);
    assert.equal(web.allocation_widths.length, fixture.live.mining.allocation.length);
    assert.equal(web.total, fixture.live.mining.total);
    assert.ok(web.allocation_legend.includes('BCH SoloPool 0.0%'));
});

test('mining: cards for solo and other pools; Braiins and DGB keep their own panels', () => {
    const web = draw(fixture.live).mining;
    assert.ok(web.cards_html.includes('data-pool="unMineable"'));
    assert.ok(web.cards_html.includes('data-pool="Umbrel Solo"'));
    assert.ok(!web.cards_html.includes('data-pool="Braiins"'));
    assert.ok(!web.cards_html.includes('data-pool="DGB SHA-256d"'));
    assert.equal((web.cards_html.match(/Best \/ network/g) || []).length, 2);   // solo cards only
    assert.ok(web.cards_html.includes('● 0 OF 2 MINERS WORKING'));
    assert.equal(web.dgb_hidden, false);
    assert.ok(web.dgb_text.startsWith('0.90 TH ● 1 OF 2 MINERS WORKING'));
    assert.equal(web.braiins_hidden, false);
    assert.ok(web.braiins.includes('Remote-S21 6.20 TH OFF-SITE · OK'));
});

test('mining: names are escaped and fallback is flagged', () => {
    const web = draw(fixture.live).mining;
    assert.ok(!web.cards_html.includes('<img'));
    assert.ok(web.cards_html.includes('&lt;img src=x&gt;:3333'));
    assert.ok(web.cards_html.includes('FALLBACK 1'));
});

test('no data: grid and Braiins panel hide, nothing breaks', () => {
    const web = draw(fixture.empty);
    assert.equal(web.fleet.rows.length, 0);
    assert.equal(web.mining.solo_grid_hidden, true);
    assert.equal(web.mining.braiins_hidden, true);
    assert.equal(web.mining.dgb_hidden, true);
    assert.deepEqual(web.mining.allocation_widths, []);
    assert.equal(web.mining.braiins, '0.00 TH 0.00 TH Braiins API unavailable or no workers');
});
