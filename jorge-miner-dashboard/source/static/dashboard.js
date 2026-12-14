let latestMiners = [];
let latestThermalCounts = {};
let latestPerformance = {};

const MINER_DISPLAY_ORDER = [
    'BitaxeBTC',
    'BitaxeBCH',
    'Bitaxe001',
    'Bitaxe002',
    'Bitaxe003',
    'Bitaxe004',
    'NQaxe',
    'NOctaxe'
];

const minerOrderIndex = new Map(
    MINER_DISPLAY_ORDER.map((name, index) => [name, index])
);

function sortMiners(miners) {
    return [...miners].sort((a, b) => {
        const aIndex = minerOrderIndex.get(a.name) ?? MINER_DISPLAY_ORDER.length;
        const bIndex = minerOrderIndex.get(b.name) ?? MINER_DISPLAY_ORDER.length;
        return aIndex - bIndex || a.name.localeCompare(b.name);
    });
}

function el(id) {
    return document.getElementById(id);
}

function setText(id, value) {
    const node = el(id);
    if (node) node.textContent = value;
}

function escapeHtml(value) {
    return String(value)
        .replaceAll('&', '&amp;')
        .replaceAll('<', '&lt;')
        .replaceAll('>', '&gt;')
        .replaceAll('"', '&quot;')
        .replaceAll("'", '&#039;');
}

function onlineColorClass(online, total) {
    if (online === total) return 'green-text';
    if (online === 0) return 'red-text';
    return 'yellow-text';
}

function numeric(value) {
    const result = Number(value);
    return value === null || value === undefined || !Number.isFinite(result) ? null : result;
}

function metricValue(value, decimals = 1, suffix = '') {
    const result = numeric(value);
    return result === null ? '—' : `${result.toFixed(decimals)}${suffix}`;
}

function alertsColorClass(alerts) {
    if (alerts >= 5) return 'red-text';
    if (alerts >= 3) return 'orange-text';
    if (alerts > 0) return 'yellow-text';
    return 'green-text';
}

function healthColorClass(health) {
    if (health < 70) return 'red-text';
    if (health < 85) return 'orange-text';
    if (health < 95) return 'yellow-text';
    return 'green-text';
}

function fmtRun(seconds) {
    seconds = Math.max(0, Math.floor(seconds || 0));
    const days = Math.floor(seconds / 86400);
    const hours = Math.floor((seconds % 86400) / 3600);
    const minutes = Math.floor((seconds % 3600) / 60);
    if (days) return `${days}d ${hours}h`;
    if (hours) return `${hours}h ${minutes}m`;
    return `${minutes}m`;
}

function formatOddsDen(value) {
    if (!value || value <= 0 || !Number.isFinite(value)) return 'pending';
    return `1 in ${Math.round(value).toLocaleString()}`;
}

function formatDifficulty(value) {
    value = Number(value || 0);
    if (value >= 1e15) return `${(value / 1e15).toFixed(2)}P`;
    if (value >= 1e12) return `${(value / 1e12).toFixed(2)}T`;
    if (value >= 1e9) return `${(value / 1e9).toFixed(2)}G`;
    if (value >= 1e6) return `${(value / 1e6).toFixed(2)}M`;
    if (value >= 1e3) return `${(value / 1e3).toFixed(2)}K`;
    return value ? value.toFixed(0) : '--';
}

function btc(value) {
    return `${Number(value || 0).toFixed(8)} BTC`;
}

function compactBtc(value) {
    return Number(value || 0).toFixed(8);
}

function difficultyPct(best, network) {
    if (!best || !network) return '--';
    const value = (best / network) * 100;
    if (value < 0.0001) return `${value.toExponential(2)}%`;
    return `${value.toFixed(4)}%`;
}

