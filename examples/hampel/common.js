'use strict';

const $ = id => document.getElementById(id);
const lesson = JSON.parse($('lesson').textContent);
const root = document.documentElement;
const tr = (ru, en) => root.lang === 'ru' ? ru : en;
const format = (n, d = 0) => n.toFixed(d).replace('.', tr(',', '.'));
const formula = (tex, displayMode = false) => katex.renderToString(tex, {displayMode, trust: false});
const block = tex => `<div class="math">${formula(tex, true)}</div>`;
const num = (n, d) => format(n, d).replace(',', '{,}');
const join = ' <span class="sep">·</span> ';
const handlers = new Set();

function chromeText() {
  $('credit').textContent = tr('Демонстрационная работа · Синтетические данные', 'Demonstration · Synthetic data');
  $('credits').textContent = tr('Лицензии', 'Licenses');
  const light = root.dataset.theme === 'light';
  $('theme').textContent = light ? '☾' : '☼';
  $('theme').title = light ? tr('Тёмная тема', 'Dark theme') : tr('Светлая тема', 'Light theme');
  $('theme').setAttribute('aria-label', $('theme').title);
  for (const id of ['ru', 'en']) $(id).setAttribute('aria-pressed', root.lang === id);
  handlers.forEach(fn => fn());
}

for (const id of ['ru', 'en']) $(id).onclick = () => {
  root.lang = id;
  chromeText();
};
$('theme').onclick = () => {
  root.dataset.theme = root.dataset.theme === 'dark' ? 'light' : 'dark';
  chromeText();
};

function download(name, text, type) {
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([text], {type}));
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 5000);
}

function csvButton(element) {
  element.textContent = tr('Скачать 75 свечей · CSV', 'Download 75 candles · CSV');
  element.onclick = () => download('Hampel-OHLC.csv', lesson.csv, 'text/csv');
}

function model(mode) {
  return {mode, index: mode === 'wave' ? 100 : 66, w: 5, k: 3, c: 0, angle: -0.55, elevation: 0.6};
}

