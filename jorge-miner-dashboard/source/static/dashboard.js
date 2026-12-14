// The page draws /api/view, built on the server by display_view.py. It makes
// no display decisions of its own: the terminal app (TUI) draws the same view,
// so both always show the same values. Only the actions (Discord, log
// download, DGB switch, Clear History) and the desktop layout live here.

function el(id) {
    return document.getElementById(id);
}

function setText(id, value) {
    const node = el(id);
    if (node) node.textContent = value;
}

function escapeHtml(value) {
    return String(value ?? '')
        .replaceAll('&', '&amp;')
        .replaceAll('<', '&lt;')
        .replaceAll('>', '&gt;')
        .replaceAll('"', '&quot;')
        .replaceAll("'", '&#039;');
}

// A view "tone" becomes a CSS class (.tone-good etc. in dashboard.css).
const TONES = ['good', 'warn', 'alert', 'bad', 'stale', 'muted', 'info'];
const LEGEND_DOTS = {good: 'green', warn: 'yellow', alert: 'orange', bad: 'red'};

function toneClass(tone) {
    return TONES.includes(tone) ? `tone-${tone}` : '';
}

function toned(cell, tag = 'span') {
    return `<${tag} class="${toneClass(cell.tone)}">${escapeHtml(cell.text)}</${tag}>`;
}

// ------------------------------------------------------------ page 1: Fleet

function fleetRow(row) {
    const classes = [
        'live-fleet-row', row.offsite ? 'is-offsite' : 'is-local', row.dim ? 'is-inactive' : '',
        row.unmanaged ? 'is-unmanaged' : '', row.office ? 'is-office-pi' : '',
    ].filter(Boolean).join(' ');
    return `
        <div class="${classes}" data-miner="${escapeHtml(row.name)}">
            <div class="fleet-state"><span class="state-dot ${toneClass(row.state_tone)}" title="${escapeHtml(row.state_label)}">●</span></div>
            <div class="fleet-miner">${escapeHtml(row.name)}${row.note ? `<small>${escapeHtml(row.note)}</small>` : ''}</div>
            <div class="fleet-hash">${toned(row.th, 'b')}<small> TH/s</small>${row.avg24 ? `<small class="fleet-avg">${escapeHtml(row.avg24)}</small>` : ''}</div>
            <div class="fleet-asic">${toned(row.asic)}</div>
            <div class="fleet-vr">${toned(row.vr)}</div>
            <div class="fleet-mhz">${toned(row.mhz)}</div>
            <div class="fleet-thermal ${toneClass(row.thermal.tone)}">${escapeHtml(row.thermal.text)}</div>
        </div>`;
}

function renderFleet(fleet) {
    setText('updated', fleet.updated);
    setText('mobileTotal', fleet.total);
    el('mobileSummary').innerHTML = fleet.summary.map(cell => toned(cell)).join(' | ');
    setText('fleetBreakdown', fleet.breakdown);
    const head = `<div class="live-fleet-head" aria-hidden="true">${fleet.columns.map(name => `<span>${escapeHtml(name)}</span>`).join('')}</div>`;
    el('minerGrid').innerHTML = head + fleet.rows.map(fleetRow).join('');
    el('fleetLegend').innerHTML = fleet.legend.map(item =>
        `<div class="legend-item"><div class="dot ${LEGEND_DOTS[item.tone] || ''}"></div><div>${escapeHtml(item.label)}</div></div>`).join('');
    setText('fleetNote', fleet.note);
}

// -------------------------------------------------- page 2: Health & Events

function serviceLine(service) {
    const state = service.ok === null || service.ok === undefined
        ? `<span class="muted">${escapeHtml(service.text)}</span>`
        : `<span class="${toneClass(service.ok ? 'good' : 'bad')}">●</span> ${escapeHtml(service.text)}`;
    return `<div>${escapeHtml(service.label)} ${state}</div>`;
}

function renderHealth(health) {
    const total = el('healthTotal');
    total.textContent = health.health.text;
    total.className = `mobile-total ${toneClass(health.health.tone)}`;
    setText('healthUpdated', health.updated);
    el('healthStatus').innerHTML = health.services.map(serviceLine).join('');
    el('thermalStrip').innerHTML = health.thermal_counts.map(cell => toned(cell)).join('');
    el('eventsList').innerHTML = health.events.length ? health.events.map(event => `
        <div class="event-row">
            <span class="event-time">${escapeHtml(event.time)}</span>
            <b class="event-miner">${escapeHtml(event.miner)}</b>
            <span class="event-state ${toneClass(event.state.tone)}">${escapeHtml(event.state.text)}</span>
            <span class="event-message">${escapeHtml(event.message)}</span>
        </div>`).join('') : `<div class="muted">${escapeHtml(health.events_empty)}</div>`;
    setText('perfUpdated', health.averages_updated);
    el('perfRows').innerHTML = health.averages.map(row => `
        <tr>
            <td>${escapeHtml(row.name)}</td>
            <td>${toned(row.now, 'b')}</td>
            <td>${escapeHtml(row.th_60m)}</td><td>${escapeHtml(row.th_12h)}</td><td>${escapeHtml(row.th_24h)}</td>
        </tr>`).join('');
}

