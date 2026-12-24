import { h, s, chart, fmt } from './charts.js';
import { howPage } from './how.js';

const main = document.getElementById('main'), picker = document.getElementById('week');
const cache = new Map();
setInterval(() => cache.clear(), 600000);  // a tab that stays open for days still finds the new week
const load = path => {
  if (!cache.has(path)) cache.set(path, fetch(`data/${path}`).then(r => { if (r.status === 401) location.href = 'login'; if (!r.ok) throw new Error(r.status === 404 ? 'missing' : `HTTP ${r.status}`); return r.json(); })
    .catch(e => { cache.delete(path); throw e; }));
  return cache.get(path);
};

const VERDICT = {  // name, mark, meaning
  supports: ['Supported', 'M3.5 13.5l5.5 5.5L20.5 5', 'Our test agrees with the claim.'],
  partly: ['Partly supported', 'M3 14c2.8-6 6-6 9-2s6.200 4 9-2', 'Our test agrees with part of the claim, but not with all of it.'],
  contradicts: ['Not supported', 'M5 5l14 14M19 5L5 19', 'Our test does not agree with the claim.'],
  inconclusive: ['Could not tell', 'M7 8.500C7 2 17.500 2.500 17 8.500c-.4 3.500-5 3.500-5 7.500M12 20.500v.1', 'Our test gave no clear answer.'],
  none: ['Not rebuilt yet', 'M5 12h14'],
};
const pen = v => s('svg', { class: 'mark', viewBox: '0 0 24 24', 'aria-hidden': 'true' }, s('path', { d: VERDICT[v][1] }));
const word = p => p.verdict ? VERDICT[p.verdict][0] : p.build_status === 'failed' ? 'Could not be rebuilt' : VERDICT.none[0];
const verdict = (v, label) => h('span', { class: `verdict v-${v || 'none'}` }, pen(v || 'none'), label || VERDICT[v || 'none'][0]);
const day = (iso, opt) => {  // some catalogues only know the month or the year
  const [y, m, d] = String(iso || '').split('-').map(Number), at = new Date(Date.UTC(y, (m || 1) - 1, d || 1));
  return isNaN(at) ? '' : m ? at.toLocaleDateString('en-GB', { timeZone: 'UTC', month: 'long', ...opt, ...(d ? { day: 'numeric' } : { year: 'numeric' }) }) : String(y);
};
const span = w => `${day(w.from)} to ${day(w.to, { year: 'numeric' })}`;
const PARTS = { attention: 'Votes this week', openness: 'Code is open and used', evidence: 'Reports real evidence', buildable: 'Can be rebuilt on one computer', focus: 'About AI in teaching',
  matters: 'Matters to many people', novelty: 'Says something new' };
const out = (url, text) => /^https?:\/\//.test(url || '') ? h('a', { href: url, rel: 'noopener noreferrer', target: '_blank' }, text) : text;
const count = (n, one, many = one + 's') => `${['No', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine'][n] ?? n} ${n === 1 ? one : many}`;
const ORDINAL = ['', 'first', 'second', 'third', 'fourth', 'fifth', 'sixth', 'seventh', 'eighth', 'ninth', 'tenth', 'eleventh', 'twelfth', 'thirteenth', 'fourteenth'];
const list = a => a.length > 1 ? `${a.slice(0, -1).join(', ')} and ${a.at(-1)}` : a[0] || '';
const footer = () => h('footer', {}, h('div', { class: 'wrap' }, 'Papers come from open research catalogues; each week lists where we looked. Explanations and rebuilds are written by an AI model and can be wrong: check the paper before you cite it. Rebuilds are small versions, not full replications.'));

function show(title, ...nodes) {
  document.title = title ? `${title} | Research Radar` : 'Research Radar';
  main.replaceChildren(...nodes, footer());
}

/* ---------- is the machine all right? Only a server with a clock can say ---------- */
async function trouble() {
  const st = await fetch('api/status').then(r => r.ok ? r.json() : null).catch(() => null), due = st?.due;
  if (!due) return null;
  const waits = Object.values(st.jobs).reduce((n, j) => n + (j.blocked || 0), 0), no = due.week.slice(6), missing = due.fields < due.of;
  const says = waits ? `The machine is waiting. ${count(waits, 'job')} cannot go on, most likely because the credit or the key of the AI account has ended. When that is put right, it goes on by itself.`
    : missing && due.hours < 6 ? `Week ${no} is being searched right now. Its papers appear here as soon as they are picked.`
    : missing ? `Week ${no} is not complete: the search did not succeed yet. The machine tries again by itself once a day, for four days.` : '';
  return says && h('p', { class: waits || due.hours >= 6 ? 'notice wrong' : 'notice', role: 'status' }, says);
}

