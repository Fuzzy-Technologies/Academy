'use strict';

// Render text only. Image fetches, raw HTML and third-party embeds are disabled.
const prose = window.markdownit({html:false,linkify:false,typographer:false})
  .disable(['image','autolink']);
prose.validateLink = href => /^https:\/\/[^\s]+$/i.test(href);
function typeset(source,displayMode) {
  try {
    const markup = window.katex.renderToString(source,{
      displayMode,output:'mathml',throwOnError:true,trust:false,maxExpand:500,maxSize:20
    });
    // MathML output does not include KaTeX's HTML display wrapper.
    return displayMode ? `<span class="display-math">${markup}</span>` : markup;
  } catch {
    return '<code class="math-error">'+prose.utils.escapeHtml(source)+'</code>';
  }
}

prose.inline.ruler.before('escape','math',(state,silent)=>{
  const start = state.pos;
  const marker = ['$$','\\[','\\(','$'].find(m=>state.src.startsWith(m,start));
  if (!marker) return false;
  const close = marker === '\\[' ? '\\]' : marker === '\\(' ? '\\)' : marker;
  const begin = start+marker.length;
  let end = state.src.indexOf(close,begin);
  while (end !== -1 && state.src[end-1] === '\\') end = state.src.indexOf(close,end+1);
  if (end <= begin || end+marker.length > state.posMax) return false;
  if (!silent) {
    const token = state.push('math','math',0);
    token.content = state.src.slice(begin,end);
    token.block = marker === '$$' || marker === '\\[';
  }
  state.pos = end+marker.length;
  return true;
});
prose.renderer.rules.math = (tokens,i)=>typeset(tokens[i].content,tokens[i].block);

function markdown(text) {
  return '<div class="prose">'+prose.render(text)+'</div>';
}

// The same half-open windows feed the accessible table and the grouped view.
function bins(times,end,width) {
  return Array.from({length:end/width},(_,i)=>
    times.filter(v=>i*width<=v && v<(i+1)*width).length);
}

function lightLog(data,image) {
  const {seconds,window:width,records} = data;
  const rows = Object.entries(records);
  const number = n=>localNumber(String(n));
  const unit = t('s','с');
  const times = v=>v.map(number).join(' · ');
  const stamps = rows.map(([key,v])=>`<span><b>${escapeText(key)}</b> ${times(v)} ${unit}</span>`).join('');
  const head = Array.from({length:seconds/width},(_,i)=>
    `<th scope="col">${number(i*width)}–${number((i+1)*width)}</th>`).join('');
  const body = rows.map(([key,v])=>`<tr><th scope="row">${escapeText(key)}</th>${
    bins(v,seconds,width).map(n=>`<td>${n}</td>`).join('')}</tr>`).join('');
  const caption = t('Flashes per interval. A flash on a boundary counts toward the next interval.',
    'Число вспышек по интервалам. Вспышку на границе относим к следующему интервалу.');
  const names = rows.map(([key])=>key).join(t(' and ',' и '));
  const label = rows.length===1 ?
    t(`Chart ${names}. Each dot marks a flash. Read the pause between flashes along the time axis.`,
      `График ${names}. Точки отмечают вспышки. По расстоянию между ними можно измерить паузу в секундах.`) :
    t(`Charts ${names} use the same time scale. Each dot marks a flash.`,
      `На графиках ${names} одинаковая шкала времени. Каждая точка отмечает одну вспышку.`);
  return `<div class="light-log">
    <div class="log-strip"><span>${t('Flash times','Время вспышек')}</span><span>${t('Example','Пример')} · 0–${seconds} ${unit}</span></div>
    ${figure(image,label)}
    <div class="stamps">${stamps}</div>
    <details class="pulse-table"${width===2.5?' open':''}>
      <summary>${t('Counts by interval','Число вспышек по интервалам')} · ${number(width)} ${unit}</summary>
      <table><caption>${caption}</caption>
        <thead><tr><th scope="col">${t('Log','№')}</th>${head}</tr></thead><tbody>${body}</tbody></table>
    </details></div>`;
}

