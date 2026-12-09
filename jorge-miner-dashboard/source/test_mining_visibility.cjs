// Mining page (page 3): allocation and pool cards come from data.pools, the
// pools each miner actually reports. Runs renderStrategy against a fake DOM.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const {test} = require('node:test');

function dashboard() {
    const nodes = new Map();
    const node = id => {
        if (!nodes.has(id)) nodes.set(id, {
            hidden: false, style: {}, textContent: '', innerHTML: '', className: '',
            addEventListener: () => {},
        });
        return nodes.get(id);
    };
    const context = vm.createContext({document: {getElementById: node, querySelector: node}});
    const script = fs.readFileSync(path.join(__dirname, 'static/dashboard.js'), 'utf8');
    vm.runInContext(script.split("const swipe = el('swipeContainer');")[0], context);
    return {node, render: data => context.renderStrategy(data)};
}

function pool(name, kind, th, assigned = 1, active = th > 0 ? assigned : 0, extra = {}) {
    return {name, kind, coin: kind === 'solo' ? 'BTC' : '', hashrate_th: th, assigned_count: assigned,
        active_count: active, assigned_miners: [{name: `${name}-m1`, active: th > 0}],
        session_best: 5e7, historic_best: 2e10, odds: {difficulty: 1.45e14, day_den: 3.9e6, month_den: 1.3e5},
        servers: [], fallback_count: 0, ...extra};
}

const live = () => ({
    updated: 'now', braiins: {hash_rate_60m_th: 17.2},
    pools: [
        pool('Braiins', 'pool', 17.2, 3),
        pool('unMineable', 'pool', 6.8, 6),
        pool('Umbrel Solo', 'solo', 1.2),
        pool('LetsMine Solo', 'solo', 0.7),
    ],
    braiins_workers: [{name: 'NOctaxe', th_device: 10.1, scope: 'OFF-SITE', state: 'ok'}],
});

test('allocation shows every detected pool and sums to 100%', () => {
    const {node, render} = dashboard();
    render(live());
    const bar = node('allocationBar').innerHTML;
    for (const name of ['Braiins', 'unMineable', 'Umbrel Solo', 'LetsMine Solo']) assert.ok(bar.includes(`title="${name}"`), name);
    const widths = [...bar.matchAll(/width:([\d.]+)%/g)].map(m => Number(m[1]));
    assert.ok(Math.abs(widths.reduce((a, b) => a + b, 0) - 100) < 1e-9);
    assert.equal(node('strategyTotal').textContent, '25.90 TH');
    assert.ok(node('allocationLegend').innerHTML.includes('unMineable 26.3%'));
});

test('cards for solo and other pools; Braiins keeps its panel; DGB hidden when unused', () => {
    const {node, render} = dashboard();
    render(live());
    const cards = node('poolCards').innerHTML;
    assert.ok(cards.includes('data-pool="unMineable"'));
    assert.ok(cards.includes('data-pool="Umbrel Solo"'));
    assert.ok(cards.includes('data-pool="LetsMine Solo"'));
    assert.ok(!cards.includes('data-pool="Braiins"'));
    assert.ok(cards.includes('POOL · payout set in account'));
    assert.ok(cards.includes('Best / network'));           // solo cards get odds
    assert.equal((cards.match(/Best \/ network/g) || []).length, 2);  // not for unMineable
    assert.equal(node('dgbCard').hidden, true);
    assert.equal(node('.braiins-panel').hidden, false);
    assert.equal(node('braiinsHash').textContent, '17.20 TH');
    assert.ok(node('braiinsWorkerList').innerHTML.includes('NOctaxe'));
});

test('assigned but offline pool still shows at 0% with 0 of N working', () => {
    const {node, render} = dashboard();
    const data = live();
    data.pools.push(pool('BCH SoloPool', 'solo', 0, 2, 0));
    render(data);
    assert.ok(node('allocationLegend').innerHTML.includes('BCH SoloPool 0.0%'));
    assert.ok(node('poolCards').innerHTML.includes('● 0 OF 2 MINERS WORKING'));
});

test('DGB uses its fixed card so the recovery switch survives re-renders', () => {
    const {node, render} = dashboard();
    const data = live();
    data.pools.push(pool('DGB SHA-256d', 'solo', 4, 2, 1, {coin: 'DGB'}));
    render(data);
    assert.equal(node('dgbCard').hidden, false);
    assert.equal(node('dgbSoloMiners').textContent, '● 1 OF 2 MINERS WORKING');
    assert.equal(node('dgbSoloHash').textContent, '4.00 TH');
    assert.ok(!node('poolCards').innerHTML.includes('data-pool="DGB SHA-256d"'));
});

test('no pools: grid and Braiins panel hide, nothing breaks', () => {
    const {node, render} = dashboard();
    render({updated: 'now', pools: [], braiins_workers: []});
    assert.equal(node('.solo-grid').hidden, true);
    assert.equal(node('.braiins-panel').hidden, true);
    assert.equal(node('allocationBar').innerHTML, '');
    assert.equal(node('braiinsWorkerList').innerHTML, 'Braiins API unavailable or no workers');
});

test('pool names are escaped and fallback is flagged', () => {
    const {node, render} = dashboard();
    render({updated: 'now', pools: [pool('<img src=x>:3333', 'unknown', 1, 1, 1, {fallback_count: 1})]});
    const cards = node('poolCards').innerHTML;
    assert.ok(!cards.includes('<img'));
    assert.ok(cards.includes('FALLBACK 1'));
});
