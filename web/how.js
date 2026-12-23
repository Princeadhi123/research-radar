// "How it runs": one week in a picture, the five steps, how a claim is tested, and the machine behind it.
import { h, s, chart, fmt, hover } from './charts.js';
import { machine, model, onWidth, parts } from './machine.js';

const STOP = {  // icons for the five steps, drawn with the same pen as the verdicts
  discover: 'M4 10.500a6.500 6.500 0 1 0 13 0a6.500 6.500 0 1 0-13 0M15.500 15.500L21 21',
  analyse: 'M12 6.500C10 5 7 4.500 3.500 5v13.500c3.500-.5 6.500 0 8.500 1.500c2-1.500 5-2 8.500-1.500V5C17 4.500 14 5 12 6.500zM12 6.500V20',
  build: 'M4 8l8-4.500L20 8v8.500L12 21l-8-4.500zM4 8l8 4.500L20 8M12 12.500V21',
  gaps: 'M2.500 8.200H8v7.600H2.500zM16 8.200h5.500v7.600H16zM10.800 8.200h.1M13.200 8.200h.1M10.800 15.800h.1M13.200 15.800h.1',
  pilot: 'M9 3.500h6M10.200 3.500v6L5 18.300a1.700 1.700 0 0 0 1.500 2.700h11a1.700 1.700 0 0 0 1.500-2.700L13.800 9.500v-6M7.800 14.500h8.400',
};
const steps = (sources, reads, codes) => [
  ['discover', 'Find', [`Asks ${sources} sources for new papers. Then the AI reads:`, ['the title', 'of every paper'], ['the abstract', 'of the promising ones'], ['the full text', 'of the finalists']],
    reads, 'Titles are read twice, finalists compared five times.'],
  ['analyse', 'Read', ['Explains each picked paper in plain words, with charts.'], reads, 'Every number is looked up in the paper.'],
  ['build', 'Test', ['Writes a small program that tests the main claim.'], codes, 'Runs 4 times in a sealed box, or 9 times if the answers differ.'],
  ['gaps', 'Look for gaps', ['Finds questions the papers leave open, and plans a study for each.'], reads, 'Searches twice for studies that already have the answer.'],
  ['pilot', 'Try', ['Runs a small first version of each study and drafts the paper.'], codes === reads ? codes : `${codes}, draft by ${reads.replace('Claude ', '')}`, 'Same sealed box, same repeats.'],
];

const TEST = [
  ['Pick the claim', 'The AI reads the paper and takes the main thing it says.'],
  ['Set the rule first', 'The program states what counts as agreeing before it has any result.'],
  ['Run it in a sealed box', 'No internet, no access to files, and three minutes at most.'],
  ['Run it again', 'Four runs, each with another random start. If they disagree, five more.'],
  ['Count the runs', 'The result that more than half of the runs reach is published. If there is none, it says \u201cCould not tell\u201d.'],
];

const TROUBLE = [
  ['A source does not answer', 'The week goes on without it, and the week\u2019s page says which one is missing. Only arXiv is a must: without it, the search is tried again.'],
  ['A program does not work', 'The AI gets the error message and corrects the program. It has three tries.'],
  ['A job fails', 'It is tried up to four times. After that the other papers go on without it.'],
  ['The server restarts', 'Everything starts again by itself, and an unfinished job is taken up again.'],
];