/* ---------- a week ---------- */
const found = papers => Object.keys(VERDICT).filter(v => papers.some(p => p.verdict === v));
const tally = papers => list(found(papers).map(v => `${papers.filter(p => p.verdict === v).length}\u00a0${v === 'inconclusive' ? 'we could not settle' : VERDICT[v][0].toLowerCase()}`));
const key = papers => h('div', { class: 'key', style: `--i:${papers.length}` }, h('dl', {}, found(papers).map(v => h('div', {}, h('dt', {}, verdict(v)), h('dd', {}, VERDICT[v][2])))),
  h('p', {}, 'Open a paper to see what we tested and why it got its result.'));

/* How much of a claim held, next to every verdict. A list whose papers have no card of their own also says why. */
const share = x => x.agree?.[1] > 1 && h('small', {}, `${x.agree[0]} of ${x.agree[1]} parts agree`);
const marks = (papers, week, names, why) => h('ul', { class: why ? 'marks told' : 'marks' }, papers.map((p, i) => h('li', { style: `--i:${i}` }, h('a', { href: `#/${week}/paper/${p.arxiv_id}` },
  h('span', { class: `v-${p.verdict || 'none'}` }, pen(p.verdict || 'none')),
  h('span', { class: 'say' }, p.headline || p.title, why && p.because && h('small', {}, p.because)),
  h('span', { class: 'who' }, names[p.stream]),
  h('span', { class: 'who' }, word(p), share(p))))));

async function weekPage(name, newest) {
  const [w, notice] = await Promise.all([load(`${name}/week.json`), newest && trouble()]);
  const papers = w.streams.flatMap(x => x.papers), built = papers.filter(p => p.verdict), extra = w.streams.flatMap(x => x.earlier);
  const names = Object.fromEntries(w.streams.map(x => [x.id, x.name]));
  const link = p => `#/${name}/paper/${p.arxiv_id}`;
  const title = built.length ? `We rebuilt ${built.length === papers.length ? 'this week\u2019s' : `${built.length} of this week\u2019s`} ${papers.length} top AI papers.` : `This week\u2019s ${papers.length} top AI papers`;
  const waiting = papers.some(p => !p.headline && p.build_status !== 'failed'), more = extra.filter(p => p.verdict).length;
  show(`Week ${name.slice(6)}`,
    h('div', { class: 'sheet squared' }, h('div', { class: 'wrap' }, notice,
      h('h1', {}, title),
      h('p', { class: 'lede' }, built.length ? `We tested their main claims with small programs of our own: ${tally(papers)}. ${more ? `We also tested ${count(more, 'more paper').toLowerCase()}, shown further down. ` : ''}Week of ${span(w)}.` : `Week of ${span(w)}.`, waiting ? ' Some papers are still being read.' : ''),
      marks(papers, name, names), built.length > 0 && key(built))),
    h('div', { class: 'wrap' },
      w.streams.map(st => h('section', { class: 'band' },
        h('h2', {}, st.name),
        h('p', { class: 'sub' }, !st.papers.length ? 'No papers are picked for this field yet.' : `${st.sources.length ? `The best ${st.papers.length} of ${fmt(st.considered)} new papers from ${st.sources.filter(x => x.found).length} sources.` : `Top ${st.papers.length} of the week.`} Each chart shows what our own rebuild measured.`),
        h('div', { class: 'trio' }, st.papers.map(p => h('article', { class: 'entry' },
          h('h3', {}, h('a', { href: link(p) }, p.headline || p.title)),
          p.headline && h('p', { class: 'paper' }, p.title, p.found_in.length > 0 && h('span', {}, `Found in ${list(p.found_in)}`)),
          p.chart && chart(p.chart, { small: true }),
          h('div', { class: 'outcome' }, verdict(p.verdict, word(p)), p.because && h('p', {}, p.because))))))),
      extra.length > 0 && h('section', { class: 'band' }, h('h2', {}, `${count(extra.length, 'more paper')} we ${more === extra.length ? 'rebuilt' : 'read'} this week`),
        h('p', { class: 'sub' }, `Picked first, until we searched more sources and found stronger papers. The work was finished, so it stays here. The count at the top of the page is only for the ${papers.length} top papers.`),
        marks(extra, name, names, true)),
      gapBand(w, `Questions the top ${papers.length} papers leave open`, 'Ideas for your own research. Each one starts from something one of these papers did not test, or that our rebuild of it could not settle. We then looked for studies that already answer it. Such a search can miss some, so look once more before you start.'),
      h('section', { class: 'band' }, h('h2', {}, 'Passed over this week'),
        h('p', { class: 'sub' }, 'High in the ranking but not picked, and what held each one back. The score comes from the abstract. The order at the top comes from comparing full texts, so the two can differ.'),
        w.streams.map(st => h('details', {}, h('summary', {}, `${st.name}: next ${st.passed.length}`), h('div', { class: 'scroll' }, h('table', {},
          h('thead', {}, h('tr', {}, h('th', {}, 'Paper'), h('th', { class: 'n' }, 'Score'), h('th', {}, 'Held back by'))),
          h('tbody', {}, st.passed.map(p => h('tr', {}, h('td', {}, out(p.url, p.title), p.venue && h('small', {}, p.venue)), h('td', { class: 'n' }, Math.round(p.score * 100)), h('td', {}, PARTS[p.held_back] || p.held_back)))))))),
      w.streams.some(st => st.sources.length) && h('section', { class: 'band' }, h('h2', {}, 'Where we looked'),
        h('p', { class: 'sub' }, 'New papers each source gave us this week. Many papers are in more than one, so the numbers add up to more than the total. The last column says how many of the top papers each source had.'),
        w.streams.filter(st => st.sources.length).map(st => h('details', {}, h('summary', {}, `${st.name}: ${fmt(st.considered)} papers`), h('div', { class: 'scroll' }, h('table', {},
          h('thead', {}, h('tr', {}, h('th', {}, 'Source'), h('th', { class: 'n' }, 'Papers'), h('th', { class: 'n' }, `Of our top ${st.papers.length}`))),
          h('tbody', {}, st.sources.map(x => h('tr', {}, h('td', {}, x.name), h('td', { class: 'n' }, x.problem ? `Missing: ${x.problem}` : fmt(x.found)), h('td', { class: 'n' }, x.top || ''))))))))))));
}