// ---------------------------------------------------------- page 3: Mining

function soloStats(solo) {
    return `
        <div class="diff-focus">
            <div><small>SESSION BEST</small><b>${escapeHtml(solo.session_best)}</b></div>
            <div><small>HISTORIC BEST</small><b>${escapeHtml(solo.historic_best)}</b></div>
        </div>
        <div class="solo-stats">
            <span>Network <b>${escapeHtml(solo.network)}</b></span>
            <span>Best / network <b>${escapeHtml(solo.best_pct)}</b></span>
            <span>Day <b>${escapeHtml(solo.day)}</b></span>
            <span>Month <b>${escapeHtml(solo.month)}</b></span>
        </div>`;
}

function poolCard(card) {
    const miners = card.miners.map(miner =>
        `<span class="${miner.active ? 'is-active' : 'is-idle'}">${escapeHtml(miner.name)}</span>`).join(' · ');
    return `
        <div class="solo-card pool-card is-${card.kind === 'solo' ? 'solo' : 'pool'}" style="--pool-color: ${escapeHtml(card.color)}" data-pool="${escapeHtml(card.name)}">
            <div class="solo-head">
                <div><span class="status-dot"></span><b>${escapeHtml(card.name)}</b>${card.fallback ? `<em class="pool-fallback">${escapeHtml(card.fallback)}</em>` : ''}
                    <small>${escapeHtml(card.subtitle)}</small></div>
                <strong>${escapeHtml(card.hashrate)}</strong>
            </div>
            <div class="solo-working ${toneClass(card.working.tone)}">${escapeHtml(card.working.text)}</div>
            <div class="pool-miners">${miners}</div>
            ${card.solo ? soloStats(card.solo) : ''}
        </div>`;
}

function renderMining(mining) {
    setText('strategyUpdated', mining.updated);
    setText('strategyTotal', mining.total);
    el('allocationBar').innerHTML = mining.allocation.map(item =>
        `<div class="allocation-segment" title="${escapeHtml(item.name)}" style="width:${item.pct}%;background:${escapeHtml(item.color)}"></div>`).join('');
    el('allocationLegend').innerHTML = mining.allocation.map(item =>
        `<span class="pool-label" style="color:${escapeHtml(item.color)}">${escapeHtml(item.label)}</span>`).join('');
    el('poolCards').innerHTML = mining.cards.map(poolCard).join('');

    // DGB keeps its fixed card because of the Automatic Recovery switch.
    const dgb = mining.dgb;
    el('dgbCard').hidden = !dgb;
    if (dgb) {
        setText('dgbSoloHash', dgb.hashrate);
        const status = el('dgbSoloMiners');
        status.className = `solo-working ${toneClass(dgb.working.tone)}`;
        status.textContent = dgb.working.text;
        setText('dgbSessionBest', dgb.session_best);
        setText('dgbHistoricBest', dgb.historic_best);
        setText('dgbNetworkDiff', dgb.network);
        setText('dgbBestPct', dgb.best_pct);
        setText('dgbSoloDay', dgb.day);
        setText('dgbSoloMonth', dgb.month);
    }
    document.querySelector('.solo-grid').hidden = !mining.show_solo_grid;

    const braiins = mining.braiins;
    document.querySelector('.braiins-panel').hidden = !braiins.visible;
    setText('braiinsHash', braiins.hashrate);
    setText('braiins60m', braiins.pool_60m);
    el('braiinsWorkerList').innerHTML = braiins.workers.length ? braiins.workers.map(worker => `
        <div class="braiins-worker">
            <span>${escapeHtml(worker.name)}</span>
            <div><i style="width:${worker.bar_pct}%"></i></div>
            <b>${escapeHtml(worker.hashrate)}</b>
            <small>${escapeHtml(worker.detail)}</small>
        </div>`).join('') : escapeHtml(braiins.empty);
}

function renderView(view) {
    renderFleet(view.fleet);
    renderHealth(view.health);
    renderMining(view.mining);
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
    const response = await fetch('/api/view', {cache: 'no-store'});
    if (!response.ok) throw new Error(`Dashboard API returned ${response.status}`);
    renderView(await response.json());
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
setInterval(() => loadData().catch(error => console.error('Dashboard refresh failed:', error)), 10000);