/* ---------- one small square for every paper ---------- */
function field(week, total, finalists, picks) {
  const box = h('div', { class: 'field' });
  let seed = 7;
  const chance = () => (seed = seed * 16807 % 2147483647) / 2147483647;
  const order = Array.from({ length: Math.max(finalists, picks.length) }, () => chance()), jitter = order.map(() => [chance(), chance()]);
  return onWidth(box, W => {
    const small = W < 600, step = small ? 3 : 6, cols = Math.floor(W / step), rows = Math.ceil(total / cols), H = rows * step, big = small ? 5 : 8, r = small ? 8 : 12;
    const across = Math.max(1, Math.round(Math.sqrt(order.length * W / H))), down = Math.ceil(order.length / across);
    const cells = Array.from({ length: across * down }, (_, i) => i).sort((a, b) => (order[a] ?? 2) - (order[b] ?? 2)).slice(0, order.length);
    const at = i => { const c = cells[i], w = W / across, t = H / down; return [((c % across) + .15 + .7 * jitter[i][0]) * w, (Math.floor(c / across) + .18 + .64 * jitter[i][1]) * t]; };
    const dot = (x, y) => s('rect', { class: 'final', x: x - big / 2, y: y - big / 2, width: big, height: big });
    const ring = (x, y) => s('path', { class: 'ring', pathLength: 60, d: `M${x + r * .5},${y - r * 1.1}C${x - r * .5},${y - r * 1.35} ${x - r * 1.3},${y - r * .7} ${x - r * 1.2},${y + r * .1}C${x - r * 1.1},${y + r * 1.2} ${x + r},${y + r * 1.35} ${x + r * 1.2},${y + r * .1}C${x + r * 1.35},${y - r * .9} ${x},${y - r * 1.5} ${x - r * .8},${y - r * .85}` });
    box.replaceChildren(s('svg', { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: 'group', 'aria-label': `${fmt(total)} small squares, one for each paper. ${finalists} are marked as finalists and ${picks.length} are circled.` },
      s('defs', {}, s('pattern', { id: 'paper', width: step, height: step, patternUnits: 'userSpaceOnUse' }, s('rect', { class: 'one', width: step - (small ? 1 : 2), height: step - (small ? 1 : 2) }))),
      s('rect', { width: cols * step, height: (rows - 1) * step, fill: 'url(#paper)' }), s('rect', { y: (rows - 1) * step, width: (total - (rows - 1) * cols) * step, height: step, fill: 'url(#paper)' }),
      cells.map((_, i) => i).slice(picks.length).map(i => dot(...at(i))),
      picks.map((p, i) => { const [x, y] = at(i);
        return hover(s('a', { href: `#/${week}/paper/${p.arxiv_id}`, style: `--i:${i}` }, s('circle', { class: 'hit', cx: x, cy: y, r: r * 1.6 }), dot(x, y), ring(x, y)), `${p.field}, number ${p.place}\n${p.headline || p.title}`); })));
  });
}