function gapBand(w, title, sub) {
  const gaps = w.streams.flatMap(st => st.gaps.map(g => ({ ...g, name: st.name }))).sort((a, b) => (b.piloted - a.piloted) || (b.novelty + b.feasibility + b.impact - a.novelty - a.feasibility - a.impact));
  if (!gaps.length) return null;
  const ready = gaps.filter(g => g.piloted && g.drafted).length, rest = gaps.length - ready;
  const state = [ready && `${count(ready, 'question')} ${ready > 1 ? 'are' : 'is'} ready to start, with a small first test (the pilot), its code and a paper draft.`, rest && `${ready ? `The other ${rest > 1 ? rest : 'one'}` : count(rest, 'question')} ${rest > 1 ? 'have' : 'has'} a study plan, but we have not tried ${rest > 1 ? 'them' : 'it'} yet.`];
  return h('section', { class: 'band' }, h('h2', {}, title), h('p', { class: 'sub' }, sub), h('p', { class: 'ready' }, state.filter(Boolean).join(' ')), gaps.map(g => h('article', { class: 'gap' },
    h('div', {}, h('h3', {}, h('a', { href: `#/${w.week}/gap/${g.slug}` }, g.title)), h('p', {}, g.question),
      g.from?.length > 0 && h('p', { class: 'from' }, 'Comes from: ', g.from.map(p => h('a', { href: `#/${w.week}/paper/${p.arxiv_id}` }, p.headline))),
      h('div', { class: 'state' }, h('span', {}, g.name), g.piloted ? verdict(g.verdict, `Pilot: ${VERDICT[g.verdict][0].toLowerCase()}`) : h('span', { class: 'v-none' }, 'Study plan only, not tried yet'), share(g), g.drafted && h('span', {}, 'Code and paper draft ready')),
      g.because && h('p', { class: 'told' }, g.because)),
    ratings(g))));
}
const ratings = g => h('dl', { class: 'dots' }, ['novelty', 'feasibility', 'impact'].flatMap(k => [h('dt', {}, k[0].toUpperCase() + k.slice(1)),
  h('dd', { 'aria-label': `${g[k]} of 5` }, [1, 2, 3, 4, 5].map(i => h('i', { class: i <= g[k] ? 'on' : null })))]));