function renderMinerDashboard(data) {
    const miners = sortMiners(data.miners || []);
    const grid = el('minerGrid');
    grid.innerHTML = `<div class="live-fleet-head" aria-hidden="true">
        <span>State</span><span>Miner</span><span>TH/s</span><span>ASIC</span><span>VR</span><span>MHz</span><span>Thermal</span>
    </div>`;
    let totalTH = 0;

    miners.forEach(miner => {
        totalTH += numeric(miner.th) || 0;
        const offsite = miner.location_scope === 'OFF-SITE';
        const remoteTelemetry = miner.telemetry_source === 'BRAIINS';
        const management = miner.management || (offsite ? 'UNMANAGED' : 'MANAGED');
        const office = miner.office || null;
        const unmanaged = management === 'UNMANAGED' && !office;
        const thermalStatus = office ? office.thermal_status
            : (unmanaged ? 'UNMANAGED' : (miner.thermal_status || miner.status || '—'));
        const hash = metricValue(miner.th, 2);
        const perf = latestPerformance[miner.name] || {};
        const trend = trendClass(numeric(miner.th), numeric(perf.th_60m));
        const avg24 = numeric(perf.th_24h);
        const inactive = !miner.online;
        const secondary = office ? office.note : (offsite
            ? (inactive ? 'Remote · inactive' : 'Remote · active')
            : '');
        const asic = office
            ? `<span class="${office.stale ? 'is-stale' : ''}">${metricValue(office.asic_temp, 1, '°')}</span>`
            : (remoteTelemetry ? '—' : metricValue(miner.temp, 1, '°'));
        const row = document.createElement('div');
        row.className = `live-fleet-row ${offsite ? 'is-offsite' : 'is-local'} ${inactive ? 'is-inactive' : ''} ${unmanaged ? 'is-unmanaged' : ''} ${office ? 'is-office-pi' : ''}`;
        row.innerHTML = `
            <div class="fleet-state"><span class="state-dot ${inactive ? 'is-offline' : 'is-online'}" title="${inactive ? 'Inactive' : 'Active'}">●</span></div>
            <div class="fleet-miner">${escapeHtml(miner.name)}${secondary ? `<small>${escapeHtml(secondary)}</small>` : ''}</div>
            <div class="fleet-hash"><b class="${office && office.th_stale ? 'is-stale' : trend}">${hash}</b><small> TH/s</small>${avg24 !== null ? `<small class="fleet-avg">24h ${avg24.toFixed(2)}</small>` : ''}</div>
            <div class="fleet-asic">${asic}</div>
            <div class="fleet-vr">${office
                ? `<span class="${office.stale ? 'is-stale' : ''}">${metricValue(office.vr_temp, 1, '°')}</span>`
                : (remoteTelemetry || miner.vr_temp === -1 ? '—' : metricValue(miner.vr_temp, 1, '°'))}</div>
            <div class="fleet-mhz">${office
                ? `<span class="${office.stale ? 'is-stale' : ''}">${metricValue(office.freq, 0)}</span>`
                : (remoteTelemetry ? '—' : metricValue(miner.freq, 0))}</div>
            <div class="fleet-thermal ${escapeHtml(thermalStatus.replaceAll(' ', '-'))}">${escapeHtml(thermalStatus)}</div>`;
        grid.appendChild(row);
    });

    const health = Number.isFinite(data.health) ? data.health : null;
    const alerts = Number.isFinite(data.alert_count) ? data.alert_count : null;
    const summary = data.fleet_summary || {};
    const active = Number.isFinite(summary.active) ? summary.active : 0;
    const total = Number.isFinite(summary.total) ? summary.total : miners.length;
    setText('updated', `Updated: ${data.updated}`);
    setText('mobileTotal', `${totalTH.toFixed(2)} TH`);
    el('mobileSummary').innerHTML =
        `<span class="${onlineColorClass(active, total)}">Active ${active}/${total}</span>` +
        ` | <span class="${health === null ? '' : healthColorClass(health)}">Health ${health === null ? '--' : health + '%'}</span>` +
        ` | <span class="${alerts === null ? '' : alertsColorClass(alerts)}">Alerts ${alerts === null ? '--' : alerts}</span>`;
    setText('fleetBreakdown',
        `Local ${summary.local_online ?? 0}/${summary.local_total ?? 0} online · ` +
        `Off-site ${summary.offsite_mining ?? 0}/${summary.offsite_total ?? 0} mining`);

    renderHealth(data, miners);
}

