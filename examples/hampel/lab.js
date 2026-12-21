'use strict';

// This compact version computes all 612 grid values directly from the OHLC fixture.
function grid() {
  const x = lesson.candles.map(([o, h, , c]) => Math.round((h - Math.max(o, c)) * 100) / 100);
  const median = values => values.sort((a, b) => a - b)[(values.length - 1) / 2];
  const stats = Array.from({length: 36}, (_, j) => {
    const w = 5 + j * 2;
    const samples = x.map((_, i) => {
      const first = Math.min(x.length - w, Math.max(0, i - (w - 1) / 2));
      return x.slice(first, first + w);
    });
    const m = samples.map(median);
    return [m, samples.map((row, i) => 1.4826 * median(row.map(v => Math.abs(v - m[i]))))];
  });
  const z = Array.from({length: 17}, (_, t) => stats.map(([m, s]) =>
    x.filter((v, i) => Math.abs(v - m[i]) > (1 + t / 4) * s[i]).length));
  return {x, stats, z};
}

function sections() {
  return waveData(Array.from({length: 81}, (_, j) => Array.from({length: 201}, (_, i) => {
    const u = Math.PI * Math.hypot((i - 100) / 25, (j - 40) / 10);
    return u ? Math.sin(u) / u : 1;
  })));
}

const labs = {hampel: model('hampel'), wave: model('wave')};
labs.hampel.source = grid();
labs.wave.source = sections();
let selected = 'hampel';
for (const state of Object.values(labs)) {
  const host = $(state.mode);
  host.innerHTML = '<div class="visual"></div><div class="study"></div>';
  chartPanel(host.firstChild, state);
  state.answer = null;
}

function challenge(state) {
  const wave = state.mode === 'wave';
  const options = wave ? [tr('Совпадёт', 'Unchanged'), tr('Сместится', 'Shifted'), tr('Перевернётся', 'Flipped')] :
    [tr('Меньше', 'Fewer'), tr('Столько же', 'The same'), tr('Больше', 'More')];
  const copy = wave ? [
    tr('Правильно. В расстояние входит квадрат координаты. Плоскости разные, но профили совпадают.',
       'Correct. The distance uses the square of the coordinate. The planes differ but the profiles match.'),
    tr('Проверьте высоту при одном и том же значении ', 'Compare heights at the same value of ') + formula('x=' + num(.5, 1)) + '.',
    tr('Поменялся знак координаты плоскости. Изменился ли знак высоты?', 'The coordinate changed sign. Did the height change sign?')
  ] : [
    tr('Расширение окна и увеличение порога действуют по-разному. Сравните счётчики над графиком.',
       'A wider window and a higher threshold have different effects. Compare the counts above the plot.'),
    tr('У свечи № 67 длина тени та же. Сравните верхние границы для двух окон.',
       'The wick of candle #67 did not change. Compare the upper limits of the two bands.'),
    tr('Верно. Вместо одного выброса фильтр нашёл пять. Новое окно изменило и медиану, и разброс.',
       'Correct. The count rose from one to five. A different window changed both the median and the spread.')
  ];
  const box = $(state.mode).querySelector('.study');
  box.innerHTML = `<section class="exercise"><div class="eyebrow">${tr('Самопроверка', 'Check your reasoning')}</div>
    <h2>${wave ? tr('Изменится ли профиль?', 'Will the profile change?') : tr('Как изменится число выбросов?', 'How will the outlier count change?')}</h2>
    <p>${wave ? tr('Сравните сечения ', 'Compare sections at ') + formula('c=1') + tr(' и ', ' and ') + formula('c=-1') :
      tr('Оставьте ', 'Keep ') + formula('k=3') + tr(' и увеличьте окно с 45 до 75 свечей', ' and increase the window from 45 to 75 candles')}.</p>
    <div class="tools">${options.map((v, i) => `<button data-choice="${i}">${v}</button>`).join('')}</div>
    <div class="feedback" role="status"></div></section>
    <section class="theory">${wave ? waveMethod() : filterMethod()}
    <details><summary>${tr('Разобрать код на Python', 'Inspect the Python code')}</summary><pre></pre></details>
    <button class="next"></button></section>`;
  const buttons = box.querySelectorAll('[data-choice]');
  const reveal = () => {
    buttons.forEach((b, i) => b.setAttribute('aria-pressed', state.answer === i));
    if (state.answer === null) return;
    const feedback = box.querySelector('.feedback');
    feedback.classList.toggle('success', state.answer === (wave ? 0 : 2));
    feedback.innerHTML = copy[state.answer];
  };
  buttons.forEach((b, i) => b.onclick = () => { state.answer = i; reveal(); });
  reveal();
  const {samples, filter, compare} = lesson.cells;
  box.querySelector('pre').textContent = wave ? lesson.cells.wave :
    `candles = ${JSON.stringify(lesson.candles).replaceAll('],[', '],\n           [')}\n\n${samples}\n\n${filter}\n\n${compare}`;
  const next = box.querySelector('.next');
  next.textContent = wave ? tr('← Вернуться к свечам', '← Back to candles') : tr('Дальше · Сечение волны →', 'Next · Wave section →');
  next.onclick = () => { choose(wave ? 'hampel' : 'wave'); window.scrollTo(0, 0); };
  if (!wave) csvButton(box.querySelector('.csv'));
}
function filterMethod() {
  const x = formula('x_i'), w = formula('W_i');
  return `<h2>${tr('Как фильтр принимает решение', 'How the filter decides')}</h2>
  <p>${tr(`Верхняя тень ${x} измеряет расстояние от верхней границы тела свечи до максимума цены. Из максимума вычитаем большую из двух цен — открытия и закрытия.`,
    `The upper wick ${x} is the distance from the candle body to the high. Subtract the larger of the open and close from the high.`)}</p>
  ${block('x_i=H_i-\\max(O_i,C_i)')}
  <p>${tr(`Для каждой свечи возьмём окно ${w} с самой свечой в центре. На краях сдвинем окно внутрь ряда. Найдём медиану окна, затем медиану абсолютных отклонений от неё.`,
    `Center a window ${w} on each candle. Shift it inward near either edge. Find the window median, then the median absolute deviation from it.`)}</p>
  ${rules()}
  <p>${tr('Последнее неравенство отмечает выброс. Точка на самой границе остаётся внутри коридора. Если разброс равен нулю, выделяется любое отличие от медианы.',
    'The last inequality flags an outlier. A point on the boundary stays inside. If the spread is zero, every departure from the median is flagged.')}</p>
  <details><summary>${tr('Почему меняется решение по свече № 67?', 'Why does the decision for candle #67 change?')}</summary>
    <p>${tr('Её тень равна 4,46 пункта. При окне 5 верхняя граница равна 5,426, а при окне 75 она опускается до 4,351. Изменились наблюдения, с которыми мы сравнили свечу.',
      'Its wick measures 4.46 points. With five candles the upper limit is 5.426. With 75 it drops to 4.351. The comparison set changed.')}</p>
    <p>${tr('Каждая вершина поверхности показывает число выбросов для одной из 612 пар настроек. Между вершинами значения соединены для наглядности. Меньше меток ещё не означает более точное обнаружение.',
      'Each vertex represents one of 612 settings. The surface joins them for readability. Fewer flags alone do not imply better detection.')}</p>
  </details><button class="csv"></button>`;
}