/* ---------- a paper ---------- */
const metricTable = r => h('div', { class: 'scroll' }, h('table', {}, h('thead', {}, h('tr', {}, h('th', {}, 'What we measured'), h('th', { class: 'n' }, 'Value'), h('th', { class: 'n' }, 'Interval'))),
  h('tbody', {}, r.metrics.map(m => h('tr', {}, h('td', {}, m.name), h('td', { class: 'n' }, fmt(m.value, m.unit)), h('td', { class: 'n' }, m.lo != null && m.hi != null ? `${fmt(m.lo)} to ${fmt(m.hi)}` : ''))))));
const save = (text, name, type) => h('button', { onclick: () => { const a = h('a', { href: URL.createObjectURL(new Blob([text], { type })), download: name }); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000); } }, `Download ${name.split('.').pop() === 'py' ? 'code' : 'draft'}`);
const copy = text => h('button', { onclick: async e => { const b = e.currentTarget; try { await navigator.clipboard.writeText(text); b.textContent = 'Copied'; } catch { b.textContent = 'Copy failed: select the text instead'; } setTimeout(() => { b.textContent = 'Copy code'; }, 1800); } }, 'Copy code');

/* How often each verdict came out when the program ran again with other random starts. */
function steadiness({ repeats = {} }, by = '') {
  const n = Object.values(repeats).reduce((a, b) => a + b, 0), all = Object.entries(repeats).sort((a, b) => b[1] - a[1]);
  const name = v => v === 'failed' ? 'broke down' : `said \u201c${VERDICT[v][0].toLowerCase()}\u201d`;
  const hand = by && !by.includes('(');  // the weekly machine names itself as "Snowflake Cortex (model)"; its tests always have 4 or 9 runs
  return n > 1 && h('p', {}, h('strong', {}, 'Is it luck? '), hand ? `This test was made by hand. After the first run, we repeated it ${n - 1} times. ` : `We ran it ${n} times to see how much chance matters. `,
    all.length === 1 ? 'Every run gave this result.' : `${hand ? 'Counting the first run, ' : ''}${all.map(([v, k]) => `${k} ${name(v)}`).join(', ')}.`);
}

/* The claim part by part, for readers without statistics. The exact wording and the numbers stay one click away. */
const PART = { yes: ['supports', 'Agrees'], no: ['contradicts', 'Does not agree'], unclear: ['inconclusive', 'Unclear'] };
function ruling(r, by) {
  const exact = [h('p', {}, h('strong', {}, 'Claim tested: '), r.claim), h('p', {}, r.verdict_reason)], p = r.plain;
  return h('div', { class: 'ruling squared' }, verdict(r.verdict), h('p', {}, p ? p.why : VERDICT[r.verdict][2]),
    p && h('table', { class: 'parts' }, h('thead', {}, h('tr', {}, h('th', {}, 'The claim says'), h('th', {}, 'Our test showed'), h('th', {}, 'Result'))),
      h('tbody', {}, p.parts.map(x => h('tr', {}, h('td', {}, x.says), h('td', {}, x.saw), h('td', {}, verdict(PART[x.agrees][0], PART[x.agrees][1])))))),
    steadiness(r, by), p ? h('details', {}, h('summary', {}, 'For experts: the exact claim and the numbers'), exact) : exact);
}

function experiment(r, code, file, by) {
  return [ruling(r, by),
    h('p', {}, r.built), r.charts.map(c => chart(c)), metricTable(r),
    h('h3', {}, 'How this differs from the real thing'), h('ul', {}, r.differences.map(d => h('li', {}, d))),
    h('details', {}, h('summary', {}, `See the code (${code.split('\n').length} lines, ran in ${fmt(r.runtime_s)} s)`),
      h('p', { class: 'sub' }, 'An AI model wrote this program. Read it before you run it on your own computer.'), h('div', { class: 'bar' }, copy(code), save(code, file, 'text/x-python')), h('pre', { tabindex: 0 }, h('code', {}, code)))];
}

