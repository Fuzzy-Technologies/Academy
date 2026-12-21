'use strict';

const kernel = new PythonKernel();
const ids = Object.keys(lesson.cells);
const seed = 'candles = ' + JSON.stringify(lesson.candles).replaceAll('],[', '],\n           [');
const rows = new Map();
const models = {grid: model('hampel'), wave: model('wave')};
const charts = {};
let active = false;
let interrupted = false;
let message = () => tr('Готово к запуску', 'Ready');
let completed = 0;

function chapters() {
  return {
    samples: [tr('Измеряем верхнюю тень', 'Measure the upper wick'),
      tr('В списке <code>candles</code> уже есть 75 свечей в формате OHLC. Вычтите из максимума большую из цен открытия и закрытия. Проверьте строку 67 в CSV, считая от первой записи после заголовка.',
         'The list <code>candles</code> contains 75 OHLC candles. Subtract the higher of the open and close from the high. Check record 67 in the CSV, counting from the first row after the header.'),
      block('x_i=H_i-\\max(O_i,C_i)')],
    filter: [tr('Строим коридор', 'Build the band'),
      tr('Сдвигаем окно целиком внутрь ряда у его краёв. В каждом окне вычисляем медиану и медиану абсолютных отклонений. Что произойдёт при нулевом разбросе? Проверьте на пяти числах в конце ячейки.',
        'At either edge, shift the whole window into the series. Compute the median and median absolute deviation. What happens when the spread is zero? Check the five values at the end of the cell.'),
      rules()],
    compare: [tr('Проверяем свечу № 67', 'Inspect candle #67'),
      tr('Измените <code>window</code> с 5 на 75 и запустите ячейку ещё раз. Сравните верхнюю границу с длиной тени. Для проверки ошибки попробуйте чётное окно, затем верните нечётное.',
        'Change <code>window</code> from 5 to 75 and rerun this cell. Compare the upper limit to the wick length. Try an even window to see the error, then return to an odd one.'),
      block('U_i=m_i+k\\,s_i')],
    grid: [tr('Связываем два графика', 'Link the two plots'),
      tr('Число выбросов зависит от ширины окна и порога. Исследуйте 612 комбинаций. Линия соединяет значения при фиксированном пороге. Розовая точка соответствует текущему окну.',
         'The count depends on window width and threshold. Explore 612 combinations. The line follows a fixed threshold. The pink dot marks the chosen window.'),
      block('N(w,k)=\\sum_{i=1}^{75}\\mathbf{1}\\{|x_i-m_i|>k\\,s_i\\}')],
    hypothesis: [tr('Проверяем гипотезу', 'Test a hypothesis'),
      tr('Может ли число выбросов увеличиться, если ширину окна зафиксировать и поднять порог? Замените <code>None</code> на <code>True</code> или <code>False</code> и запустите ячейку.',
         'Can the outlier count grow if we raise the threshold and keep the window fixed? Replace <code>None</code> with <code>True</code> or <code>False</code> and run this cell.'), ''],
    wave: [tr('От статистики к матанализу', 'From statistics to calculus'),
      tr('Функция двух переменных тоже допускает сечения. Зафиксируйте вторую координату и сравните сечения при ',
         'A function of two variables also has sections. Hold the second coordinate fixed and compare ') + formula('y=1') +
        tr(' и ', ' and ') + formula('y=-1') + tr('. Затем замените <code>pi</code> на <code>2 * pi</code> в формуле для <code>u</code>. Где теперь первый ноль центрального сечения?',
          '. Next replace <code>pi</code> with <code>2 * pi</code> in <code>u</code>. Where is the first zero of the central section now?'),
      radial()]
  };
}