function trendClass(now, avg60) {
    if (!(avg60 > 0) || now === null) return '';
    const ratio = now / avg60;
    return ratio >= 0.98 ? 'perf-good' : ratio >= 0.94 ? 'perf-warn' : 'perf-low';
}

function statusDot(ok) {
    return `<span style="color:${ok ? '#4ade80' : '#ef4444'}">●</span>`;
}

function renderHealth(data, miners) {
    const health = Number.isFinite(data.health) ? data.health : null;
    const total = el('healthTotal');
    total.textContent = health === null ? '--' : `${health}%`;
    total.className = `mobile-total ${health === null ? '' : healthColorClass(health)}`;
    setText('healthUpdated', `Updated: ${data.updated}`);
    const system = data.system_status || {};
    el('thermalMgmtStatus').innerHTML = `Thermal Management <span style="color:${system.thermal_management ? '#4ade80' : '#ef4444'}">●</span> ${system.thermal_management ? 'Online' : 'Offline'}`;
    el('minerLoggingStatus').innerHTML = `Miner Logging <span style="color:${system.miner_logging ? '#4ade80' : '#ef4444'}">●</span> ${system.miner_logging ? 'Online' : 'Offline'}`;
    const officeRows = miners.filter(miner => miner.office);
    const officeFresh = officeRows.some(miner => !miner.office.stale);
    el('officeFeedStatus').innerHTML = officeRows.length
        ? `Office Pi ${statusDot(officeFresh)} ${officeFresh ? 'Fresh' : 'Stale · using Braiins'}`
        : 'Office Pi <span class="muted">not used</span>';
    const counts = {STABLE: 0, HOLDING: 0, COOLING: 0, 'MAX COOLING': 0, ...latestThermalCounts};
    el('thermalStrip').innerHTML =
        `<span class="stable">Stable ${counts.STABLE}</span>` +
        `<span class="holding">Holding ${counts.HOLDING}</span>` +
        `<span class="cooling">Cooling ${counts.COOLING}</span>` +
        `<span class="maxcool">Max ${counts['MAX COOLING']}</span>`;
}

const POOL_COLORS = {
    'Umbrel Solo': '#f59e0b', 'LetsMine Solo': '#fb923c', 'CKPool Solo': '#fbbf24',
    'Public Pool': '#facc15', 'NerdMiners Solo': '#fde047', 'BCH SoloPool': '#22c55e',
    'DGB SHA-256d': '#38bdf8', 'DGB SoloPool': '#38bdf8', 'Braiins': '#7c3aed', 'unMineable': '#ec4899',
};
const EXTRA_POOL_COLORS = ['#2dd4bf', '#f472b6', '#a3e635', '#94a3b8'];

function poolColor(name, index) {
    return POOL_COLORS[name] || EXTRA_POOL_COLORS[index % EXTRA_POOL_COLORS.length];
}

function poolKindLabel(pool) {
    if (pool.kind === 'solo') return `${pool.coin || ''} SOLO`.trim();
    if (pool.kind === 'pool') return pool.coin ? `${pool.coin} POOL` : 'POOL · payout set in account';
    return pool.coin ? `${pool.coin} · unrecognized pool` : 'Unrecognized pool';
}

function workingText(active, assigned) {
    const allWorking = assigned > 0 && active === assigned;
    const count = allWorking ? `${active}` : `${active} OF ${assigned}`;
    return `● ${count} ${assigned === 1 ? 'MINER' : 'MINERS'} WORKING`;
}