function waveMethod() {
  return `<h2>${tr('От двух переменных к одной', 'From two variables to one')}</h2>${radial()}
  <p>${tr('В центре получаем единицу по непрерывности. Зафиксируем вторую координату и подставим ',
           'The continuous extension at the center equals one. Fix the second coordinate at ')}${formula('y=c')}.</p>
  ${block(String.raw`r(x,c)=\sqrt{x^2+c^2}`)}
  <p>${tr('Сравните высоту в центре при ', 'Compare the height at the center for ')}${formula('c=0')}
   ${tr('и', 'and')} ${formula('c=1')}. ${tr('Затем найдите другое сечение, в котором функция тоже равна нулю при ', 'Now find another section with a value of zero at ')}${formula('x=0')}.</p>
  <details><summary>${tr('Проверить рассуждение', 'Check the reasoning')}</summary>
  <p>${tr('Подойдёт любое ненулевое целое значение ползунка. Тогда радиус в этой точке тоже целый, а синус обращается в ноль.',
    'Any nonzero integer on the slider works. The radius is then an integer at this point, so the sine vanishes.')}</p></details>`;
}

function choose(id) {
  selected = id;
  const wave = id === 'wave';
  for (const key of Object.keys(labs)) {
    $(key).hidden = key !== id;
    $('tab-' + key).setAttribute('aria-pressed', key === id);
  }
  const title = wave ? tr('Как выглядит сечение волны?', 'What does a slice of a wave look like?') :
    tr('Когда свеча становится выбросом?', 'When is a candle an outlier?');
  document.title = title + ' · Fuzzy Technologies Academy';
  $('intro').innerHTML = `<div class="eyebrow">${tr('Интерактивная лаборатория', 'Interactive lab')} / 0${wave ? 2 : 1}</div>
    <h1>${title}</h1><p>${wave ? tr('Перемещайте плоскость ', 'Move the plane ') + formula('y=c') +
      tr('. Выберите точку на графике и найдите её на поверхности.', '. Pick a point on the curve and find it on the surface.') :
      tr('Длина тени свечи № 67 равна 4,46 пункта. Сравните окна на 5 и 75 свечей. Почему решение фильтра меняется?',
      'Candle #67 has a 4.46-point wick. Compare windows of 5 and 75 candles. Why does the decision change?')}</p>`;
}

handlers.add(() => {
  $('switcher').innerHTML = `<button id="tab-hampel">01 · ${tr('Фильтр Хампеля', 'Hampel filter')}</button>
    <button id="tab-wave">02 · ${tr('Сечение поверхности', 'Surface section')}</button>`;
  for (const state of Object.values(labs)) {
    $('tab-' + state.mode).onclick = () => choose(state.mode);
    challenge(state);
  }
  choose(selected);
});
chromeText();