function lightFacts(open=false) {
  const ref = (slug,body)=>`<a href="https://www.trinityhouse.co.uk/${slug}" target="_blank" rel="noopener noreferrer">${body} ↗</a>`;
  const light = 'lighthouses-and-lightvessels/';
  const cards = `<div class="light-cards">
    <div><strong>${t('Eddystone','Эддистон')} · <span>Fl (2) 10s</span></strong>
      ${t('The tower flashes twice in quick succession. The pair repeats every ten seconds.',
        'На башне огонь вспыхивает дважды с короткой паузой. Пара повторяется каждые десять секунд.')}</div>
    <div><strong>${t('Greenwich','Гринвич')} · <span>Fl 5s</span></strong>
      ${t('The light on the ship flashes once every five seconds.',
        'На судне огонь вспыхивает равномерно, раз в пять секунд.')}</div></div>`;
  return `${open?cards:''}<details class="light-facts">
    <summary>${t('How do sailors tell the lights apart at night?', 'Как моряки различают маяки ночью?')}</summary>
    <p>${t('At night you can see a light long before you can make out a tower or a ship. Sailors time the flashes and compare the rhythm with the one marked on a nautical chart. Fl means flashing.',
      'Ночью с палубы уже виден огонь, хотя башню или судно ещё трудно разглядеть. Моряки засекают время между вспышками и сверяют ритм с обозначением на морской карте. Буквы Fl означают, что огонь даёт вспышки.')}</p>
    ${open?'':cards}
    <p>${t('Look for a long pause after every second flash. That’s how you can pick out the tower in this pair of charts.',
      'Чтобы найти Эддистон, посмотрите, на каком графике длинная пауза отделяет одну пару вспышек от другой.')}</p>
    <p>${t('These flash patterns come from','Ритмы обоих маяков взяты из справочника')}
      ${ref('about-us/trinity-house-faq/why-are-lighthouses-different-colours-and-heights','Trinity House')}.
      ${t('We chose the exact times for this exercise.','Точное время вспышек мы подобрали для учебного примера.')}</p>
    <details><summary>${t('More about the two lights and their optics', 'О маяках и их оптике')}</summary>
      <p>${ref(light+'eddystone-lighthouse',t('Eddystone Lighthouse','Маяк Эддистон'))}
        ${t('was built in 1882. It was the fourth lighthouse on these rocks.',
          'построили в 1882 году. Это четвёртая башня на этих скалах.')}
        ${ref(light+'greenwich-lightvessel',t('Greenwich','Плавучий маяк «Гринвич»'))}
        ${t('is a ship stationed in the English Channel off Sussex.',
          'стоит в Ла-Манше у побережья Суссекса.')}</p>
      <p>${t('On some lighthouses,','На некоторых маяках')}
        ${ref('about-us/a-to-z-of-trinity-house/optics',t('the optics rotate','вращается оптика'))}.
        ${t('You see a brief flash each time the beam sweeps past you.',
          'Когда луч проходит мимо наблюдателя, тот видит короткую вспышку.')}</p>
    </details></details>`;
}

function lighthousePicture() {
  return figure('/lumen.svg',t('Eddystone Lighthouse on the rocks to the left and the Greenwich lightvessel to the right.',
    'Слева на скалах стоит маяк Эддистон, справа на якоре — плавучий маяк «Гринвич».'));
}

function postcard(tower,ship) {
  return `<div class="postcard">
    <div class="log-strip">LUMEN · ${t('Maritime museum','Морской музей')} <span>№ 02</span></div>
    ${lighthousePicture()}
    <div class="light-labels"><b>${escapeText(tower)} · ${t('Eddystone','Эддистон')}</b><b>${escapeText(ship)} · ${t('Greenwich','Гринвич')}</b></div>
    <p>${t('Both lights average two flashes per ten seconds. Eddystone flashes in pairs and Greenwich flashes at regular five-second intervals.',
      'В среднем оба маяка дают по две вспышки за десять секунд. Эддистон вспыхивает парами, а «Гринвич» — равномерно, раз в пять секунд.')}</p>
  </div>`;
}

function archiveNote(s) {
  if (s.id==='silence') return `<div class="light-cards">
    <div><strong>0</strong>${t('The sensor was on and detected no flashes.','Датчик работал и не заметил ни одной вспышки.')}</div>
    <div><strong>?</strong>${t('The sensor made no recording. The count is unknown.','Записи нет. Сколько было вспышек, неизвестно.')}</div></div>`;
  if (s.id==='fractions') return `<details class="reveal">
    <summary>${t('Which chart belongs to each light?','Какой маяк показан на графике A, а какой на B?')}</summary>
    <p>${t('In these first 10 seconds, each chart shows just one gap between flashes. On A it lasts 2 seconds, on B it lasts 5.',
      'За первые 10 секунд на каждом графике видна только одна пауза между вспышками. На графике A она длится 2 секунды, на графике B — 5 секунд.')}</p>
    <p>${t('Compare the full','Сравните')} <a href="${route(course,course.steps[0])}">${t(
      '20-second charts in the first lesson','графики за все 20 секунд в первом уроке')}</a>${t(
      '. On A the gaps last 2, 8 and 2 seconds. The long pause separates two pairs of flashes. On B all three gaps last 5 seconds.',
      '. На графике A паузы длятся 2, 8 и 2 секунды. Длинная пауза разделяет две пары вспышек. На графике B все три паузы длятся по 5 секунд.')}</p>
    ${postcard('A','B')}
    <small>${t('Next you’ll check your calculations in Python. The exam uses new charts.','Дальше вы проверите расчёты на Python. На экзамене будут другие графики.')}</small></details>`;
  return '';
}