function workingClass(active, assigned) {
    return `solo-working ${active === 0 ? 'red-text' : onlineColorClass(active, assigned)}`;
}

function poolCard(pool, color) {
    const miners = (pool.assigned_miners || []).map(m =>
        `<span class="${m.active ? 'is-active' : 'is-idle'}">${escapeHtml(m.name)}</span>`).join(' · ');
    const fallback = pool.fallback_count ? `<em class="pool-fallback">FALLBACK ${pool.fallback_count}</em>` : '';
    const servers = (pool.servers || []).join(', ');
    let body = '';
    if (pool.kind === 'solo') {
        const odds = pool.odds || {};
        const hasDiff = Number(odds.difficulty) > 0;
        body = `
            <div class="diff-focus">
                <div><small>SESSION BEST</small><b>${pool.session_best > 0 ? formatDifficulty(pool.session_best) : '—'}</b></div>
                <div><small>HISTORIC BEST</small><b>${pool.historic_best > 0 ? formatDifficulty(pool.historic_best) : '—'}</b></div>
            </div>
            <div class="solo-stats">
                <span>Network <b>${hasDiff ? formatDifficulty(odds.difficulty) : '—'}</b></span>
                <span>Best / network <b>${hasDiff && pool.historic_best > 0 ? difficultyPct(pool.historic_best, odds.difficulty) : '—'}</b></span>
                <span>Day <b>${odds.day_den > 0 ? formatOddsDen(odds.day_den) : '—'}</b></span>
                <span>Month <b>${odds.month_den > 0 ? formatOddsDen(odds.month_den) : '—'}</b></span>
            </div>`;
    }
    return `
        <div class="solo-card pool-card ${pool.kind === 'solo' ? 'is-solo' : 'is-pool'}" style="--pool-color: ${color}" data-pool="${escapeHtml(pool.name)}">
            <div class="solo-head">
                <div><span class="status-dot"></span><b>${escapeHtml(pool.name)}</b>${fallback}
                    <small>${escapeHtml(poolKindLabel(pool))}${servers ? ' · ' + escapeHtml(servers) : ''}</small></div>
                <strong>${Number(pool.hashrate_th || 0).toFixed(2)} TH</strong>
            </div>
            <div class="${workingClass(pool.active_count || 0, pool.assigned_count || 0)}">${workingText(pool.active_count || 0, pool.assigned_count || 0)}</div>
            <div class="pool-miners">${miners}</div>
            ${body}
        </div>`;
}