function checkResults(id, value) {
  const vector = (items, n) => Array.isArray(items) && items.length === n &&
    items.every(x => Number.isFinite(x) && Math.abs(x) < 1e6);
  const matrix = (a, m, n) => Array.isArray(a) && a.length === m && a.every(row => vector(row, n));
  if (id === 'grid') {
    if (!vector(value?.x, 75) || !matrix(value?.z, 17, 36) ||
      !Array.isArray(value.stats) || value.stats.length !== 36 ||
      !value.stats.every(p => matrix(p, 2, 75) && p[1].every(s => s >= 0))) {
      throw Error(tr('Проверьте размер сетки и разбросы.', 'Check the grid dimensions and scales.'));
    }
    value.z.forEach((row, i) => row.forEach((n, j) => {
      const [m, s] = value.stats[j];
      if (value.x.filter((x, q) => Math.abs(x - m[q]) > (1 + i / 4) * s[q]).length !== n) {
        throw Error(tr('Проверьте правило отбора и сетку порогов.', 'Check the flag rule and threshold grid.'));
      }
    }));
    models.grid.custom = rows.get('samples').area.value !== lesson.cells.samples;
    models.grid.source = value;
  }
  if (id === 'wave') {
    if (!matrix(value?.lines, 81, 201)) throw Error(tr('Ожидается 81 сечение по 201 точке.', 'Expected 81 sections of 201 points.'));
    models.wave.source = waveData(value.lines);
  }
  if (models[id] && Object.hasOwn(models, id)) {
    rows.get(id).visual.hidden = false;
    charts[id]();
  }
}

function feedback(value) {
  if (typeof value?.prediction !== 'boolean' || typeof value.rises !== 'boolean') {
    return tr('Запишите свой прогноз в prediction.', 'Enter your prediction in the variable prediction.');
  }
  if (value.prediction !== value.rises) {
    return tr('Проверьте один столбец counts сверху вниз. Как движутся границы?', 'Read one column of counts from top to bottom. Which way do the limits move?');
  }
  return value.rises ? tr('Проверьте изменённую формулу фильтра.', 'Check your modified filter rule.') :
    tr('Верно. При неизменном окне коридор может только расшириться или остаться прежним.',
       'Correct. For a fixed window the band can only widen or stay the same.');
}
function refresh() {
  $('status').textContent = message();
  $('runAll').disabled = active;
  $('stop').disabled = !active;
  for (const [id, row] of rows) {
    row.run.disabled = row.restore.disabled = row.area.readOnly = active;
    row.status.textContent = row.info();
    row.feedback.textContent = id === 'hypothesis' && row.valid ? feedback(row.value) : '';
  }
}

function invalidate(start) {
  for (const id of ids.slice(start)) {
    const row = rows.get(id);
    row.info = () => tr('Ожидает запуска', 'Not run');
    row.valid = false;
    row.out.textContent = '';
    row.out.classList.remove('error');
    row.visual.hidden = true;
  }
}

async function execute(target = ids.length - 1) {
  if (active) return;
  active = true;
  interrupted = false;
  // Replay from a fresh namespace so deleted definitions cannot leak into a rerun.
  kernel.stop();
  completed = 0;
  invalidate(0);
  let current = rows.get(ids[0]);
  try {
    for (let i = 0; i <= target; i++) {
      const id = ids[i];
      current = rows.get(id);
      message = () => tr('Выполняется ', 'Running ') + (i + 1) + ' / ' + ids.length;
      current.info = () => tr('Выполняется…', 'Running…');
      refresh();
      if (i === 0) await kernel.run(seed);
      const {out, value} = await kernel.run(current.area.value);
      checkResults(id, value);
      current.value = value;
      current.out.textContent = out || (value == null ? '✓' : JSON.stringify(value).slice(0, 1000));
      current.valid = true;
      const seq = ++completed;
      current.info = () => '[' + seq + '] ' + tr('Выполнено', 'Done');
    }
    message = () => tr('Готово', 'Ready') + ' · ' + ids.filter(id => rows.get(id).valid).length + ' / ' + ids.length;
  } catch (error) {
    // Drop partial mutations on failure. The next run replays any missing prerequisites.
    kernel.stop();
    invalidate(0);
    completed = 0;
    current.out.textContent = (error.out || '') + error.message;
    current.out.classList.add('error');
    current.info = () => interrupted ? tr('Остановлено', 'Stopped') : tr('Ошибка', 'Error');
    message = () => tr('Ядро сброшено. Повторите запуск.', 'Kernel reset. Run again.');
  } finally {
    active = false;
    refresh();
  }
}

