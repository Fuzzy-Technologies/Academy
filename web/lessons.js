'use strict';

// Render text only. Image fetches, raw HTML and third-party embeds are disabled.
const prose = window.markdownit({html:false,linkify:false,typographer:false})
  .disable(['image','autolink']);
prose.validateLink = href => /^https:\/\/[^\s]+$/i.test(href);
function typeset(source,displayMode) {
  try {
    return window.katex.renderToString(source,{
      displayMode,output:'mathml',throwOnError:true,trust:false,maxExpand:500,maxSize:20
    });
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

function lightLog(data,image,compact=false) {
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
  const caption = t('Flashes per window in seconds · left edge included, right edge excluded',
    'Вспышки по окнам в секундах · левая граница входит, правая нет');
  const label = t('Illustrative times, in seconds','Учебные отметки времени в секундах');
  const chart = `<img src="${escapeText(image)}" alt="${label}">`;
  return `<div class="light-log">
    <div class="log-strip"><span>LUMEN / ${t('Log','Журнал')}</span><span>${t('Model','Модель')} · [0, ${seconds}) ${unit}</span></div>
    ${compact?chart:`<button class="article-lightbox-trigger" type="button" aria-label="${t('Enlarge','Увеличить')}">${chart}</button>`}
    <div class="stamps">${stamps}</div>
    <details class="pulse-table"${width===2.5?' open':''}>
      <summary>${t('Flashes by window','Вспышки по окнам')} · ${number(width)} ${unit}</summary>
      <table><caption>${caption}</caption>
        <thead><tr><th scope="col">${t('Log','№')}</th>${head}</tr></thead><tbody>${body}</tbody></table>
    </details></div>`;
}

function lightFacts(open=false) {
  const ref = (slug,body)=>`<a href="https://www.trinityhouse.co.uk/${slug}" target="_blank" rel="noopener noreferrer">${body} ↗</a>`;
  const light = 'lighthouses-and-lightvessels/';
  const cards = `<div class="light-cards">
    <div><strong>${t('Eddystone','Эддистон')} · Fl (2) 10s</strong>
      ${t('Two flashes per 10-second cycle.','Пара вспышек за цикл в 10 секунд.')}</div>
    <div><strong>Greenwich · Fl 5s</strong>
      ${t('One flash every 5 seconds.','Одна вспышка каждые 5 секунд.')}</div></div>`;
  return `${open?cards:''}<details class="light-facts">
    <summary>${t('Field guide · the two lights','Справка о двух маяках')}</summary>
    ${open?'':cards}
    <p>${ref(light+'eddystone-lighthouse',t('Eddystone','Эддистон'))}
    ${t('The tower built in 1882 was the fourth on these rocks.','Башня 1882 года стала четвёртым маяком на этих скалах.')}</p>
    <p>${ref(light+'greenwich-lightvessel','Greenwich')}
    ${t('This light is on a ship in the English Channel off Sussex.','Это судно в Ла-Манше у берегов Суссекса.')}</p>
    <p>${ref('about-us/a-to-z-of-trinity-house/optics',t('Optics','Оптика'))}
    ${t('At some lights the optics rotate. A passing beam looks like a flash.',
      'На некоторых маяках оптика вращается. Когда луч проходит мимо наблюдателя, видна вспышка.')}</p>
    <p>${t('Only these two exhibits are in play. Times, phase and spacing inside each pair are invented. The light patterns come from',
      'Выбираем только из этих двух экспонатов. Секунды, фаза и интервал внутри пары придуманы. Характеристики огней приводит')}
      ${ref('about-us/trinity-house-faq/why-are-lighthouses-different-colours-and-heights','Trinity House')}</p>
    </details>`;
}

function postcard(tower,ship) {
  return `<div class="postcard">
    <div class="log-strip">LUMEN · ${t('Island archive','Островной архив')} <span>№ 02</span></div>
    <img src="/lumen.svg" alt="${t('Left, a tower on rocks. Right, a red lightvessel.',
      'Слева башня на скалах, справа красный плавучий маяк.')}">
    <div class="light-labels"><b>${escapeText(tower)} · ${t('Eddystone','Эддистон')}</b><b>${escapeText(ship)} · Greenwich</b></div>
    <p>${t('Both lights average two flashes per ten seconds. Only one flashes in pairs.',
      'Оба маяка дают в среднем две вспышки за десять секунд. Только на одной записи они идут парами.')}</p>
  </div>`;
}

function archiveNote(s) {
  if (s.id==='silence') return `<div class="light-cards">
    <div><strong>0</strong>${t('Watched, no light','Наблюдали, света нет')}</div>
    <div><strong>?</strong>${t('No recording','Нет записи')}</div></div>`;
  if (s.id==='fractions') return `<details class="reveal">
    <summary>${t('Short tour · A and B','Разгадка A и B без Python')}</summary>
    <p>${t('A flashes in pairs, two seconds apart. B keeps a steady five-second beat.',
      'На A вспышки идут парами через две секунды. На B интервал всегда пять секунд.')}</p>
    ${postcard('A','B')}
    <small>${t('Preview only. Labs and the exam use separate checks.','Только просмотр. Для зачёта пройдите практикумы и экзамен.')}</small></details>`;
  return '';
}