function renderStrategy(data) {
    // Pools come from what each miner reports (see pool_detection.py), not manual labels.
    const pools = (data.pools || []).filter(pool => (pool.assigned_count || 0) > 0);
    const total = pools.reduce((sum, pool) => sum + Number(pool.hashrate_th || 0), 0);
    const pct = value => total ? (value / total) * 100 : 0;
    const colors = new Map(pools.map((pool, index) => [pool.name, poolColor(pool.name, index)]));

    setText('strategyUpdated', `Updated: ${data.updated}`);
    setText('strategyTotal', `${total.toFixed(2)} TH`);

    el('allocationBar').innerHTML = pools.map(pool =>
        `<div class="allocation-segment" title="${escapeHtml(pool.name)}" style="width:${pct(pool.hashrate_th)}%;background:${colors.get(pool.name)}"></div>`
    ).join('');
    el('allocationLegend').innerHTML = pools.map(pool =>
        `<span class="pool-label" style="color:${colors.get(pool.name)}">${escapeHtml(pool.name)} ${pct(pool.hashrate_th).toFixed(1)}%</span>`
    ).join('');

    const cards = pools.filter(pool => pool.name !== 'Braiins' && pool.name !== 'DGB SHA-256d');
    el('poolCards').innerHTML = cards.map(pool => poolCard(pool, colors.get(pool.name))).join('');

    // DGB keeps its fixed card because of the Automatic Recovery switch.
    const dgb = pools.find(pool => pool.name === 'DGB SHA-256d');
    el('dgbCard').hidden = !dgb;
    if (dgb) {
        const odds = dgb.odds || {};
        setText('dgbSoloHash', `${Number(dgb.hashrate_th || 0).toFixed(2)} TH`);
        const status = el('dgbSoloMiners');
        status.className = workingClass(dgb.active_count || 0, dgb.assigned_count || 0);
        status.textContent = workingText(dgb.active_count || 0, dgb.assigned_count || 0);
        setText('dgbSessionBest', dgb.session_best > 0 ? formatDifficulty(dgb.session_best) : '—');
        setText('dgbHistoricBest', dgb.historic_best > 0 ? formatDifficulty(dgb.historic_best) : '—');
        setText('dgbNetworkDiff', odds.difficulty > 0 ? formatDifficulty(odds.difficulty) : '—');
        setText('dgbBestPct', dgb.historic_best > 0 && odds.difficulty > 0 ? difficultyPct(dgb.historic_best, odds.difficulty) : '—');
        setText('dgbSoloDay', odds.day_den > 0 ? formatOddsDen(odds.day_den) : '—');
        setText('dgbSoloMonth', odds.month_den > 0 ? formatOddsDen(odds.month_den) : '—');
    }
    document.querySelector('.solo-grid').hidden = !cards.length && !dgb;

    const braiinsPool = pools.find(pool => pool.name === 'Braiins');
    const braiins = data.braiins || {};
    // Fleet workers show device-reported TH; pool-only workers keep the pool's 5m value.
    const workerTH = worker => Number(worker.th_device ?? worker.hash_rate_5m_th ?? 0);
    const workers = (data.braiins_workers || []).filter(
        worker => workerTH(worker) > 0 || worker.hash_rate_5m_th > 0 || worker.hash_rate_60m_th > 0
    ).sort((a, b) => workerTH(b) - workerTH(a));
    document.querySelector('.braiins-panel').hidden = !braiinsPool && !workers.length;
    setText('braiinsHash', `${Number(braiinsPool?.hashrate_th || 0).toFixed(2)} TH`);
    setText('braiins60m', `${Number(braiins.hash_rate_60m_th || 0).toFixed(2)} TH`);
    const maxWorkerTH = Math.max(...workers.map(workerTH), 1);
    el('braiinsWorkerList').innerHTML = workers.length ? workers.map(worker => `
        <div class="braiins-worker">
            <span>${escapeHtml(worker.name)}</span>
            <div><i style="width:${Math.max(3, (workerTH(worker) / maxWorkerTH) * 100)}%"></i></div>
            <b>${workerTH(worker).toFixed(2)} TH</b>
            <small>${escapeHtml(worker.scope)} · ${escapeHtml(String(worker.state || 'unknown').toUpperCase())}</small>
        </div>`).join('') : 'Braiins API unavailable or no workers';
}

function fmt(value, decimals, suffix) {
    if (value === null || value === undefined) return '—';
    return value.toFixed(decimals) + suffix;
}

async function loadPerformance() {
    const response = await fetch('/api/performance');
    if (!response.ok) throw new Error(`Performance API returned ${response.status}`);
    const data = await response.json();
    latestPerformance = Object.fromEntries((data.performance || []).map(perf => [perf.name, perf]));
    return data;
}

function renderPerformance(data) {
    const rows = el('perfRows');
    rows.innerHTML = '';
    const nowMap = Object.fromEntries(latestMiners.map(miner => [miner.name, miner]));
    sortMiners(data.performance || []).forEach(perf => {
        const now = nowMap[perf.name] || {};
        const office = now.office || null;
        const nowTH = numeric(perf.th_now) ?? numeric(now.th);
        const row = document.createElement('tr');
        row.innerHTML = `
            <td>${escapeHtml(perf.name)}</td>
            <td class="${trendClass(nowTH, numeric(perf.th_60m))}"><b class="${office && office.th_stale ? 'is-stale' : ''}">${metricValue(nowTH, 2)}</b></td>
            <td>${fmt(perf.th_60m, 2, '')}</td><td>${fmt(perf.th_12h, 2, '')}</td>
            <td>${fmt(perf.th_24h, 2, '')}</td>`;
        rows.appendChild(row);
    });
    setText('perfUpdated', `TH/s · ${data.updated}`);
}