function exportBook() {
  const cells = [];
  function add(type, source) {
    const cell = {cell_type: type, metadata: {}, source};
    if (type === 'code') Object.assign(cell, {outputs: [], execution_count: null});
    cells.push(cell);
  }
  add('markdown', '# ' + $('intro').querySelector('h1').textContent + '\n\n' +
    tr('Синтетические свечи OHLC. Выполните ячейки сверху вниз. Интерактивные графики доступны в HTML.',
       'Synthetic OHLC candles. Run the cells in order. Interactive charts are available in the HTML.'));
  add('code', seed);
  for (const [id, row] of rows) {
    const title = chapters()[id][0];
    const clone = row.description.cloneNode(true);
    for (const math of clone.querySelectorAll('.katex')) {
      const tex = math.querySelector('annotation').textContent;
      math.replaceWith((math.parentNode.classList.contains('katex-display') ? '\n\n$$' + tex + '$$\n\n' : '$' + tex + '$'));
    }
    clone.querySelectorAll('code').forEach(el => el.replaceWith('`' + el.textContent + '`'));
    add('markdown', '## ' + title + '\n\n' + clone.textContent.trim());
    add('code', row.area.value);
  }
  const metadata = {kernelspec: {name: 'python3', language: 'python', display_name: 'Python 3'}};
  download('Hampel-Study.ipynb', JSON.stringify({nbformat: 4, nbformat_minor: 4, metadata, cells}, null, 2),
    'application/x-ipynb+json');
}

