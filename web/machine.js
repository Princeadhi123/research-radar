// The five steps of a week, and the machine behind them as a drawing: which parts work together in each step. Also on the public results page.
import { h, s } from './charts.js';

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
/* The five steps of a week, one after the other. */
export function route(sources, reads, codes) {
  return h('ol', { class: 'route' }, steps(sources, reads, codes).map(([k, name, does, who, check], i) => h('li', {}, h('span', { class: 'stop' }, s('svg', { viewBox: '0 0 24 24', 'aria-hidden': 'true' }, s('path', { d: STOP[k] }))),
    h('div', {}, h('h3', {}, `${i + 1}. ${name}`), h('p', {}, does[0]), does[1] && h('ol', { class: 'rounds' }, does.slice(1).map(([what, which]) => h('li', {}, h('b', {}, what), ` ${which}`))),
      h('dl', {}, h('dt', {}, 'Done by'), h('dd', {}, who), h('dt', {}, 'Check'), h('dd', {}, check))))));
}

/* The parts of the machine: name, what it does, what it is made with. */
export function parts(names, reads, codes) { return {
  you: ['You', 'Open the site in a browser and give the password.'],
  sources: [`${names.length} sources`, `${names.slice(0, 3).join(', ')} and ${names.length - 3} more.`],
  claude: ['The AI models', `${reads} judges, reads and looks for gaps.${codes === reads ? '' : ` ${codes} writes the programs.`}`, 'Claude, on Snowflake'],
  door: ['Front door', 'Encrypts the connection and slows down anyone who guesses passwords.', 'nginx'],
  site: ['Website', 'Checks the password and shows the results.', 'FastAPI'],
  clock: ['Clock', 'Puts the new week on the job list every Tuesday.', 'Python'],
  readers: ['Readers', 'Three work at the same time. They find, read and look for gaps.', 'Python'],
  db: ['Memory and job list', 'Keeps every paper, every result and every job still to do.', 'PostgreSQL'],
  backup: ['Backup', 'A copy of the memory every night, kept for 14 days.', 'gzip'],
  builders: ['Builders', 'Two work at the same time. They get the programs written and start them.', 'Python'],
  box: ['Sealed box', 'Runs one program with no internet and no files. It gets 2 GB of memory and three minutes, and then the box is thrown away.', 'Docker'],
}; }
/* from, to, both ways?, and for a line with a corner: where it leaves and where it arrives, as a share of the width */
const WIRES = [['you', 'door'], ['door', 'site'], ['site', 'db'], ['clock', 'db', false, .5, .82], ['sources', 'readers'], ['readers', 'db', true], ['db', 'backup'],
  ['claude', 'readers', true, .5, .22], ['claude', 'builders', true], ['builders', 'db', true, .78, .2], ['builders', 'box', true]];
const WALK = [
  ['Whole machine', null, 'Everything inside the frame runs on one server, day and night. Your own computer can be off.'],
  ['1. Find', ['clock', 'db', 'readers', 'sources', 'claude'], 'The clock puts the week on the job list. A reader takes the job, asks the sources, and the AI judges what comes back.'],
  ['2. Read', ['db', 'readers', 'sources', 'claude'], 'A reader fetches the full text, the AI explains it, and the result goes into the memory.'],
  ['3. Test', ['db', 'builders', 'claude', 'box'], 'The AI writes the program, a builder runs it in the sealed box, and only its result comes out.'],
  ['4. Look for gaps', ['db', 'readers', 'sources', 'claude'], 'When the papers of a field are tested, a reader searches for studies that already answer what they leave open.'],
  ['5. Try', ['db', 'builders', 'claude', 'box'], 'A builder runs a first small version of the new study in the same way, and the AI drafts the paper.'],
  ['You open the site', ['you', 'door', 'site', 'db'], 'The site shows what is already stored. So it opens fast, and it works even when the AI or a source is down.'],
];
/* "Snowflake Cortex (claude-opus-5-5)" is Claude Opus 5.5 to a reader. */
export function model(by) { const m = /claude-([a-z]+)-(\d+)-(\d+)/.exec(by || ''); return m ? `Claude ${m[1][0].toUpperCase()}${m[1].slice(1)} ${m[2]}.${m[3]}` : by; };
/* Redraw when the width changes, not when a drawing changes the height. */
export function onWidth(el, draw) {
  let was = 0;
  new ResizeObserver(() => { if (el.clientWidth && el.clientWidth !== was) { was = el.clientWidth; draw(was); } }).observe(el);
  return el;
}