const EVENT_CLASS = {STABLE: 'stable', COOLING: 'cooling', 'MAX COOLING': 'maxcool', OFFLINE: 'offline', RECOVERED: 'stable'};

async function loadEvents() {
    const list = el('eventsList');
    try {
        const response = await fetch('/api/events?limit=10', {cache: 'no-store'});
        if (!response.ok) throw new Error();
        const events = (await response.json()).events || [];
        list.innerHTML = events.length ? events.map(event => `
            <div class="event-row">
                <span class="event-time">${escapeHtml(event.time)}</span>
                <b class="event-miner">${escapeHtml(event.miner)}</b>
                <span class="event-state ${EVENT_CLASS[event.state] || ''}">${escapeHtml(event.state)}</span>
                <span class="event-message">${escapeHtml(event.message)}</span>
            </div>`).join('') : '<div class="muted">No thermal events in the recent log.</div>';
    } catch (error) {
        list.textContent = 'Events unavailable';
    }
}

async function resetAllRunsLogs() {
    if (!confirm('Clear the 7-day performance history, mining run counters, and all 7 days of the miner log? Miner settings, thermal settings, Discord config, and live current odds will not be changed.')) return;
    const response = await fetch('/reset_all_runs_logs', {method: 'POST'});
    if (!response.ok) {
        alert('Could not clear history and thermal log.');
        return;
    }
    location.reload();
}

async function loadDiscordStatus() {
    const status = el('discordStatus');
    const button = el('discordWebhookButton');
    if (!status) return;
    try {
        const response = await fetch('/api/discord/status', {cache: 'no-store'});
        const data = await response.json();
        const last = data.last;
        let text = !data.configured ? 'Discord alerts: not set up'
            : !data.enabled ? 'Discord alerts: turned off'
            : 'Discord alerts: on';
        if (data.configured && last) {
            const when = new Date(last.at * 1000).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'});
            text += last.ok ? ` · last sent ${when}` : ` · last send FAILED ${when}`;
        }
        status.textContent = text;
        status.className = `discord-status ${!data.configured || (last && !last.ok) ? 'yellow-text' : ''}`;
        if (button) button.textContent = data.configured ? 'Change Webhook' : 'Set Webhook';
    } catch (error) {
        status.textContent = 'Discord alerts --';
    }
}