ids.forEach((id, i) => {
  const box = document.createElement('section');
  box.id = id;
  box.className = 'chapter';
  box.innerHTML = `<h2></h2><div class="explain"></div>
    <div class="cell"><div class="row"><div class="tools"><button class="run"></button><span class="state"></span></div>
    <button class="restore"></button></div><textarea wrap="off" spellcheck="false" autocapitalize="off" autocomplete="off"></textarea>
    <pre class="out"></pre><div class="feedback"></div></div><div class="visual" hidden></div>`;
  $('cells').append(box);
  const el = selector => box.querySelector(selector);
  const row = {
    heading: el('h2'), description: el('.explain'), area: el('textarea'), restore: el('.restore'),
    run: el('.run'), status: el('.state'), out: el('.out'), feedback: el('.feedback'), visual: el('.visual')
  };
  rows.set(id, row);
  if (models[id]) charts[id] = chartPanel(row.visual, models[id]);
  row.area.value = lesson.cells[id];
  row.area.rows = row.area.value.split('\n').length;
  row.run.onclick = () => execute(i);
  row.area.oninput = () => {
    invalidate(i);
    message = () => tr('Код изменён', 'Code changed');
    refresh();
  };
  row.area.onkeydown = event => {
    if (event.key === 'Enter' && (event.shiftKey || event.ctrlKey)) {
      event.preventDefault();
      execute(i);
    }
  };
  row.restore.onclick = () => {
    if (row.area.value === lesson.cells[id]) return;
    if (!confirm(tr('Вернуть исходный код этой ячейки?', 'Restore the initial code for this cell?'))) return;
    row.area.value = lesson.cells[id];
    row.area.oninput();
  };
});
$('runAll').onclick = () => execute();
$('stop').onclick = () => { interrupted = true; kernel.stop(); };
$('save').onclick = exportBook;
handlers.add(() => {
  const title = tr('Фильтр Хампеля на Python', 'The Hampel filter in Python');
  document.title = title + ' · Fuzzy Technologies Academy';
  const content = chapters();
  $('intro').innerHTML = `<div class="eyebrow">${tr('Лабораторная тетрадь', 'Lab notebook')} / Python · Pyodide</div>
    <h1>${title}</h1>
    <p>${tr('У свечи № 67 тень длиной 4,46 пункта. Почему один фильтр пропускает её, а другой отмечает как выброс? Измените код в ячейке 3 и проверьте сами.',
    'Candle #67 has a 4.46-point wick. Why does one setting flag it while another lets it pass? Edit cell 3 to find out.')}</p>
    <nav>${ids.map((id, i) => `<a href="#${id}">0${i + 1} ${content[id][0]}</a>`).join('')}</nav>
    <details><summary>${tr('Как работать с тетрадью', 'How to use this notebook')}</summary>
    <p>${tr('Python работает в браузере без сети. Ячейки делят переменные. Shift + Enter выполняет код с первой ячейки до выбранной включительно. После правок результаты ниже сбрасываются. «Запустить всё» начинает расчёт с чистого листа. На одну ячейку отведено 15 секунд.',
      'Python runs offline in the browser. Cells share variables. Shift + Enter runs cells from the first through the selected one. Edits invalidate later results. Run all starts a fresh session. Each cell has a 15-second limit.')}</p>
    <p>${tr('Доступна стандартная библиотека Python. Графики строятся по переменной result. Сохраните изменения перед закрытием страницы. Экспорт в Jupyter включает код, данные и пояснения. Интерактивные панели остаются в HTML.',
      'Use the Python standard library. The plots read the result variable. Save changes before closing the page. Jupyter export includes the code, data and explanations. The interactive panels stay in the HTML.')}</p>
    <button class="csv"></button></details>`;
  csvButton($('intro').querySelector('.csv'));
  $('runAll').textContent = tr('▶ Запустить всё', '▶ Run all');
  $('stop').textContent = tr('■ Стоп', '■ Stop');
  $('save').textContent = tr('↓ Скачать .ipynb', '↓ Save .ipynb');
  ids.forEach((id, i) => {
    const row = rows.get(id);
    const [label, description, math] = content[id];
    row.heading.innerHTML = `<b>0${i + 1}</b> ${label}`;
    row.description.innerHTML = '<p>' + description + '</p>' + math;
    row.area.setAttribute('aria-label', label + ' · Python');
    row.run.textContent = tr('▶ Запустить', '▶ Run');
    row.restore.textContent = tr('Исходный код', 'Restore code');
  });
  $('summary').innerHTML = `<h2>${tr('Самостоятельная работа', 'Try it yourself')}</h2>
    <p>${tr('В первой ячейке измерьте тело свечи вместо тени. Замените выражение внутри <code>round</code> на <code>abs(close - opening)</code> и запустите всё. Как изменилась карта выбросов?',
    'Measure the candle body in cell 1. Replace the expression inside <code>round</code> with <code>abs(close - opening)</code> and run all. What changed on the surface?')}</p>
    <details><summary>${tr('Сверить результаты исходного опыта', 'Check the original results')}</summary>
      <p>${tr('При пороге 3 окна 5, 45 и 75 дают 6, 1 и 5 выбросов. Для свечи № 67 верхняя граница снижается с 5,426 до 4,351 пункта. Одна и та же тень оказывается по разные стороны границы.',
      'At threshold 3, windows 5, 45 and 75 flag 6, 1 and 5 outliers. The upper limit for candle #67 drops from 5.426 to 4.351 points. The same wick now lies outside the band.')}</p>
      <p>${tr('После удвоения частоты первый положительный ноль центрального сечения смещается с 1 до 0,5.',
      'After doubling the frequency the first positive zero of the central section moves from 1 to 0.5.')}</p>
    </details>`;
  refresh();
});
invalidate(0);
chromeText();
execute();