async function paperPage(week, id) {
  const p = await load(`${week}/papers/${id}.json`), a = p.analysis, r = p.build?.result;
  const why = { title: 'What earned its place', kind: 'bar', x_label: '', y_label: 'Points out of 100', unit: '', source: `Total ${Math.round(p.score * 100)}`,
    series: [{ name: 'Points', points: Object.entries(p.weights).map(([k, w]) => ({ x: PARTS[k], y: Math.round(w * p.scores[k] * 1000) / 10 })) }] };
  show(a?.headline || p.title, h('div', { class: 'wrap page' },
    h('header', {}, h('p', { class: 'crumb' }, h('a', { href: `#/${week}` }, `Week ${week.slice(6)}`), p.place ? `, ${p.stream_name}, number ${p.place}` : `, ${p.stream_name}, picked at first and then overtaken`),
      h('h1', {}, a?.headline || p.title),
      h('p', { class: 'title' }, `\u201c${p.title}\u201d by ${p.authors.slice(0, 3).join(', ')}${p.authors.length > 3 ? ` and ${p.authors.length - 3} more` : ''}${p.published ? `. ${day(p.published, { year: 'numeric' })}` : ''}.`)),
    h('div', { class: 'body' },
      a ? [h('section', { class: 'lead' }, a.summary.map(t => h('p', {}, t))),
        h('section', {}, h('h2', {}, 'What the paper found'), h('dl', { class: 'numbers' }, a.key_numbers.map(k => h('div', {}, h('dt', {}, k.value), h('dd', {}, k.label, h('small', {}, k.where))))), a.charts.map(c => chart(c))),
        h('section', {}, h('h2', {}, 'How it works'), h('p', {}, a.problem), h('ol', { class: 'steps' }, a.steps.map(x => h('li', {}, h('div', {}, h('strong', {}, x.title), x.detail)))))]
        : h('section', {}, h('p', {}, p.build?.status === 'failed' ? 'We picked this paper, but reading it failed, so there is no explanation.' : 'This paper is picked but not read yet.')),
      h('section', {}, h('h2', {}, 'What happened when we rebuilt it'), r ? experiment(r, p.build.code, `rebuild-${id}.py`, p.build.by)
        : h('p', {}, p.build?.status === 'failed' ? (a ? 'We tried to rebuild this one and the code never ran cleanly.' : 'Without an explanation there was nothing to test.') : 'The rebuild has not run yet.')),
      a && h('section', {}, h('h2', {}, 'What to trust and what to doubt'), h('h3', {}, 'Strong points'), h('ul', {}, a.strengths.map(t => h('li', {}, t))), h('h3', {}, 'Weak points'), h('ul', {}, a.limits.map(t => h('li', {}, t)))),
      p.gaps.length > 0 && h('section', {}, h('h2', {}, 'What it leaves open'), h('ul', {}, p.gaps.map(g => h('li', {}, h('a', { href: `#/${week}/gap/${g.slug}` }, g.title))))),
      a?.glossary.length > 0 && h('section', {}, h('h2', {}, 'Words worth knowing'), h('dl', {}, a.glossary.flatMap(g => [h('dt', {}, h('strong', {}, g.term)), h('dd', {}, g.meaning)])))),
    h('aside', { class: 'side' }, h('div', {}, h('h2', {}, 'Go to the source'), h('ul', {}, h('li', {}, out(p.links.abs, /arxiv\.org/.test(p.links.abs) ? 'Paper on arXiv' : p.venue ? `Paper: ${p.venue}` : 'Paper')), p.links.pdf && h('li', {}, out(p.links.pdf, 'PDF')), p.links.code && h('li', {}, out(p.links.code, 'Authors\u2019 code')), p.links.project && h('li', {}, out(p.links.project, 'Project page'))),
      p.found_in.length > 0 && [h('h2', {}, 'Where we found it'), h('p', {}, `${list(p.found_in)}.`)],
      a && [h('h2', {}, 'Who should care'), h('p', {}, a.who_should_care)],
      p.why && [h('h2', {}, 'What the jury said'), h('p', {}, p.why), h('p', { class: 'note' }, `Compared with the other finalists ${count(p.places.length, 'time').toLowerCase()}, it came ${list(p.places.map(n => ORDINAL[n] || `${n}th`))}.`)],
      h('div', { class: 'entry' }, chart(why, { small: true })),
      p.analysis_by && h('p', { class: 'note' }, `Written by ${p.analysis_by}.`)))));
}