function chartPanel(host, state) {
  const wave = state.mode === 'wave';
  const get = selector => host.querySelector(selector);
  const number = wave ? 'c' : 'w';
  const choices = wave ? [-1, 0, 1] : [5, 45, 75];
  const legend = (style, name) => `<span><i class="${style}"></i>${name}</span>`;
  let pick, drag;
  host.innerHTML = `<div class="controls">
    <label><span class="row"><span class="label1"></span><output></output></span>
    <input type="range" class="first" min="${wave ? -4 : 5}" max="${wave ? 4 : 75}" step="${wave ? 0.1 : 2}"></label>
    ${wave ? '' : '<label><span class="row"><span class="label2"></span><output></output></span><input type="range" min="1" max="5" step="0.25" class="second"></label>'}
    <div><small class="choices"></small><div class="tools">${choices.map(v =>
      `<button data-v="${v}">${v}</button>`).join('')}<button class="reset"></button></div></div>
    </div>
    <div class="plots">
    <article><div class="row"><h3><b>2D</b><span></span></h3><strong class="metric"></strong></div>
    <div class="legend"></div><canvas class="flat" role="img" tabindex="0"></canvas>
    <div class="result" aria-live="polite"></div></article>
    <article><div class="row"><h3><b>3D</b><span></span></h3><button class="camera"></button></div>
    <div class="legend"></div><canvas class="solid" role="img" tabindex="0"></canvas>
    <div class="result"></div></article></div>`;
  const [flat, solid] = host.querySelectorAll('canvas');
  const [info, note] = host.querySelectorAll('.result');
  const [first, second] = host.querySelectorAll('input');
  const [left, right] = host.querySelectorAll('h3 span');
  const [legend2, legend3] = host.querySelectorAll('.legend');
function draw() {
    if (!host.clientWidth || !state.data) return;
    state.lang = root.lang;
    state.light = root.dataset.theme === 'light';
    pick = drawPlots(flat, solid, state).pick;
  }

  function update() {
    if (!state.source) return;
    const {w, k, c, index: i, source} = state;
    first.value = state[number];
    get('output').textContent = format(state[number], wave ? 1 : 0);
    for (const b of host.querySelectorAll('[data-v]')) {
      b.setAttribute('aria-pressed', Number(b.dataset.v) === state[number] && (wave || k === 3));
    }

    if (wave) {
      const line = source.lines[Math.round((c + 4) * 10)];
      state.data = {wave: {line, surface: source.surface}};
      get('.metric').innerHTML = formula('c=' + num(c, 1));
      info.innerHTML = formula('x=' + num(i / 25 - 4, 2)) + join + formula('z=' + num(line[i], 4)) +
        '<small>' + tr('Выберите точку мышью или стрелками ← →.', 'Pick a point or use the ← → keys.') + '</small>';
      note.innerHTML = formula('y=' + num(c, 1)) + join + tr('Линия показывает сечение.', 'The line marks the section.');
    } else {
      second.value = k;
      get('.second').parentElement.querySelector('output').textContent = format(k, 2);
      const [m, s] = source.stats[(w - 5) / 2];
      const {x, z} = source;
      const lo = m.map((v, j) => v - k * s[j]);
      const hi = m.map((v, j) => v + k * s[j]);
      const flags = x.map((v, j) => Math.abs(v - m[j]) > k * s[j]);
      const n = flags.filter(Boolean).length;
      state.data = {x, m, lo, hi, flags, z};
      get('.metric').textContent = n + tr(' из 75', ' of 75');
      info.innerHTML = '#' + (i + 1) + join + formula('x_i=' + num(x[i], 2)) + join +
        (flags[i] ? tr('Выброс', 'Outlier') : tr('В пределах нормы', 'Inside band')) +
        '<small>' + formula('m_i=' + num(m[i], 2)) + join +
        formula('[' + num(lo[i], 3) + '\\,;\\,' + num(hi[i], 3) + ']') + '</small>';
      note.innerHTML = formula('w=' + w) + join + formula('k=' + num(k, 2)) + join +
        formula('N(w,k)=' + n);
    }
    note.innerHTML += '<small>' + tr('Поверните мышью, пальцем или стрелками.', 'Rotate by dragging or using the arrow keys.') + '</small>';
    draw();
  }

  function translate() {
    first.setAttribute('aria-label', wave ? tr('Положение сечения', 'Section position') : tr('Ширина окна', 'Window width'));
    if (second) second.setAttribute('aria-label', tr('Порог', 'Threshold'));
    get('.label1').innerHTML = wave ? tr('Сечение ', 'Section ') + formula('y=c') : tr('Окно ', 'Window ') + formula('w');
    if (!wave) get('.label2').innerHTML = tr('Порог ', 'Threshold ') + formula('k');
    get('.choices').innerHTML = wave ? tr('Сравнить сечения', 'Compare sections') :
      tr('Окна при ', 'Windows at ') + formula('k=3');
    get('.reset').textContent = tr('Сбросить', 'Reset');
    get('.camera').textContent = tr('Исходный вид', 'Reset view');
    left.innerHTML = wave ? tr('Сечение ', 'Section ') + formula('z(x,c)') : state.custom ? tr('Значения ряда', 'Series values') : tr('Верхняя тень', 'Upper wick');
    right.textContent = wave ? tr('Поверхность', 'Surface') : tr('Число выбросов', 'Outlier count');
    legend2.innerHTML = wave ? legend('cyan', tr('Профиль', 'Profile')) + legend('pink', tr('Точка', 'Point')) :
      legend('cyan', state.custom ? tr('Ряд', 'Series') : tr('Тень', 'Wick')) + legend('gold', tr('Медиана', 'Median')) +
      legend('band', tr('Коридор', 'Band')) + legend('pink', tr('Выброс', 'Outlier'));
    legend3.innerHTML = legend('white', wave ? tr('Сечение', 'Section') : tr('При постоянном пороге', 'Fixed threshold')) +
      legend('pink', tr('Ваш выбор', 'Selection'));
    flat.setAttribute('aria-label', tr('Выбор точки стрелками влево и вправо', 'Select a point with left and right arrows'));
    solid.setAttribute('aria-label', tr('Вращение поверхности стрелками', 'Rotate the surface with arrow keys'));
    update();
  }
first.oninput = () => { state[number] = +first.value; update(); };
  if (second) second.oninput = () => { state.k = +second.value; update(); };
  for (const b of host.querySelectorAll('[data-v]')) {
    b.onclick = () => { state[number] = +b.dataset.v; state.k = 3; update(); };
  }
  get('.reset').onclick = () => { Object.assign(state, model(state.mode)); update(); };
  get('.camera').onclick = () => { state.angle = -0.55; state.elevation = 0.6; draw(); };
  flat.onclick = event => {
    state.index = pick(event.clientX - flat.getBoundingClientRect().left);
    update();
  };
  flat.onkeydown = event => {
    if (!['ArrowLeft', 'ArrowRight'].includes(event.key)) return;
    event.preventDefault();
    state.index = Math.min(wave ? 200 : 74, Math.max(0, state.index + (event.key === 'ArrowLeft' ? -1 : 1)));
    update();
  };

  function rotate(dx, dy) {
    state.angle += dx;
    state.elevation = Math.max(.23, Math.min(1.24, state.elevation + dy));
    draw();
  }

  solid.onpointerdown = event => {
    solid.setPointerCapture(event.pointerId);
    drag = event;
  };
  solid.onpointermove = event => {
    if (!drag || drag.pointerId !== event.pointerId) return;
    rotate((event.clientX - drag.clientX) / 115, (drag.clientY - event.clientY) / 150);
    drag = event;
  };
  solid.onlostpointercapture = () => { drag = null; };
  solid.onkeydown = event => {
    const delta = {ArrowLeft: [-.14, 0], ArrowRight: [.14, 0], ArrowUp: [0, .1], ArrowDown: [0, -.1]}[event.key];
    if (!delta) return;
    event.preventDefault();
    rotate(...delta);
  };
  new ResizeObserver(draw).observe(flat);
  document.fonts.ready.then(draw);
  handlers.add(translate);
  return translate;
}

function waveData(lines) {
  // Canvas mesh rows run from positive to negative y.
  const surface = Array.from({length: 41}, (_, j) => lines[80 - 2 * j].filter((_, i) => i % 5 === 0));
  return {lines, surface};
}

function rules() {
  const scale = tr('1{,}4826', '1.4826');
  return block('m_i=\\operatorname{median}_{j\\in W_i}x_j') +
    block('\\mathrm{MAD}_i=\\operatorname{median}_{j\\in W_i}|x_j-m_i|') +
    '<p>' + tr('Коэффициент ', 'The factor ') + formula(scale) +
    tr(' переводит MAD в оценку стандартного отклонения для нормального распределения.',
       ' scales the MAD to estimate the standard deviation for normally distributed data.') + '</p>' +
    block('s_i=' + scale + '\\,\\mathrm{MAD}_i') + block('|x_i-m_i|> k\\,s_i');
}

function radial() {
  return block(String.raw`r=\sqrt{x^2+y^2},\qquad z=\begin{cases}\dfrac{\sin(\pi r)}{\pi r},&r>0,\\[4pt]1,&r=0.\end{cases}`);
}