async function setDiscordWebhook() {
    const url = prompt('Paste the Discord webhook URL (Server Settings → Integrations → Webhooks → Copy Webhook URL).\nLeave empty and press OK to remove it.');
    if (url === null) return;
    const status = el('discordTestStatus');
    try {
        const response = await fetch('/api/discord/webhook', {
            method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({url: url.trim()}),
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok || !data.ok) throw new Error(data.error || 'Could not save the webhook');
        if (status) status.textContent = data.configured ? 'Saved. Press Send Discord Test.' : 'Webhook removed';
    } catch (error) {
        alert(error.message);
    }
    loadDiscordStatus();
}

async function sendDiscordTest() {
    const button = el('discordTestButton');
    const status = el('discordTestStatus');
    if (button) button.disabled = true;
    if (status) status.textContent = 'Sending...';

    try {
        const response = await fetch('/api/discord/test', {method: 'POST'});
        const data = await response.json().catch(() => ({}));
        if (!response.ok || !data.ok) {
            throw new Error(data.error || 'Discord test failed');
        }
        if (status) status.textContent = 'Sent';
    } catch (error) {
        if (status) status.textContent = `Failed: ${error.message}`;
    } finally {
        loadDiscordStatus();
        if (button) button.disabled = false;
        setTimeout(() => {
            if (status) status.textContent = '';
        }, 5000);
    }
}

async function loadDgbRecoverySetting() {
    const control = el('dgbRecoveryEnabled');
    try {
        const response = await fetch('/api/dgb-recovery', {cache: 'no-store'});
        if (!response.ok) throw new Error('Setting unavailable');
        const data = await response.json();
        if (typeof data.enabled !== 'boolean') throw new Error('Invalid setting');
        control.checked = data.enabled === true;
        control.indeterminate = false;
        control.disabled = false;
        setText('dgbRecoveryState', control.checked ? 'Enabled' : 'Disabled');
        return true;
    } catch (error) {
        control.indeterminate = true;
        control.disabled = true;
        setText('dgbRecoveryState', 'Unknown');
        return false;
    }
}

el('dgbRecoveryEnabled').addEventListener('change', async event => {
    const control = event.currentTarget;
    const enabled = control.checked;
    control.disabled = true;
    try {
        const response = await fetch('/api/dgb-recovery', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({enabled}),
        });
        if (!response.ok) throw new Error('Could not save setting');
        const data = await response.json();
        if (typeof data.enabled !== 'boolean') throw new Error('Invalid setting');
        control.checked = data.enabled;
        control.indeterminate = false;
        setText('dgbRecoveryState', data.enabled ? 'Enabled' : 'Disabled');
    } catch (error) {
        await loadDgbRecoverySetting();
    } finally {
        if (!control.indeterminate) control.disabled = false;
    }
});

async function loadData() {
    const response = await fetch('/api/miners');
    if (!response.ok) throw new Error(`Dashboard API returned ${response.status}`);
    const data = await response.json();
    latestMiners = data.miners || [];
    latestThermalCounts = data.thermal_counts || {};
    const performance = await loadPerformance().catch(error => {
        console.error('Performance refresh failed:', error);
        return null;
    });
    renderMinerDashboard(data);
    renderStrategy(data);
    if (performance) renderPerformance(performance);
    scheduleLayoutFit();
}

const PAGE_HINTS = [
    'Swipe left for Health & Events',
    'Swipe right for Fleet · left for Mining',
    'Swipe right for Health & Events',
];

const swipe = el('swipeContainer');
function currentPage() {
    return Math.max(0, Math.min(2, Math.round(swipe.scrollLeft / Math.max(1, swipe.clientWidth))));
}

function updatePageNav() {
    const page = currentPage();
    for (let index = 0; index < 3; index++) {
        const dot = el(`dot${index + 1}`);
        dot.classList.toggle('active', page === index);
        dot.setAttribute('aria-current', page === index ? 'page' : 'false');
    }
    setText('pageHint', PAGE_HINTS[page]);
}

function goToPage(index) {
    swipe.scrollTo({left: index * swipe.clientWidth, behavior: 'smooth'});
}

// Desktop layout (1.2.43): fit the content to any window size or browser zoom.
// The Fleet page is scaled until it fills the screen height (bounded by the
// width), and the content uses ~94% of the width. Phones and narrow tablets
// keep their fixed layouts. The CSS side is the "Desktop" block in dashboard.css.
const DESKTOP_MIN_WIDTH = 1000;
const UI_ZOOM_MAX = 2.4;
const UI_ZOOM_STEP = 0.05;
const MINING_EXTRA_ZOOM = 1.25;
const NAV_BASE_HEIGHT = 52;  // --nav-height in dashboard.css, before zoom
const NAV_MARGIN = 14;       // space kept between the last row and the bar
const LAYOUT_VARS = ['--ui-zoom', '--content-px', '--content-gutter', '--mining-zoom', '--mining-content-px'];