/* ---------- a gap ---------- */
function inline(text) {
  const rx = /(`[^`]+`|\*\*[^*]+\*\*|\*[^*\s][^*]*\*|\[[^\]]+\]\([^)\s]+\)|https?:\/\/[^\s)]+[^\s).,;])/g;
  return text.split(rx).filter(Boolean).map(t => {
    if (/^`.+`$/.test(t)) return h('code', {}, t.slice(1, -1));
    if (/^\*\*.+\*\*$/.test(t)) return h('strong', {}, t.slice(2, -2));
    if (/^\*[^*]+\*$/.test(t)) return h('em', {}, t.slice(1, -1));
    const m = t.match(/^\[(.+)\]\((.+)\)$/);
    return m ? out(m[2], m[1]) : /^https?:/.test(t) ? out(t, t) : t;
  });
}
function markdown(md) { // enough for a paper draft; builds nodes, never HTML strings
  const nodes = [], lines = md.replace(/\r/g, '').split('\n');
  for (let i = 0; i < lines.length;) {
    const l = lines[i]; let m;
    if (!l.trim()) { i++; continue; }
    if ((m = l.match(/^(#{1,4})\s+(.*)/))) { nodes.push(h(m[1].length === 1 ? 'h2' : m[1].length === 2 ? 'h3' : 'h4', {}, inline(m[2]))); i++; continue; }
    if (l.startsWith('|')) {
      const rows = []; while (lines[i]?.startsWith('|')) rows.push(lines[i++].replace(/^\||\|\s*$/g, '').split('|').map(c => c.trim()));
      const body = rows.slice(1).filter(r => !r.every(c => /^:?-+:?$/.test(c)));
      nodes.push(h('div', { class: 'scroll' }, h('table', {}, h('thead', {}, h('tr', {}, rows[0].map(c => h('th', {}, inline(c))))), h('tbody', {}, body.map(r => h('tr', {}, r.map(c => h('td', {}, inline(c)))))))));
      continue;
    }
    const li = /^\s*(?:[-*]|\d+\.)\s+/;
    if (li.test(l)) {
      const tag = /^\s*\d/.test(l) ? 'ol' : 'ul', items = [];
      while (i < lines.length && lines[i].trim() && (li.test(lines[i]) || /^\s+/.test(lines[i]))) { if (li.test(lines[i])) items.push(lines[i].replace(li, '')); else items[items.length - 1] += ' ' + lines[i].trim(); i++; }
      nodes.push(h(tag, {}, items.map(t => h('li', {}, inline(t))))); continue;
    }
    const para = []; while (i < lines.length && lines[i].trim() && !/^(#{1,4}\s|\|)/.test(lines[i]) && !li.test(lines[i])) para.push(lines[i++].trim());
    if (para.length) nodes.push(h('p', {}, inline(para.join(' ')))); else i++;
  }
  return nodes;
}

async function gapPage(week, slug) {
  const g = await load(`${week}/gaps/${slug}.json`), b = g.body;
  show(b.title, h('div', { class: 'wrap page' },
    h('header', {}, h('p', { class: 'crumb' }, h('a', { href: `#/${week}` }, `Week ${week.slice(6)}`), `, a gap in ${g.stream_name}`), h('h1', {}, b.title), h('p', { class: 'title' }, b.question)),
    h('div', { class: 'body' },
      h('section', { class: 'lead' }, h('p', {}, b.why_open)),
      h('section', {}, h('h2', {}, 'Where this question comes from'), h('p', {}, 'What the paper itself says, or what our rebuild of it showed:'), h('ul', {}, b.evidence.map(e => h('li', {}, e.on_site ? h('a', { href: `#/${week}/paper/${e.arxiv_id}` }, e.title) : out(e.url, e.title), `: ${e.says}`)))),
      g.study && h('section', {}, h('h2', {}, 'What our first pilot found'), experiment(g.study.result, g.study.code, `pilot-${slug.slice(9, 40)}.py`)),
      h('section', {}, h('h2', {}, 'The study to run'), h('h3', {}, 'Predictions'), h('ul', {}, b.hypotheses.map(t => h('li', {}, t))), h('h3', {}, 'Steps'), h('ol', { class: 'steps' }, b.design.map(x => h('li', {}, h('div', {}, h('strong', {}, x.title), x.detail)))),
        h('h3', {}, 'What it would add'), h('p', {}, b.contribution)),
      h('section', {}, h('h2', {}, 'Closest existing work'), b.closest_work.length ? h('ul', {}, b.closest_work.map(c => h('li', {}, out(c.url, c.title), `: ${c.difference}`))) : h('p', {}, 'Our search found nothing close. That is a reason to search harder, not proof that nothing exists.')),
      h('section', {}, h('h2', {}, 'What could go wrong'), h('ul', {}, b.risks.map(t => h('li', {}, t)))),
      g.draft && h('section', {}, h('h2', {}, 'Paper draft'), h('p', { class: 'note' }, 'A starting point built on the pilot above. It needs your full study, your own checks and your name before it goes anywhere.'),
        h('div', { class: 'bar' }, save(g.draft, `${slug}.md`, 'text/markdown')), h('div', { class: 'draft' }, markdown(g.draft)))),
    h('aside', { class: 'side' }, h('div', {}, h('h2', {}, 'Our rating'), ratings(b), b.venues.length > 0 && [h('h2', {}, 'Where it could go'), h('ul', {}, b.venues.map(v => h('li', {}, v)))], h('p', { class: 'note' }, `Proposed by ${g.by}.`)))));
}

