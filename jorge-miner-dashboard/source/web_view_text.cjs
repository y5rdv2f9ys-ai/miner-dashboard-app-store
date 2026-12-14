// Draw a display view with the web page's own code (static/dashboard.js) and
// print what each part shows, as JSON: the text and tone of every cell.
// Used by test_view_parity.py (web vs TUI) and test_web_view.cjs.
//   node web_view_text.cjs <view.json>
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function webPage() {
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
    // Everything before the swipe/navigation code: the drawing functions only.
    vm.runInContext(script.split("const swipe = el('swipeContainer');")[0], context);
    return {node, context};
}

const ENTITIES = {'&amp;': '&', '&lt;': '<', '&gt;': '>', '&quot;': '"', '&#039;': "'"};

function plain(html) {
    return String(html)
        .replace(/<[^>]*>/g, ' ')
        .replace(/&(amp|lt|gt|quot|#039);/g, entity => ENTITIES[entity])
        .replace(/\s+/g, ' ')
        .trim();
}

function tone(html) {
    const match = /tone-(good|warn|alert|bad|stale|muted|info)/.exec(html);
    return match ? match[1] : '';
}

const cell = html => ({text: plain(html), tone: tone(html)});

// The fleet rows: one line per cell in fleetRow(); the dot carries the row state.
function fleetRows(html) {
    return html.split('class="live-fleet-row').slice(1).map(row => {
        const cells = {};
        for (const line of row.split('\n')) {
            const match = /<div class="fleet-(state|miner|hash|asic|vr|mhz|thermal)/.exec(line);
            if (match) cells[match[1]] = match[1] === 'hash'
                ? {text: plain(line), tone: tone(line.split('<small')[0])}
                : cell(line);
        }
        return cells;
    });
}

function tableRows(html) {
    return html.split('<tr>').slice(1).map(row => row.split('<td').slice(1).map(td => cell('<td' + td)));
}

function draw(view) {
    const {node, context} = webPage();
    context.renderView(view);
    return {
        fleet: {
            title_total: node('mobileTotal').textContent,
            updated: node('updated').textContent,
            summary: plain(node('mobileSummary').innerHTML),
            summary_tones: node('mobileSummary').innerHTML.split(' | ').map(tone),
            breakdown: node('fleetBreakdown').textContent,
            head: plain(node('minerGrid').innerHTML.split('</div>')[0]),
            rows: fleetRows(node('minerGrid').innerHTML),
            legend: plain(node('fleetLegend').innerHTML),
            note: node('fleetNote').textContent,
        },
        health: {
            total: {text: node('healthTotal').textContent, tone: tone(node('healthTotal').className)},
            updated: node('healthUpdated').textContent,
            services: plain(node('healthStatus').innerHTML),
            counts: node('thermalStrip').innerHTML.split('</span>').filter(Boolean).map(cell),
            events: node('eventsList').innerHTML.split('class="event-row"').slice(1).map(row =>
                row.split('\n').filter(line => line.includes('class="event-')).map(cell)),
            events_text: plain(node('eventsList').innerHTML),
            averages_updated: node('perfUpdated').textContent,
            averages: tableRows(node('perfRows').innerHTML),
        },
        mining: {
            total: node('strategyTotal').textContent,
            updated: node('strategyUpdated').textContent,
            allocation_legend: plain(node('allocationLegend').innerHTML),
            allocation_widths: [...node('allocationBar').innerHTML.matchAll(/width:([\d.e+-]+)%/g)].map(m => Number(m[1])),
            cards: node('poolCards').innerHTML.split('<div class="solo-card').slice(1).map(card => plain('<div class="solo-card' + card)),
            cards_html: node('poolCards').innerHTML,
            dgb_hidden: node('dgbCard').hidden,
            dgb_text: [node('dgbSoloHash'), node('dgbSoloMiners'), node('dgbSessionBest'), node('dgbHistoricBest'),
                node('dgbNetworkDiff'), node('dgbBestPct'), node('dgbSoloDay'), node('dgbSoloMonth')]
                .map(item => item.textContent).join(' '),
            solo_grid_hidden: node('.solo-grid').hidden,
            braiins_hidden: node('.braiins-panel').hidden,
            braiins: plain([node('braiinsHash').textContent, node('braiins60m').textContent,
                node('braiinsWorkerList').innerHTML].join(' ')),
        },
    };
}

module.exports = {draw, plain, webPage};

if (require.main === module) {
    const view = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
    process.stdout.write(JSON.stringify(draw(view)));
}