function fleetNaturalHeight(page, zoom) {
    const kids = [...page.children].filter(kid => kid.getBoundingClientRect().height > 0);
    if (!kids.length) return 0;
    const top = Math.min(...kids.map(kid => kid.getBoundingClientRect().top));
    const bottom = Math.max(...kids.map(kid => kid.getBoundingClientRect().bottom));
    return (bottom - top) / zoom;
}

function fitDesktopLayout() {
    const root = document.documentElement.style;
    const width = window.innerWidth;
    const height = window.innerHeight;
    if (width < DESKTOP_MIN_WIDTH) {
        LAYOUT_VARS.forEach(name => root.removeProperty(name));
        return;
    }
    const content = Math.round(width * 0.94);
    const current = parseFloat(root.getPropertyValue('--ui-zoom')) || 1;
    const fleet = document.querySelector('.dashboard-page');
    const style = getComputedStyle(fleet);
    const natural = fleetNaturalHeight(fleet, current);
    let zoom = current;
    if (natural > 0) {
        // The bottom bar grows with the zoom too (CSS --nav-height), so solve
        // natural*z + NAV_BASE_HEIGHT*z <= height - top padding - NAV_MARGIN.
        const room = height - parseFloat(style.paddingTop) - NAV_MARGIN;
        const fit = Math.min(room / (natural + NAV_BASE_HEIGHT), width / 1100) * 0.98;
        const stepped = Math.floor(fit / UI_ZOOM_STEP) * UI_ZOOM_STEP;
        const target = Math.max(1, Math.min(UI_ZOOM_MAX, stepped));
        // Ignore changes smaller than one step so a refresh never makes it jitter.
        if (Math.abs(target - current) >= UI_ZOOM_STEP - 0.001) zoom = target;
    }
    const miningZoom = zoom * MINING_EXTRA_ZOOM;
    root.setProperty('--ui-zoom', zoom.toFixed(2));
    root.setProperty('--content-px', `${(content / zoom).toFixed(1)}px`);
    root.setProperty('--content-gutter', `${((width - content) / 2).toFixed(1)}px`);
    root.setProperty('--mining-zoom', miningZoom.toFixed(3));
    root.setProperty('--mining-content-px', `${(content / miningZoom).toFixed(1)}px`);
}

let layoutFrame = 0;
function scheduleLayoutFit() {
    cancelAnimationFrame(layoutFrame);
    layoutFrame = requestAnimationFrame(() => {
        fitDesktopLayout();
        // The height depends on how text wraps at the new scale: check once more.
        layoutFrame = requestAnimationFrame(fitDesktopLayout);
    });
}

swipe.addEventListener('scroll', updatePageNav, {passive: true});
window.addEventListener('resize', updatePageNav);
window.addEventListener('resize', scheduleLayoutFit);
scheduleLayoutFit();

async function loadLogDays() {
    const select = el('logDaySelect');
    const link = el('downloadLogLink');
    if (!select || !link) return;
    const updateLink = () => {
        link.href = select.value ? `/download-log?day=${encodeURIComponent(select.value)}` : '/download-log';
    };
    select.addEventListener('change', updateLink);
    try {
        const response = await fetch('/api/logs', { cache: 'no-store' });
        const data = await response.json();
        const days = (data.days || []).slice().reverse();
        days.forEach(day => {
            const option = document.createElement('option');
            option.value = day.date;
            option.textContent = `${day.date} · ${(day.bytes / 1048576).toFixed(1)} MB`;
            select.appendChild(option);
        });
    } catch (error) {
        console.error('Log list failed:', error);
    }
    updateLink();
}

loadData().catch(error => console.error('Dashboard refresh failed:', error));
loadDgbRecoverySetting();
loadLogDays();
loadDiscordStatus();
setInterval(loadDiscordStatus, 60000);
loadEvents();
setInterval(loadEvents, 30000);
setInterval(() => loadData().catch(error => console.error('Dashboard refresh failed:', error)), 10000);