/* ---------- the machine: boxes in a grid, with the lines measured from where the boxes really are ---------- */
export function machine(P) {
  const lines = s('svg', { class: 'wires', 'aria-hidden': 'true' }), says = h('p', { class: 'says', 'aria-live': 'polite' }, WALK[0][2]);
  const talks = k => WIRES.filter(w => w.includes(k)).map(([a, b]) => P[a === k ? b : a][0]).join(', ');
  const box = Object.fromEntries(Object.entries(P).map(([k, [name, does, made]]) => [k, h('div', { class: `part p-${k}`, style: `grid-area:${k}` }, h('h3', {}, name), h('p', {}, does), made && h('small', {}, `Made with: ${made}`.replace('Made with: Claude', 'Claude')),
    h('p', { class: 'talks' }, `Linked to: ${talks(k)}`))]));
  const group = (name, cls, keys) => [h('h3', { class: `where ${cls}` }, name), ...keys.map(k => box[k])];
  const plan = h('div', { class: 'plan' }, h('div', { class: 'frame squared' }), lines,
    group('Outside', 'w-out', ['you', 'sources', 'claude']), group('On the server', 'w-in', ['door', 'site', 'clock', 'readers', 'db', 'backup', 'builders', 'box']));
  const head = (x, y, dx, dy) => `M${x - 7 * dx - 5 * dy},${y - 7 * dy - 5 * dx}L${x},${y}L${x - 7 * dx + 5 * dy},${y - 7 * dy + 5 * dx}`;
  function draw() {
    const R = Object.fromEntries(Object.entries(box).map(([k, e]) => [k, { x: e.offsetLeft, y: e.offsetTop, w: e.offsetWidth, h: e.offsetHeight }]));
    lines.replaceChildren(...WIRES.map(([a, b, both, leave, arrive]) => {
      const p = R[a], q = R[b]; let d;
      if (Math.abs(p.y - q.y) < 2) {  // side by side
        const y = p.y + Math.min(p.h, q.h) / 2, x1 = p.x + p.w + 3, x2 = q.x - 3;
        d = `M${x1},${y}H${x2}${head(x2, y, 1, 0)}${both ? head(x1, y, -1, 0) : ''}`;
      } else {
        const go = q.y > p.y ? 1 : -1, x1 = p.x + p.w * (leave ?? .5), x2 = leave == null ? x1 : q.x + q.w * arrive;
        const y1 = go > 0 ? p.y + p.h + 3 : p.y - 3, y2 = go > 0 ? q.y - 3 : q.y + q.h + 3;
        d = `M${x1},${y1}V${(y1 + y2) / 2}H${x2}V${y2}${head(x2, y2, 0, go)}${both ? head(x1, y1, 0, -go) : ''}`;
      }
      return s('path', { d, 'data-ends': `${a} ${b}` });
    }));
    light(now);
  }
  let now = 0;
  const buttons = WALK.map(([name], i) => h('button', { 'aria-pressed': String(i === 0), onclick: () => light(i) }, name));
  function light(i) {
    now = i;
    const on = WALK[i][1];
    buttons.forEach((b, j) => b.setAttribute('aria-pressed', String(j === i)));
    if (says.textContent !== WALK[i][2]) says.textContent = WALK[i][2];
    plan.classList.toggle('walking', !!on);
    for (const [k, e] of Object.entries(box)) e.classList.toggle('on', !!on?.includes(k));
    for (const l of lines.children) l.classList.toggle('on', !!on && l.dataset.ends.split(' ').every(k => on.includes(k)));
  }
  onWidth(plan, draw);
  document.fonts?.ready.then(() => plan.isConnected && draw());
  return [h('div', { class: 'walk', role: 'group', 'aria-label': 'Follow one week through the machine' }, buttons), says, plan];
}
