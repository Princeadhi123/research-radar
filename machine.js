// Copied from web/machine.js by radar/showcase.py. Change it there.
// The machine behind the site as a drawing: which parts there are, and which of them work together in each step. Also on the public results page.

/* The parts of the machine: name, what it does, what it is made with. */
function parts(names, reads, codes) { return {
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
function model(by) { const m = /claude-([a-z]+)-(\d+)-(\d+)/.exec(by || ''); return m ? `Claude ${m[1][0].toUpperCase()}${m[1].slice(1)} ${m[2]}.${m[3]}` : by; };
/* Redraw when the width changes, not when a drawing changes the height. */
function onWidth(el, draw) {
  let was = 0;
  new ResizeObserver(() => { if (el.clientWidth && el.clientWidth !== was) { was = el.clientWidth; draw(was); } }).observe(el);
  return el;
}

/* ---------- the machine: boxes in a grid, with the lines measured from where the boxes really are ---------- */
function machine(P) {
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