async function gapsPage(weeks) {
  const all = await Promise.all(weeks.slice(0, 12).map(w => load(`${w.week}/week.json`)));
  show('Gaps to publish', h('div', { class: 'wrap' }, h('section', { class: 'band' }, h('h1', {}, 'Gaps to publish'), h('p', { class: 'lede' }, 'Questions that each week’s top papers leave open, each with a study plan. Those that are ready to start come first in each week.')),
    all.map(w => gapBand(w, `Week ${w.week.slice(6)}`, span(w)))));
}

/* ---------- routing ---------- */
let turn = 0;
async function route(first) {
  const mine = ++turn, at = location.hash.replace(/^#\/?/, '');
  let parts;
  try { parts = decodeURIComponent(at).split('/').filter(Boolean); } catch { parts = [at]; }  // a broken address, like %zz
  document.getElementById('tip').hidden = true;
  let nav = 'week';
  try {
    const { weeks } = await load('index.json');
    if (mine !== turn) return;
    picker.replaceChildren(...weeks.map(w => h('option', { value: w.week }, `${w.week.slice(6)}, ${w.week.slice(0, 4)}`)));
    const week = /^\d{4}-W\d{2}$/.test(parts[0] || '') ? parts[0] : weeks[0]?.week;
    picker.closest('label').hidden = !weeks.length;
    if (week) picker.value = week;
    if (parts[0] === 'how') { nav = 'how'; await howPage({ load, show, verdict, pen, VERDICT, count }, weeks[0]?.week); }
    else if (!weeks.length) show('', h('div', { class: 'wrap empty' }, h('h1', {}, 'No weeks yet'), h('p', {}, 'Run the first week from the project folder:'), h('pre', {}, 'python -m radar.cli run')));
    else if (parts[0] === 'gaps') { nav = 'gaps'; await gapsPage(weeks); }
    else if (parts[1] === 'paper') { nav = ''; await paperPage(week, parts[2]); }
    else if (parts[1] === 'gap') { nav = 'gaps'; await gapPage(week, parts[2]); }
    else await weekPage(week, week === weeks[0].week);
  } catch (e) {
    if (e.message !== 'missing') console.error(e);
    show('Not found', h('div', { class: 'wrap empty' }, h('h1', {}, e.message === 'missing' ? 'There is nothing at this address' : 'This page did not load'), h('p', {}, e.message === 'missing' ? 'The week or paper may have been renamed. ' : `The server said: ${e.message}. `, h('a', { href: '#/' }, 'Go to this week'))));
  }
  document.querySelectorAll('[data-nav]').forEach(a => a.dataset.nav === nav ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current'));
  if (!first) { scrollTo(0, 0); main.focus({ preventScroll: true }); }
}
picker.addEventListener('change', () => { location.hash = `#/${picker.value}`; });
addEventListener('hashchange', () => route(false));
document.querySelector('.skip').addEventListener('click', e => { e.preventDefault(); main.focus(); });
// Only a site with a password has a way out.
fetch('api/session').then(r => r.ok ? r.json() : null).then(x => { document.querySelector('[data-signout]').hidden = !x?.password; }).catch(() => {});
document.addEventListener('click', async e => { if (e.target.closest('[data-signout]')) { await fetch('api/signout', { method: 'POST' }); location.href = 'login'; } });
route(true);