/* ---------- the page ---------- */
export async function howPage({ load, show, verdict, pen, VERDICT, count }, newest) {
  const get = url => fetch(url).then(r => r.ok ? r.json() : null).catch(() => null);
  const [st, bench, w] = await Promise.all([get('api/status'), get('bench.json'), newest && load(`${newest}/week.json`)]);
  const picks = w ? w.streams.flatMap(x => x.papers.map(p => ({ ...p, field: x.name }))) : [];
  const papers = (await Promise.all(picks.map(p => load(`${newest}/papers/${p.arxiv_id}.json`).catch(() => null)))).filter(p => p?.build?.result);
  const names = [...new Map((w?.streams || []).flatMap(x => x.sources).map(x => [x.id, x.name.split(':')[0]])).values()];
  if (names.length < 4) names.splice(0, 9, 'arXiv', 'Crossref', 'OpenAlex', 'Europe PMC');
  const reads = model(st?.models?.reads) || 'One AI model', codes = model(st?.models?.codes) || (st?.models ? reads : 'A second AI model');
  const total = (w?.streams || []).reduce((n, x) => n + x.considered, 0), finalists = Math.max(picks.length, (w?.streams || []).reduce((n, x) => n + x.finalists, 0)), gaps = (w?.streams || []).reduce((n, x) => n + x.gaps.length, 0);
  const no = w && `Week ${w.week.slice(6)}`;

  const sum = state => Object.values(st?.jobs || {}).reduce((n, j) => n + (j[state] || 0), 0), busy = sum('running') + sum('queued');
  const live = st && h('p', { class: 'live' }, busy ? `Right now: ${count(sum('running'), 'job')} running, ${sum('queued')} waiting. ` : 'Right now: nothing to do. ',
    st.next_run && `The next week starts on ${new Date(st.next_run).toLocaleString('en-GB', { weekday: 'long', day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' })} your time. `,
    sum('blocked') > 0 && `${count(sum('blocked'), 'job')} cannot go on until something is set up. The command \u201cpython -m radar.cli status\u201d says what. `, sum('failed') > 0 && `${count(sum('failed'), 'job')} failed.`);

  /* one row of marks per run: the published result first */
  const runs = r => Object.entries(r.repeats || {}).sort((a, b) => (b[0] === r.verdict) - (a[0] === r.verdict) || b[1] - a[1]).flatMap(([v, n]) => Array(n).fill(VERDICT[v] ? v : 'none'));
  const marks = (list, label) => h('span', { class: 'row', role: 'img', 'aria-label': label }, list.map(v => h('i', { class: `v-${v}` }, pen(v))));
  const PART = { yes: 'supports', no: 'contradicts', unclear: 'inconclusive' };
  const agree = r => `${r.plain.parts.filter(x => x.agrees === 'yes').length} of ${r.plain.parts.length} agree`;
  const same = r => { const all = runs(r), n = all.filter(v => v === r.verdict).length; return all.length ? `${n} of ${all.length} runs` : 'Not repeated'; };
  const said = r => { const all = runs(r), n = all.filter(v => v === r.verdict).length; return !all.length ? 'Not repeated' : n === all.length ? `All ${n} said the same` : `${n} of ${all.length} said the same`; };
  const told = papers.filter(p => p.build.result.plain), size = p => JSON.stringify(p.build.result.plain.parts).length;
  const example = [...told].sort((a, b) => (b.build.result.verdict === 'partly') - (a.build.result.verdict === 'partly') || size(a) - size(b))[0], x = example?.build.result;
  const byHand = papers.some(p => !p.build.by.includes('('));

  show('How it runs', h('div', { class: 'wrap how' },
    h('header', {}, h('h1', {}, 'How it runs'), h('p', { class: 'lede' }, 'Every week this site finds the AI papers that just came out, picks the best, tests what they claim, and looks for questions worth a study. It does all of it by itself.'), live),

    total > 0 && h('section', {}, h('h2', {}, `${no}: ${fmt(total)} papers went in, ${picks.length} came out`),
      h('dl', { class: 'counts' },
        h('div', {}, h('dt', {}, h('i', { class: 'c-one' }), fmt(total)), h('dd', {}, `new papers from ${names.length} sources. Each small square is one.`)),
        h('div', {}, h('dt', {}, h('i', { class: 'c-final' }), finalists), h('dd', {}, 'finalists, compared with each other five times.')),
        h('div', {}, h('dt', {}, h('i', { class: 'c-pick' }), picks.length), h('dd', {}, `picked, ${w.streams.map(q => `${q.papers.length} for ${q.name}`).join(' and ')}. They leave ${gaps} open questions.`))),
      field(w.week, total, finalists, picks), h('p', { class: 'note' }, 'Point at a circle to see the paper, or click to open it. Where a square sits means nothing.')),

    h('section', {}, h('h2', {}, 'Five steps, one after the other'),
      h('ol', { class: 'route' }, steps(names.length, reads, codes).map(([k, name, does, who, check], i) => h('li', {}, h('span', { class: 'stop' }, s('svg', { viewBox: '0 0 24 24', 'aria-hidden': 'true' }, s('path', { d: STOP[k] }))),
        h('div', {}, h('h3', {}, `${i + 1}. ${name}`), h('p', {}, does[0]), does[1] && h('ol', { class: 'rounds' }, does.slice(1).map(([what, which]) => h('li', {}, h('b', {}, what), ` ${which}`))), h('dl', {}, h('dt', {}, 'Done by'), h('dd', {}, who), h('dt', {}, 'Check'), h('dd', {}, check))))))),

    h('section', {}, h('h2', {}, 'Step 3 up close: how a claim is tested'),
      h('p', { class: 'sub' }, 'The AI does not give its opinion of a paper. It writes a small program, and the numbers from that program decide.'),
      h('div', { class: x ? 'close' : '' }, h('ol', { class: 'steps' }, TEST.map(([t, d]) => h('li', {}, h('div', {}, h('strong', {}, t), d)))),
        x && h('div', { class: 'exam squared' }, h('p', { class: 'small' }, `An example from ${no.toLowerCase()}`), h('h3', {}, h('a', { href: `#/${newest}/paper/${example.arxiv_id}` }, example.headline)),
          h('ul', {}, x.plain.parts.map(q => h('li', {}, h('i', { class: `v-${PART[q.agrees]}` }, pen(PART[q.agrees])), h('div', {}, h('strong', {}, q.says), h('p', {}, `Our test: ${q.saw}`))))),
          h('div', { class: 'sumup' }, h('div', {}, h('p', { class: 'small' }, 'Every run'), marks(runs(x), same(x))), h('div', {}, h('p', { class: 'small' }, 'Published result'), verdict(x.verdict))))),

      papers.length > 0 && [h('h3', { class: 'gapup' }, `All ${papers.length} results of ${no.toLowerCase()}`),
        h('p', { class: 'note' }, 'These are runs of our own test program from step 3, not of the paper\u2019s experiment or of an AI model. It runs 4 times, or 9 if the answers differ, and the answer most runs give is the result. The last marks show why: each one is a claim from the paper, and whether our test agrees with it.'),
        h('table', { class: 'board' }, h('thead', {}, h('tr', {}, ['Paper', 'Runs of our test', 'Result', 'Claims from the paper', 'Test by'].map(t => h('th', {}, t)))),
          h('tbody', {}, papers.map(p => { const r = p.build.result; return h('tr', {}, h('td', {}, h('a', { href: `#/${newest}/paper/${p.arxiv_id}` }, p.headline || p.title), h('small', {}, p.stream_name)),
            h('td', { 'data-name': 'Runs' }, marks(runs(r), said(r)), h('small', {}, said(r))),
            h('td', { 'data-name': 'Result' }, verdict(r.verdict)), h('td', { 'data-name': 'Claims' }, r.plain ? [marks(r.plain.parts.map(q => PART[q.agrees]), agree(r)), h('small', {}, agree(r))] : ''), h('td', { 'data-name': 'Test by' }, model(p.build.by), !p.build.by.includes('(') && h('small', {}, 'handed in'))); }))),
        byHand && h('p', { class: 'note' }, '\u201cHanded in\u201d means that a person or a Claude session made the test outside the weekly run. It passes the same checks, but it ran on their own computer and not in the sealed box.')],

      h('div', { class: 'meaning' }, h('div', {}, h('h3', {}, 'What the marks mean'), h('dl', { class: 'marksof' }, ['supports', 'partly', 'contradicts', 'inconclusive'].map(v => h('div', {}, h('dt', {}, verdict(v)), h('dd', {}, VERDICT[v][2]))))),
        h('div', {}, h('h3', {}, 'What a result cannot tell you'), h('ul', {}, h('li', {}, h('strong', {}, '\u201cSupported\u201d is not proof. '), 'Our tests are small simulations, without the paper\u2019s real models or students.'),
          h('li', {}, h('strong', {}, '\u201cPartly supported\u201d does not mean the paper is wrong. '), 'Our test may be too simple to show the rest.'),
          h('li', {}, h('strong', {}, 'The AI also designs the test. '), 'So take a result as a reason to look closer, not as the last word.'))))),

    h('section', {}, h('h2', {}, 'The machine behind it'), h('p', { class: 'sub' }, 'Choose a step to see which parts work together.'), machine(parts(names, reads, codes)),
      h('h3', { class: 'gapup' }, 'When something goes wrong'), h('dl', { class: 'trouble' }, TROUBLE.map(([t, d]) => h('div', {}, h('dt', {}, t), h('dd', {}, d))))),

    bench && h('section', {}, h('h2', {}, 'What more workers would change'), h('div', { class: 'pair' }, h('div', {}, bench.text.map(t => h('p', {}, t))), h('div', {}, bench.charts.map(c => chart(c)))))));
}
