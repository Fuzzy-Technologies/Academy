'use strict';
const $ = s => document.querySelector(s);
const main = $('#view'), modal = $('#modal');
const standalone = document.documentElement.hasAttribute('data-static');
const rehearsal = document.documentElement.hasAttribute('data-rehearsal');
let lang = firstLanguage();
let courses, upcoming, course, current, generation = 0, pending, stopRun;
// A language change replaces the DOM but keeps the same purchase. This marker never holds a key.
let purchaseView;
let purchaseBusy = false;
const t = (en, ru) => lang === 'ru' ? ru : en;
const escapeText = text => String(text).replace(/[&<>"']/g, x => ({
  '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
})[x]);
const tr = obj => escapeText(obj[lang]);
const done = (c,s) => historicalMark(c,s.id) && (!versionedExam(c,s) ||
  currentPass(c,Number(academyStorage.getItem('exam-version-'+c.id))));
let localCertificate = false;
const hasCertificate = c => localCertificate && c.id==='zero' && c.access==='demo' && !standalone;
const workKey = (c,version=c.assessment_version) => `certificate-work-${c.id}-${version}`;
function savedWork(c) {
  try {
    const stored = academyStorage.getItem(workKey(c)) ??
      (acceptsPreviousWork(c) ? academyStorage.getItem(workKey(c,2)) : null);
    const data = JSON.parse(stored);
    if (data?.work && typeof data.work==='object' && !Array.isArray(data.work)) return data;
  } catch { /* Older progress has marks only. Keep the marks and allow a fresh check. */ }
  return {work:{}};
}
function mark(s,evidence) {
  const alreadyDone = done(course,s);
  const key = 'first-completion-'+course.id;
  if (academyStorage.getItem(key) === null) {
    // Freeze the old evidence before adding a mark from this edition.
    academyStorage.setItem(key,JSON.stringify(firstCompletion(course)));
  }
  const prior = complete(course);
  academyStorage.setItem(`done-${course.id}-${s.id}`, '1');
  if (versionedExam(course,s)) academyStorage.setItem('exam-version-'+course.id,String(course.assessment_version));
  if (!prior && complete(course) && !firstCompletion(course)) {
    academyStorage.setItem(key,JSON.stringify({
      content_version:course.content_version ?? 1,assessment_version:course.assessment_version ?? 1
    }));
  }
  if (hasCertificate(course)) {
    const data = savedWork(course);
    if (evidence!==undefined) data.work[s.id] = evidence;
    if (complete(course) && !data.lang) data.lang = lang;
    academyStorage.setItem(workKey(course),JSON.stringify(data));
  }
  if (!alreadyDone) updateProgress();
}
const route = (c, s) => `#${c.id}/${s.id}`;
const kind = step => step.lecture ? t('Lecture','Лекция') :
  step.scope==='period' ? t('Period test','Тест по периоду') : ({
  lesson:t('Lesson','Урок'), lab:t('Python lab','Практикум Python'), exam:t('Final exam','Экзамен')
})[step.kind];
const warning = c => c.access==='demo' ?
  `<span class="demo">${t('Please don’t buy this demo course.',
    'Пожалуйста, не покупайте этот демо-курс.')}</span> ` : '';
const localNumber = value => lang==='ru' ? value.replace('.',',') : value;
const money = c => c.access==='free' ? t('Free','Бесплатно') : c.access==='demo' ?
  t('Demo · no charge','Демо · без списаний') : `${Number(c.price)} ₽`;
const simple = (text, id) => `<button type="button" class="sub" id="${id}">${text}</button>`;

const link = (c, s, label) => `<a class="btn" ${stepTarget(c,s)}>${label} <span>→</span></a>`;

async function get(url, data, signal) {
  if (standalone && (data !== undefined || url.startsWith('/api/'))) throw Error('Static build');
  const options = data === undefined ? {signal} : {
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)
  };
  if (data !== undefined && (url.endsWith('/order') || url.endsWith('/status')) && AbortSignal.timeout) {
    options.signal = AbortSignal.timeout(15000);
  }
  const response = await fetch(url,options);
  if (!response.ok) throw Error(String(response.status));
  return response;
}
async function post(action, data = {}, c = course) {
  if (standalone) return window.academyPreview(action,data,c);
  return (await get(`/api/${c.id}/${action}`,data)).json();
}
function notice(text, ok = false) {
  return `<div class="notice ${ok?'ok':''}" role="status">${text}</div>`;
}
function showDialog(content) {
  modal.innerHTML = `<button id="close" class="close plain" aria-label="${t('Close','Закрыть')}">×</button>${content}`;
  $('#close').onclick = () => modal.close();
  if (!modal.open) modal.showModal();
}
modal.onclose = () => { if (!modal.open) modal.replaceChildren(); };
function keyWarning() {
  return t('If you lose the key and all your sessions end, you will lose access to the course. The progress file cannot unlock it.',
    'Если вы потеряете ключ и все сеансы завершатся, восстановить доступ к курсу не получится. Файл прогресса не заменяет ключ.');
}
function showKey(key) {
  showDialog(`<h2>${t('Access granted','Доступ открыт')}</h2>
    <p>${t('Save your access key in a password manager. It opens this course on another device.',
          'Сохраните ключ доступа в менеджере паролей. Он откроет курс на другом устройстве.')}</p>
    <pre id="key">${escapeText(key)}</pre>
    <p class="small">${keyWarning()}</p>
    <div class="row"><button id="saved">${t('I saved the key','Ключ сохранён')}</button></div>`);
  $('#saved').onclick = () => modal.close();
}
function accessGranted(c) {
  modal.close();
  if (!current || course !== c) location.hash = route(c,nextLesson(c));
  else render();
}

async function recover(c) {
  const view = purchaseView;
  const status = await post('status',{},c);
  if (view !== purchaseView) return;
  if (status.key) return showKey(status.key);
  if (status.status === 'paid' && current && c === course) {
    const panel = $('#access-tools');
    if (panel) {
      panel.open = true;
      $('#rotate').focus();
      return;
    }
  }
  const products = courses.filter(item => item.access !== 'free' && (item.listed || item === c));
  const picker = !current && products.length > 1 ?
    `<label>${t('Course','Курс')}<select id="product">${products.map(item =>
      `<option value="${item.id}" ${item===c?'selected':''}>${tr(item.title)}</option>`).join('')}</select></label>` :
    `<p>${tr(c.title)}</p>`;
  showDialog(`<h2>${t('Restore access','Восстановить доступ')}</h2>
    ${picker}<p class="small">${t('Enter your saved key. If the course is still open on another device, you can get a new key there under Access granted.',
      'Введите сохранённый ключ. Если курс открыт на другом устройстве, получите новый ключ в разделе «Доступ открыт» на том устройстве.')}</p>
    <p class="small">${keyWarning()}</p>
    <form id="restore"><label>${t('Access key','Ключ доступа')}
    <input id="token" autocomplete="off" type="password" maxlength="43" required></label>

    <div id="issue"></div><button>${t('Restore','Восстановить')}</button></form>`);
  if ($('#product')) $('#product').onchange = e => recover(products.find(p=>p.id===e.target.value));
  $('#restore').onsubmit = async event => {
    event.preventDefault();
    try {
      await post('recover', {key:$('#token').value.trim()},c);
      accessGranted(c);
    } catch {
      if ($('#issue')) $('#issue').innerHTML = notice(t(
        'Check your key and course. If you have tried several times, wait a minute and try again.',
        'Проверьте ключ и выбранный курс. Если было несколько попыток, подождите минуту и попробуйте снова.'));
    }
  };
}
// A bookmark must pass the same ordering check as a click. A saved mark
// allows review of that step but cannot open a gap elsewhere in the course.
function firstPending(c) {
  return c.steps.find(step=>!done(c,step));
}
function inSequence(c,s) {
  return c.navigation==='free' || done(c,s) || firstPending(c)===s;
}
function canVisit(c,s) {
  return inSequence(c,s) && (!previews.has(c) || openStep(c,s));
}
function stepTarget(c,s) {
  return canVisit(c,s) ? `href="${route(c,s)}"` : 'role="link" aria-disabled="true"';
}
function stepNumber(c,s,i) {
  if (canVisit(c,s)) return done(c,s) ? '✓' : String(i+1).padStart(2,'0');
  return `<svg class="step-lock" viewBox="0 0 20 20" fill="none" stroke="currentColor"
    stroke-width="1.7" aria-hidden="true"><rect x="4" y="8" width="12" height="10" rx="2"/>
    <path d="M6 8V6a4 4 0 0 1 8 0v2M10 12v2"/></svg>`;
}
function syllabus(c,active) {
  return c.steps.map((s,i) =>
    `<a ${stepTarget(c,s)} class="step ${s === active?'current':''}" data-step="${s.id}"
      ${s===active?'aria-current="step"':''}>
      <span class="num">${stepNumber(c,s,i)}</span>
      <span><span class="meta">${c.period_titles && s.scope!=='final' ? tr(c.period_titles[s.period])+' · ' : ''}${kind(s)} · ${s.minutes} ${t('min','мин')}</span>${tr(s.title)}</span></a>`
  ).join('');
}
function complete(c) {
  const required = c.completion === 'exam' ? c.steps.filter(s => s.kind === 'exam') : c.steps;
  return required.length > 0 && required.every(s => done(c,s));
}
const completionTitle = () => t('Course completed','Курс пройден');
function certificateButton(c) {
  const panel = $('#certificate');
  if (!panel || !hasCertificate(c) || !complete(c) || panel.childElementCount) return;
  panel.innerHTML = `<button type="button" id="print-certificate">${t('Download demo certificate (PDF)',
    'Скачать демо-сертификат (PDF)')}</button><div role="status"></div>`;
  const note = panel.querySelector('[role=status]');
  const button = panel.querySelector('button');
  button.onclick = async () => {
    button.disabled = true;
    note.textContent = t('Preparing your PDF…','Готовим PDF…');
    try {
      const data = savedWork(c);
      const response = await get('/api/zero/certificate',{lang:data.lang || lang,work:data.work});
      if (response.headers.get('Content-Type')==='application/json') {
        const {missing} = await response.json();
        const steps = c.steps.filter(s=>missing.includes(s.id));
        note.innerHTML = `<p>${t('Your progress is saved. To verify these results for the certificate, repeat the following steps.',
          'Ваш прогресс сохранён. Чтобы подтвердить результаты для сертификата, пройдите ещё раз следующие шаги.')}</p>
          <div class="row">${steps.map(s=>link(c,s,tr(s.title))).join('')}</div>`;
        return;
      }
      const path = response.headers.get('X-Academy-Verification');
      if (response.headers.get('Content-Type')!=='application/pdf' || !/^\/verify\/[\w-]{43}$/.test(path)) throw Error();
      const url = URL.createObjectURL(await response.blob());
      setTimeout(()=>URL.revokeObjectURL(url),30000);
      if (!panel.isConnected) return;
      const anchor = document.createElement('a');
      anchor.download = 'academy-demo.pdf';
      anchor.href = url;
      anchor.click();
      note.innerHTML = `<p><a href="${path}" target="_blank" rel="noopener noreferrer">${
        t('Verify the certificate','Проверить сертификат')} ↗</a></p>`;
    } catch {
      note.textContent = t('Could not prepare the PDF. Check your course access and try again.',
        'Не удалось подготовить PDF. Проверьте доступ к курсу и попробуйте ещё раз.');
    } finally {
      button.disabled = false;
    }
  };
}
function updateProgress() {
  certificateButton(course);
  lessonNavigation(course,current);
  const count = course.steps.filter(s=>done(course,s)).length;
  $('#progress').textContent = (complete(course) ? completionTitle() : t('Completed','Пройдено'))+` · ${count}/${course.steps.length}`;
  $('.syllabus').innerHTML = syllabus(course,current);
}
// A public overview never requests a learner session. Use only a status already
// observed in this page, and always let the service decide access to a step.
const previews = new WeakSet();
function rememberPreview(c,status) {
  if (status==='disabled') previews.add(c);
  else previews.delete(c);
}
function openStep(c,s) {
  return c.access==='free' || Boolean(s.text) || c.open_modules?.includes(s.module);
}
function previewNext(c) {
  return c.steps.find(s=>canVisit(c,s) && !done(c,s));
}
function nextLesson(c) {
  if (previews.has(c)) return previewNext(c) || c.steps.find(s=>openStep(c,s)) || c.steps[0];
  return complete(c) ? c.steps[0] : firstPending(c) || c.steps[0];
}
function cover(c,preview=false) {
  return `<span class="cover">
    <img class="article-preview-image" src="/${c.cover}.svg" width="600" height="355" alt="${tr(c.title)}">
    ${preview ? `<span class="corner"><span class="ribbon">${t('Under construction','В разработке')}</span></span>` : ''}
  </span>`;
}
function previewCard(c) {
  const url = '#preview/'+c.id;
  return `<article class="article-feed-item hero upcoming">
    <a class="article-preview-link" href="${url}">${cover(c,true)}</a>
    <div class="article-preview-copy">
      <div class="article-preview-meta"><span>${tr(c.topic)}</span>
        ${c.free ? `<span>${t('Free','Бесплатно')}</span>` : ''}</div>
      <h2><a href="${url}">${tr(c.title)}</a></h2>
      <p>${tr(c.intro)}</p>
      <a class="article-read-more" href="${url}">${t('About the course','О курсе')}</a>
    </div>
  </article>`;
}
function previewPage(item) {
  const related = upcoming.find(c=>c.id === item.related);
  return `<article class="article-content announcement">
    <p class="eyebrow">${tr(item.topic)}${item.free ? t(' · Free',' · Бесплатно') : ''}</p>
    <h1>${tr(item.title)}</h1>
    <div class="preview-summary">${cover(item,true)}
      <div><p>${tr(item.intro)}</p><p>${tr(item.description)}</p></div>
    </div>
    <h2>${t('Planned topics','План курса')}</h2>
    <ul>${item.topics.map(topic=>`<li>${tr(topic)}</li>`).join('')}</ul>
    ${related ? `<p>${t('Prerequisite','Подготовка')} · <a href="#preview/${related.id}">${tr(related.title)}</a></p>` : ''}
    ${item.journal ? `<p>${t('Journal','Журнал')} · <a href="https://history-math.org/${t('','ru/')}"
      rel="noopener" target="_blank">${t('Mathematics with Mansur','Математика с Мансур-абый')}</a></p>` : ''}
    <div class="row"><a class="btn" href="#catalog">${t('All courses','Все курсы')}</a></div>
  </article>`;
}
function banner() {
  return `<div class="team-banner-wrap">
    <button class="team-toggle" type="button" aria-describedby="team-roster" aria-controls="team-roster" aria-expanded="false">
      <img class="team-banner" src="/team.webp" width="960" height="329"
        alt="${t('Fuzzy Technologies team','Команда Fuzzy Technologies')}">
    </button>
    <div class="team-banner-tooltip" id="team-roster" role="tooltip">${t(
      'Fuzzy Technologies team · Darina — Knowledge & Engineering Practices · Eva — QA & Test Engineer · Vera — Senior Product Analyst / Product Manager · Inga — Solutions / Presales / Integration Engineer · Alice — Quant / Mathematical Research Engineer · Maria — Security / Pentest Engineer · Aina — Lab Lead / Engineering Platform & Automation Lead',
      'Команда Fuzzy Technologies · Дарина — знания и инженерные практики · Ева — QA и тестирование · Вера — продуктовая аналитика и управление продуктом · Инга — решения, пресейл и интеграции · Алиса — количественные и математические исследования · Мария — безопасность и пентест · АИна — заведующая лабораторией, инженерная платформа и автоматизация')}</div>
  </div>`;
}
function teamTooltip() {
  const button = $('.team-toggle');
  const wrap = $('.team-banner-wrap');
  const toggle = open => button.setAttribute('aria-expanded',String(open));
  wrap.onpointerenter = e => { if (e.pointerType === 'mouse') toggle(true); };
  wrap.onpointerleave = e => {
    if (e.pointerType === 'mouse' && !button.matches(':focus-visible')) toggle(false);
  };
  button.onfocus = () => { if (button.matches(':focus-visible')) toggle(true); };
  button.onblur = () => toggle(false);
  button.onclick = e => {
    if (e.detail && e.pointerType === 'mouse') toggle(true);
    else toggle(button.getAttribute('aria-expanded') !== 'true');
  };
}
document.addEventListener('keydown', e => {
  if (e.key === 'Escape') $('.team-toggle')?.setAttribute('aria-expanded','false');
});
const duration = c => c.steps.reduce((sum,s) => sum + s.minutes,0);
const courseHome = c => c.overview ? '#'+c.id : route(c,nextLesson(c));
function courseConditions(c) {
  const info = c.conditions;
  const rows = [
    [t('You will learn to','Чему научитесь'),tr(info.goal)],
    [t('Who it’s for','Для кого'),tr(info.audience)],
    [t('What you need','Что понадобится'),tr(info.prerequisites)],
    [t('Certificate','Сертификат'),hasCertificate(c) ?
      t('Complete all six steps and score 4 out of 4 on the exam to download a free PDF marked “Demo course”.',
        'Пройдите три урока и оба практикума, затем наберите 4 из 4 на экзамене. Вы сможете бесплатно скачать PDF с пометкой «Демо-курс».') :
      t('No certificate is available in this version.','В этой версии сертификат недоступен.')]
  ];
  return `<dl class="course-conditions">${rows.map(([name,value])=>`<dt>${name}</dt><dd>${value}</dd>`).join('')}</dl>`;
}
function stepAccess(c,s) {
  const open = openStep(c,s);
  const label = open ? t('Free','Бесплатно') : previews.has(c) ?
    t('Unavailable in preview','Недоступно в режиме просмотра') : t('Requires course access','Нужен доступ к курсу');
  return `<span class="step-access${open?' open':''}">${label}</span>`;
}
function previewNote() {
  return t('Checkout is disabled. Only the free steps are available.',
    'Оплата отключена. Доступны только бесплатные шаги.');
}
function reviewOpen(c) {
  return previews.has(c) && !previewNext(c) && c.steps.some(s=>openStep(c,s));
}
function overviewPage(c) {
  const completed = c.steps.filter(s=>done(c,s)).length;
  const start = reviewOpen(c) ? t('Review free steps','Повторить бесплатные шаги') :
    complete(c) ? t('Review course','Повторить курс') :
    completed ? t('Continue','Продолжить') : t('Start course','Начать курс');
  const next = nextLesson(c);
  const labs = c.steps.some(s=>s.kind==='lab');
  const hasExam = c.steps.some(s=>s.kind==='exam');
  const minutes = t('min','мин');
  const sections = {
    lesson:t('Lessons','Уроки'), lab:t('Python labs','Практикумы Python'), exam:t('Final exam','Экзамен')
  };
  const outline = c.steps.map((s,i)=>{
    const section = c.period_titles ?
      (s.scope==='final' ? `<h3>${sections.exam}</h3>` :
        s.period!==c.steps[i-1]?.period ? `<h3>${tr(c.period_titles[s.period])}</h3>` : '') :
      s.kind!==c.steps[i-1]?.kind ? `<h3>${sections[s.kind]}</h3>` : '';
    const mark = s.pass_mark;
    return `${section}<a class="outline-step" ${stepTarget(c,s)} data-step="${s.id}">
      <span class="num">${stepNumber(c,s,i)}</span>
      <div>${c.period_titles ? `<div class="meta">${kind(s)}${s.lecture?' · '+t('Pages','Страниц')+' '+s.page_count:''}</div>` : ''}
      <strong>${tr(s.title)}</strong>${s.summary?`<div>${tr(s.summary)}</div>`:''}
      ${stepAccess(c,s)}
      ${mark?`<div class="pass-mark">${t('Pass mark','Порог прохождения')} · <span>${mark.required} / ${mark.total}</span></div>`:''}</div>
      <span class="duration">${s.minutes} ${minutes}</span></a>`;
  }).join('');
  return `<article class="article-content course-overview">
    <div class="course-lead">
      <div>
        <p class="eyebrow">${tr(c.label)} · ${tr(c.topic)} · ${duration(c)} ${minutes}</p>
        <h1>${tr(c.title)}</h1>
        <p>${tr(c.overview)}</p>
        <p class="row"><a class="btn" id="begin" href="${route(c,next)}">${start}</a>
          <span class="small">${complete(c)?completionTitle():t('Completed','Пройдено')} · ${completed}/${c.steps.length}</span></p>
      </div>
      ${c.cover==='lumen' ? lighthousePicture() : cover(c)}
    </div>
    ${courseConditions(c)}
    ${hasCertificate(c) && complete(c) ? '<div id="certificate"></div>':''}
    <h2>${t('How it works','Как проходит обучение')}</h2>
    <p>${c.period_titles ? t('Turn the pages of each lecture and take the short check at the end. Each period has a test. The final exam brings the periods together.',
      'Перелистывайте страницы лекции. В конце лекции вас ждёт микротест, после каждого периода — тест по его темам. Итоговый экзамен охватывает весь курс.') :
      t('Study at your own pace. Answer a question after each lesson. If you get stuck, read the hint and try again.',
      'Учитесь в своём темпе. В конце каждого урока ответьте на вопрос. Если ошибётесь, прочитайте подсказку и попробуйте ещё раз.')}</p>
    ${labs && c.cover!=='lumen'?`<p>${t('Use a computer for the labs. Write and run Python in your browser and check the results immediately. No installation needed.',
      'Для практикумов понадобится компьютер. Пишите и запускайте код на Python прямо в браузере. Проверка автоматическая, устанавливать ничего не нужно.')}</p>`:''}
    <p>${c.completion==='exam' ? t('Pass the exam to complete the course.','Чтобы завершить курс, сдайте экзамен.') :
      t('Complete every step to finish the course.','Для завершения курса пройдите все шаги.')}
      ${hasExam?t('You can retake the exam as often as you like.','Экзамен можно пересдавать без ограничений.'):''}</p>
    ${previews.has(c) || c.access==='demo' ? `<p class="demo-info">${warning(c)}${previews.has(c) ? previewNote() :
      t('Where available, the practice checkout does not charge you.',
        'Если тестовая оплата доступна, деньги не спишутся.')}</p>` : ''}
    <p class="small">${t(
      'This browser stores your progress and drafts. Before clearing its data, use Transfer progress to save a file and keep its passphrase. Without both, you will lose all your work.',
      'Прогресс и черновики хранятся в этом браузере. Перед очисткой данных выберите «Перенести прогресс» и сохраните файл и пароль. Без них вы потеряете всю проделанную работу.')}</p>
    ${c.cover==='lumen' && c.steps[0].samples?.records ?
      lightLog(c.steps[0].samples,`/pulse-${c.id}-${c.steps[0].id}.svg`):''}
    <h2 id="outline-heading">${t('Course outline','Программа курса')}</h2>
    ${c.navigation!=='free' && !complete(c) ? `<p class="small">${t(
      'Complete each step to unlock the next one. You can revisit finished steps at any time.',
      'После каждого пройденного шага открывается следующий. К пройденным шагам можно вернуться в любой момент.')}</p>`:''}
    <nav aria-labelledby="outline-heading" class="course-outline">${outline}</nav>
  </article>`;
}
function catalog(c,status) {
  const total = duration(c);
  const started = c.steps.some(s => done(c,s));
  const next = nextLesson(c);
  const label = reviewOpen(c) ? t('Review free steps','Повторить бесплатные шаги') :
    complete(c) ? t('Review course','Повторить курс') : started ? t('Continue','Продолжить') :
    c.overview ? t('About the course','О курсе') : t('Start for free','Начать бесплатно');
  const home = courseHome(c);
  return `<article class="article-feed-item hero">
    <a class="article-preview-link" href="${home}" aria-label="${tr(c.title)}">
      ${cover(c)}</a>
    <div class="article-preview-copy">
      <div class="article-preview-meta"><span>${tr(c.label)}</span><span>${tr(c.topic)}</span>
      <span>${total} ${t('min','мин')}</span><span>${status==='disabled' ? t('Preview','Режим просмотра') :
        status==='paid'?t('Access granted','Доступ открыт'):money(c)}</span></div>
      <h2><a href="${home}">${tr(c.title)}</a></h2>
      <p>${tr(c.intro)}</p>${warning(c)}
      <a class="article-read-more" data-start href="${started?route(c,next):home}">${label} →</a>
    </div>
  </article>`;
}
function figure(url, text) {
  return `<figure class="course-figure"><button class="article-lightbox-trigger" type="button"
    aria-label="${t('Enlarge','Увеличить')} · ${escapeText(text)}">
    <img src="${escapeText(url)}" alt="${escapeText(text)}"></button><figcaption>${escapeText(text)}</figcaption></figure>`;
}
function pulseTable(samples) {
  const rows = samples.map((value,i) =>
    `<tr><th scope="row">${i+1}</th><td>${escapeText(value)}</td></tr>`).join('');
  return `<details class="pulse-table">
    <summary>${t('Read the chart as a table','Посмотреть данные в таблице')}</summary>
    <table><caption>${t('Lighthouse observation log','Журнал наблюдений за маяком')}</caption>
      <thead><tr><th scope="col">${t('Interval','Интервал')}</th>
        <th scope="col">${t('Flashes','Вспышки')}</th></tr></thead>
      <tbody>${rows}</tbody>
    </table></details>`;
}
function formula(step) {
  const expression = step.formula.replace(/(\d+)\/([1-9]\d*)/g,'\\frac{$1}{$2}');
  return typeset(lang==='ru' ? expression.replace(/(\d)\.(?=\d)/g,'$1{,}') : expression,true);
}
function previewExit() {
  const next = previewNext(course);
  if (next) return link(course,next,t('Continue for free','Продолжить бесплатно')+' · '+tr(next.title));
  return course.overview ?
    `<a class="btn" href="${courseHome(course)}">${t('Course outline','Программа курса')}</a>` :
    `<a class="btn" href="#catalog">${t('Catalog','Каталог')}</a>`;
}
function lessonNavigation(c,s) {
  const index = c.steps.indexOf(s);
  const preview = previews.has(c);
  const nav = $('#lesson-nav');
  nav.hidden = preview && !openStep(c,s);
  if (nav.hidden) return;
  // An older file can contain a passed lab with earlier steps still missing.
  // Keep that pass and point to the first gap, even if it is behind this step.
  const adjacent = c.steps.slice(index+1).find(item=>!preview || openStep(c,item));
  const pending = c.navigation==='free' ? null : firstPending(c);
  const resume = pending && done(c,s) && canVisit(c,pending) && pending!==adjacent;
  const missed = resume && c.steps.indexOf(pending)<index;
  const next = resume ? pending : adjacent;
  const previous = c.steps.slice(0,index).reverse().find(item=>item!==next && canVisit(c,item));
  const home = c.overview ? courseHome(c) : '#catalog';
  const homeTitle = c.overview ? t('Course outline','Программа курса') : t('All courses','Все курсы');
  const item = (step,forward) => {
    const locked = step && !canVisit(c,step);
    const title = step ? tr(step.title) : homeTitle;
    const label = !forward ? t('← Back','← Назад') :
      missed ? t('Missed step →','Пропущенный шаг →') :
      resume ? t('Continue course →','Продолжить курс →') : t('Next →','Далее →');
    const target = step ? stepTarget(c,step) : `href="${home}"`;
    return `<a class="article-navigation__link${forward?' article-navigation__link--next':''}" ${target}>
      <span class="article-navigation__label">${label}</span><span>${title}</span>
      ${locked?`<small>${t('Complete this step first','Сначала пройдите шаг')} · ${tr(firstPending(c).title)}</small>`:''}</a>`;
  };
  const hint = missed ? t(
    'This step counts toward your progress. Complete the earlier steps you missed to unlock new ones.',
    'Этот шаг уже зачтён. Чтобы открыть следующие, пройдите пропущенные шаги.') :
    resume ? t('You have already completed the steps in between.','Промежуточные шаги вы уже прошли.') : '';
  nav.innerHTML = (hint ? `<p class="small">${hint}</p>` : '')+item(previous,false)+item(next,true);
  if (preview && !next) nav.insertAdjacentHTML('beforeend',`<p class="small">${previewNote()}</p>`);
}
function lesson(s,data,image) {
  const q = data.quiz;
  const timed = Boolean(data.samples?.records);
  const archive = course.cover==='lumen' && timed;
  $('#body').innerHTML = `${markdown(data.text[lang])}
    ${timed ? lightLog(data.samples,image) : data.samples ? figure(image,t('Flashes per interval','Вспышки за каждый промежуток')+' · '+data.samples.join(', '))+pulseTable(data.samples) : ''}
    ${data.formula ? `<div class="formula">${formula(data)}</div>` : ''}
    ${archive && s.id==='silence'?archiveNote(s):''}
    <h2>${t('Quick check','Проверьте себя')}</h2><p>${tr(q.question)}</p>
    <form id="quiz"><div class="row${q.labels?' explained':''}">${q.options.map(value =>
      `<label class="choice"><input required type="radio" name="${q.id}" value="${escapeText(value)}">${q.labels?tr(q.labels[value]):escapeText(localNumber(value))}</label>`).join('')}</div>
    <div class="row"><button id="check">${t('Check answer','Проверить')}</button></div></form>
    <div id="feedback">${done(course,s)?notice(tr(q.why),true):''}</div>
    ${archive && s.id!=='silence'?lightFacts()+archiveNote(s):''}`;
  $('#quiz').onsubmit = event => {
    event.preventDefault();
    const answer = new FormData(event.target).get(q.id);
    const correct = answer === q.correct;
    if (correct) mark(s,answer);
    const feedback = $('#feedback');
    if (correct) feedback.innerHTML = notice(tr(q.why),true);
    else if (q.feedback && Object.hasOwn(q.feedback,answer)) {
      feedback.innerHTML = notice(tr(q.feedback[answer]))+
        `<details class="quiz-help"><summary>${t('Show a hint','Показать подсказку')}</summary>
          <p>${tr(q.hint)}</p></details>`;
    } else feedback.innerHTML = notice(tr(q.hint));
    $('#feedback').scrollIntoView({block:'nearest'});
  };
}
function validTestCheckout(checkout,c) {
  const fields = checkout?.fields;
  const names = ['MerchantLogin','OutSum','InvId','Description','IsTest','SignatureValue'];
  return c.id==='zero' && c.access==='demo' && c.price==='10.00' &&
    checkout?.url==='https://auth.robokassa.ru/Merchant/Index.aspx' &&
    fields && Object.keys(fields).length===names.length && names.every(name=>typeof fields[name]==='string') &&
    fields.IsTest==='1' && fields.OutSum===c.price && fields.Description==='Academy zero' &&
    /^\S{1,100}$/.test(fields.MerchantLogin) && /^[1-9]\d{8}$/.test(fields.InvId) &&
    /^[a-f0-9]{64}$/.test(fields.SignatureValue);
}
function checkoutForm(checkout) {
  const form = document.createElement('form');
  form.method = 'POST';
  form.action = checkout.url;
  for (const [name,value] of Object.entries(checkout.fields)) {
    const input = document.createElement('input');
    Object.assign(input,{type:'hidden',name,value});
    form.append(input);
  }
  document.body.append(form);
  form.submit();
}
function purchaseAction(button,id,action) {
  if (!button) return;
  button.disabled = purchaseBusy;
  button.onclick = async () => {
    if (purchaseBusy || button.disabled || id !== generation) return;
    purchaseBusy = true;
    $('#en').disabled = $('#ru').disabled = button.disabled = true;
    try {
      await action();
    } finally {
      purchaseBusy = false;
      $('#en').disabled = $('#ru').disabled = false;
      // Navigation can replace the controls. Keep the submitted order disabled until redirect.
      const active = $('#buy, #rotate');
      if (active && (active !== button || active.id !== 'buy')) active.disabled = false;
    }
  };
}
function locked(status,id) {
  if (status.status === 'disabled') {
    $('#body').innerHTML = warning(course) + notice(previewNote()) + `<p class="row">${previewExit()}</p>`;
    return;
  }
  const sim = status.simulator;
  const waiting = status.status === 'pending';
  // Store only a per-tab poll counter. A missing order reply must never trigger another purchase.
  const pollKey = 'payment-polls-'+course.id;
  const delays = [4000,8000,16000,32000];
  const attempted = academySession.getItem(pollKey) !== null;
  const terminal = ['failed','revoked'].includes(status.status);
  const checking = !sim && !terminal && (attempted || status.status !== 'locked');
  const manual = t('Automatic checks have ended. Check payment status manually. Do not pay again.',
    'Автоматические проверки завершены. Проверьте статус оплаты вручную. Не оплачивайте повторно.');
  const uncertain = t('Order not confirmed. Check payment status. Do not pay again.',
    'Заказ не подтверждён. Проверьте статус оплаты. Не оплачивайте повторно.');
  const waitMessage = t('Waiting for confirmation. We check automatically. Do not pay again.',
    'Ждём подтверждения. Статус обновится автоматически. Не оплачивайте повторно.');
  const failed = status.status === 'failed' || (waiting && academySession.getItem('failed') === course.id);
  const message = checking ? uncertain :
    failed ? t('Payment failed','Платёж не прошёл') :
    waiting ? t('Waiting for confirmation','Ждём подтверждения') :
    status.status === 'revoked' ? t('Access revoked','Доступ отозван') : '';
  $('#body').innerHTML = `<p>${warning(course)}${checking || (!sim && terminal) ? '' : course.access==='demo' ?
    t('Test the payment flow to unlock the labs and exam. No money will be charged.',
      'Чтобы открыть практикумы и экзамен, пройдите тестовую оплату. Деньги не спишутся.') :
    t('One payment covers all sections of this course. No account is required.',
    'В стоимость входят все разделы курса. Регистрация не нужна.')}</p>
    <span class="tag">${sim?t('Local simulator · no money','Локальный имитатор · без списаний'):t('Robokassa · test mode','Robokassa · тестовый режим')}</span>
    ${message?notice(message):''}
    <p class="small"><a target="_blank" rel="noopener" href="/offer-${lang}.html">${t('Course terms','Публичная оферта')}</a> ·
      <a target="_blank" rel="noopener" href="/refunds-${lang}.html">${t('Payment and refunds','Оплата и возврат')}</a> ·
      <a target="_blank" rel="noopener" href="/privacy-${lang}.html">${t('Privacy','Персональные данные')}</a></p>
    <div class="row">${checking ?
      `<button id="check-payment">${t('Check payment status','Проверить статус оплаты')}</button>` :
      !sim && terminal ? '' :
      waiting && sim ?
      `<button id="pay">${t('Simulate success','Подтвердить оплату')}</button>${simple(t('Simulate failure','Отклонить платёж'),'reject')}` :
      `<button id="buy">${t('Test purchase','Тестовая покупка')} · ${Number(course.price)} ₽</button>`}
    ${standalone?'':simple(t('Restore access','Восстановить доступ'),'have')}</div>
    ${standalone?'':`<p class="small">${keyWarning()}${course.access==='paid'?t(
       ' The payment service may ask for an email address or phone number for a receipt.',
       ' Для чека платёжный сервис может запросить адрес электронной почты или телефон.'):''}</p>`}`;
  if ($('#have')) $('#have').onclick = () => recover(course);
  purchaseAction($('#buy'),id,async () => {
    const owner = course;
    try {
      academySession.setItem('returnTo', location.hash);
      academySession.removeItem('failed');
      if (!sim) academySession.setItem(pollKey,String(delays.length));
      const order = await post('order',{},owner);
      if (id !== generation || owner !== course) return;
      if (sim || order.status==='paid') return render();
      if (order.status !== 'pending' || !validTestCheckout(order.checkout,owner)) throw Error('Invalid test checkout');
      academySession.setItem(pollKey,'0');
      checkoutForm(order.checkout);
    } catch {
      if (id !== generation || owner !== course) return;
      if (sim) return render();
      locked({status:'unconfirmed',simulator:false},id);
    }
  });
  for (const button of ['pay','reject']) {
    if ($('#'+button)) $('#'+button).onclick = async () => {
      await post('simulate',{success:button === 'pay'});
      render();
    };
  }
  if (checking) {
    const owner = course, view = purchaseView;
    const refresh = $('#check-payment');
    const feedback = $('#body [role="status"]');
    const schedule = (afterManual=false) => {
      const index = Number(academySession.getItem(pollKey));
      if (!delays[index]) {
        feedback.textContent = manual;
        return;
      }
      feedback.textContent = waitMessage;
      pending = setTimeout(() => {
        if (id !== generation) return;
        academySession.setItem(pollKey,String(index+1));
        check();
      },afterManual ? delays[0] : delays[index]);
    };
    const check = async (afterManual=false) => {
      if (id !== generation || refresh.disabled) return;
      clearTimeout(pending);
      refresh.disabled = true;
      let update;
      try {
        update = await post('status',{},owner);
      } catch {
        if (id !== generation) return;
        feedback.textContent = t('Payment status unavailable. Check again later. Do not pay again.',
          'Статус оплаты недоступен. Проверьте его позже. Не оплачивайте повторно.');
        refresh.disabled = false;
        return;
      }
      if (view !== purchaseView || owner !== course) return;
      if (['paid','failed','revoked','disabled'].includes(update?.status)) {
        // Never redraw a newer view. The first paid response alone contains the recovery key.
        if (id === generation) render();
        if (update.status==='paid' && update.key) showKey(update.key);
      } else if (id === generation) {
        refresh.disabled = false;
        if (update?.status==='pending') schedule(afterManual);
        else feedback.textContent = uncertain;
      }
    };
    refresh.onclick = () => check(true);
    if (waiting) schedule();
  }
}

async function loadRuntime(signal) {
  const manifest = await (await get('/runtime.json',undefined,signal)).json();
  const files = {};
  await Promise.all(Object.entries(manifest).map(async ([name,parts]) => {
    const bytes = await Promise.all(parts.map(async path => (await get('/'+path,undefined,signal)).arrayBuffer()));
    const merged = new Uint8Array(bytes.reduce((size,b)=>size+b.byteLength,0));
    let offset = 0;
    for (const part of bytes) {
      merged.set(new Uint8Array(part),offset);
      offset += part.byteLength;
    }
    files[name] = merged.buffer;
  }));
  return files;
}
async function runPython(code, spec, signal, running) {
  const files = await loadRuntime(signal);
  signal.throwIfAborted();
  const tests = spec.examples;
  return new Promise(resolve => {
    const frame = document.createElement('iframe');
    frame.setAttribute('sandbox','allow-scripts');
    const channel = new MessageChannel();
    const cancel = () => finish(null);
    let timeout;
    function finish(data) {
      clearTimeout(timeout);
      signal.removeEventListener('abort',cancel);
      frame.remove();
      channel.port1.close();
      resolve(data);
    }
    signal.addEventListener('abort',cancel,{once:true});
    channel.port1.onmessage = ({data}) => {
      if (data.state === 'running') {
        running();
        timeout = setTimeout(() => finish({timeout:true}),20000);
      }
      else finish(data);
    };
    frame.onload = () => frame.contentWindow.postMessage({code,files,tests,entry:spec.function},'*',[channel.port2,...Object.values(files)]);
    frame.src = '/runner.html';
    document.body.append(frame);
  });
}
async function lab(s,base,id) {
  const name = s.id+'-'+lang;
  const [book,spec] = await Promise.all([
    get(base+name+'.ipynb').then(r=>r.json()),
    get(base+s.id+'.json').then(r=>r.json())
  ]);
  if (id !== generation) return;
  const draft = `draft-${course.id}-${s.id}`;
  const cells = book.cells.slice(1);
  const edit = cells.at(-1);
  const setup = cells.slice(0,-1);
  const number = n => String(n).padStart(2,'0');
  $('#body').innerHTML = `${markdown(book.cells[0].source)}
    ${spec.display ? figure(base+s.id+'.svg',spec.display[lang]+' · '+spec.examples[0].samples.join(', ')) : ''}
    ${setup.map((cell,i)=>`<span class="meta">${number(i+1)} · ${t('Setup','Подготовка')}</span>
      <pre><code>${escapeText(cell.source)}</code></pre>`).join('')}
    <label class="meta" for="edit">${number(cells.length)} · ${t('Your solution','Ваше решение')}</label>
    <textarea spellcheck="false" id="edit" autocapitalize="off"></textarea>
    <div class="row"><button id="run" class="runner" aria-controls="output">▷ ${t('Run and check','Запустить и проверить')}</button>
      ${simple('↓ .ipynb','download')}</div>
    <p class="phone small">${t('Run Python on a computer. You can read and download the notebook here.',
      'Запуск Python доступен на компьютере. Здесь можно прочитать и скачать ноутбук.')}</p>
    <div id="output"><pre hidden></pre><div id="lab-status" role="status" aria-atomic="true" data-state="idle"></div></div>
    <details><summary>${t('Run locally on Windows, macOS or Linux','Запуск на Windows, macOS или Linux')}</summary>
    <p>${t('Install Python 3.13 or later. Open a terminal in your download folder. Run these commands, open the notebook and select Run All Cells.',
       'Установите Python 3.13 или новее. Откройте терминал в папке загрузок. Выполните команды, откройте ноутбук и выберите Run All Cells.')}</p>
    Windows<pre>py -3.13 -m pip install jupyterlab
py -3.13 -m jupyterlab</pre>macOS / Linux<pre>python3 -m venv .venv
.venv/bin/python -m pip install jupyterlab
.venv/bin/python -m jupyterlab</pre></details>`;
  const editor = $('#edit');
  const button = $('#run'), output = $('#output'), log = $('#output pre'), status = $('#lab-status');
  function feedback(state,text,lines='') {
    status.dataset.state = state;
    status.className = state === 'passed' ? 'notice ok' : state === 'failed' ? 'notice' : 'small';
    status.textContent = text;
    log.textContent = lines;
    log.hidden = !lines;
  }
  editor.value = academyStorage.getItem(draft) ?? edit.source;
  // Edition one printed only A (or twice its mean). Never silently rewrite someone's work.
  if (course.id==='zero' && course.content_version>=2 && editor.value!==edit.source) {
    const oldOutput = /(^|\n)print\((?:2 \* )?Average\(flashes\)\)\s*$/;
    const display = edit.source.trim().split('\n').at(-1);
    if (oldOutput.test(editor.value)) {
      editor.insertAdjacentHTML('beforebegin',`<div id="old-print" class="notice">${t(
        'Saved code uses the old output line. Keep your function and update the display for both recordings?',
        'В черновике остался вывод из прежнего задания. Сохранить функцию и обновить только вывод для обеих записей?')}
        ${simple(t('Update output','Обновить вывод'),'update-print')}</div>`);
      $('#update-print').onclick = () => {
        editor.value = editor.value.replace(oldOutput,(_,prefix)=>prefix+display);
        editor.dispatchEvent(new Event('input'));
        editor.focus();
      };
    }
  }
  editor.oninput = () => {
    $('#old-print')?.remove();
    stopRun?.();
    academyStorage.setItem(draft,editor.value);
    if (button.disabled) feedback('cancelled',t('Code changed. Run again to check it.','Код изменён. Запустите проверку снова.'));
    else feedback('idle','');
  };
  $('#download').onclick = () => {
    edit.source = editor.value;
    const url = URL.createObjectURL(new Blob([JSON.stringify(book,null,2)],{type:'application/x-ipynb+json'}));
    const a = document.createElement('a');
    a.href = url;
    a.download = name+'.ipynb';
    a.click();
    setTimeout(() => URL.revokeObjectURL(url),2000);
  };
  button.onclick = async () => {
    if (button.disabled || id !== generation) return;
    button.disabled = true;
    const source = editor.value, path = location.hash;
    const controller = new AbortController();
    const cancel = () => controller.abort();
    stopRun = cancel;
    const active = () => !controller.signal.aborted && id === generation &&
      location.hash === path && editor.value === source;
    feedback('starting',t('Starting Python in your browser…','Запускаем Python в браузере…'));
    // Include the manifest, chunks and interpreter initialization in the startup budget.
    const startup = setTimeout(() => {
      if (active()) feedback('failed',t('Python took too long to start. Retry or download your notebook.',
        'Python запускается слишком долго. Повторите запуск или скачайте ноутбук.'));
      cancel();
    },30000);
    let started = false;
    const running = () => {
      clearTimeout(startup);
      if (!active()) return;
      started = true;
      feedback('running',t('Running your code and checking the results…','Выполняем код и проверяем результаты…'));
    };
    try {
      const code = [...setup.map(cell=>cell.source),source].join('\n');
      const result = await runPython(code,spec,controller.signal,running);
      if (!active()) return;
      if (!started) throw Error('Python startup failed');
      if (result.state === 'passed') {
        if (!done(course,s) || hasCertificate(course)) mark(s,result.results);
        const note = complete(course) ? completionTitle() : spec.examples.length!==2 ?
          t('All checks passed.','Все проверки пройдены.') :
          t('Both checks passed. This lab is complete.','Обе проверки пройдены. Практикум зачтён.');
        feedback('passed',note,result.output);
      } else {
        const detail = result.failed ? `[${result.failed}] → ${result.actual}.` : result.error;
        const note = result.timeout ? t('Time limit reached. Check your loops.','Время вышло. Проверьте циклы.') :
          detail+' '+spec.hint[lang];
        feedback('failed',note,result.output);
      }
      output.scrollIntoView({block:'nearest'});
    } catch {
      if (active()) feedback('failed',t('Python could not start. Retry or download your notebook.',
        'Не удалось запустить Python. Повторите запуск или скачайте ноутбук.'));
    } finally {
      clearTimeout(startup);
      cancel();
      if (stopRun === cancel) stopRun = null;
      button.disabled = false;
    }
  };
}
function lectureText(page) {
  const figures = page.figures || [];
  const picture = item => {
    const alt = tr(item.alt);
    const fallback = t('Image unavailable.','Изображение недоступно.')+' '+alt;
    return `<figure class="course-figure">
      ${item.available ? `<button class="article-lightbox-trigger" type="button" aria-label="${t('Enlarge','Увеличить')} · ${alt}">
        <img data-figure="${escapeText(item.id)}" alt="${alt}"></button>` : ''}
      <p class="meta" ${item.available?'hidden':''}>${fallback}</p>
      <figcaption>${tr(item.caption)}</figcaption></figure>`;
  };
  const group = position => figures.filter(item=>item.position===position).map(picture).join('');
  const parts = page.text[lang].split(/^\[\[figure:([a-z][a-z0-9-]{0,39})\]\]$/gm);
  return group('before') + parts.map((value,i)=>i%2 ?
    picture(figures.find(item=>item.id===value && item.position==='inline')) : markdown(value)).join('') + group('after');
}

function loadLectureFigures(step,page) {
  const run = document.documentElement.dataset.rehearsal;
  for (const image of document.querySelectorAll('.lecture-page img[data-figure]')) {
    image.onerror = () => {
      image.closest('figure').querySelector('.meta').hidden = false;
      image.closest('button').remove();
    };
    image.src = `/figures/preview-${run}/${course.id}/${step.id}/${page.id}/${image.dataset.figure}.png`;
  }
}

async function exam(s,base,id) {
  const spec = await (await get(base+s.id+'.json')).json();
  if (id !== generation) return;
  if (s.lecture) {
    const key = 'page-'+course.id+'-'+s.id;
    const saved = academySession.getItem(key);
    const show = (index,focus=false) => {
      if (id !== generation) return;
      const page = spec.pages[index];
      const last = index===spec.pages.length-1;
      academySession.setItem(key,page.id);
      $('#body').innerHTML = `<section class="lecture-page">
        <p class="eyebrow">${tr(course.period_titles[s.period])} · ${t('Page','Страница')} ${index+1} / ${spec.pages.length}</p>
        <h2 tabindex="-1">${tr(page.title)}</h2>${lectureText(page)}
        <div class="row">
          ${index ? simple(t('← Previous page','← Предыдущая страница'),'page-back') : ''}
          ${last ? '' : `<button id="page-next">${t('Next page →','Следующая страница →')}</button>`}
        </div></section>${last ? `<h2>${t('Lecture check','Микротест по лекции')}</h2><section id="check-lecture"></section>` : ''}`;
      loadLectureFigures(s,page);
      if (index) $('#page-back').onclick = () => show(index-1,true);
      if (!last) $('#page-next').onclick = () => show(index+1,true);
      if (last) assessment(s,spec,id,$('#check-lecture'));
      if (focus) {
        $('.lecture-page h2').focus({preventScroll:true});
        $('.lecture-page').scrollIntoView({block:'start'});
      }
    };
    show(Math.max(0,spec.pages.findIndex(page=>page.id===saved)));
    return;
  }
  assessment(s,spec,id,$('#body'));
}

function assessment(s,spec,id,target) {
  const shortTest = s.lecture || s.scope==='period';
  const archive = course.cover==='lumen' && spec.timeline;
  target.innerHTML = `${archive?`<p>${t(
    'The curator sent two new charts, X and Y. Both recordings start at a different point in the cycle. Use the chart symbols below to check your answer.',
    'Куратор прислал графики X и Y. Запись начали в другой момент, поэтому время первой вспышки изменилось. Под графиками вы найдёте обозначения с морской карты.')}</p>`:''}
    ${spec.timeline?lightLog(spec.timeline,'data:image/svg+xml,'+encodeURIComponent(spec.diagram)):''}
    ${archive?lightFacts(true):''}
    <p>${t('Pass mark','Порог прохождения')} · ${spec.threshold} / ${spec.questions.length}.
    ${t('Unlimited attempts.','Число попыток не ограничено.')}</p>
    <form id="exam">${spec.questions.map((q,i) =>
      `<div class="question"><h3>${i+1}. ${tr(q.text)}</h3>
      ${q.kind === 'choice' ? Object.entries(q.options).map(([v,label]) =>
        `<label class="choice"><input type="radio" name="${q.id}" value="${escapeText(v)}" required>${tr(label)}</label>`).join('') :
        `<p><input name="${q.id}" inputmode="decimal" aria-label="${tr(q.text)}" required maxlength="20" placeholder="${t('Enter a number','Введите число')}"></p>`}
      </div>`).join('')}
    <button id="submit">${shortTest?t('Check answers','Проверить ответы'):t('Submit exam','Сдать экзамен')}</button></form><div id="score"></div>`;
  const draft = attemptKey(course,s);
  const form = $('#exam');
  const previous = JSON.parse(academySession.getItem(draft) || '{}');
  for (const q of spec.questions) {
    if (previous[q.id] !== undefined) form.elements.namedItem(q.id).value = previous[q.id];
  }
  form.oninput = () => academySession.setItem(draft,JSON.stringify(Object.fromEntries(new FormData(form))));
  form.onsubmit = async event => {
    event.preventDefault();
    const answers = Object.fromEntries(new FormData(event.target));
    if (s.lecture) $('#page-back')?.setAttribute('disabled','');
    try {
      const result = await post('exam',{step:s.id,answers});
      if (id !== generation) return;
      const summary = `${t('Score','Результат')} · ${result.score} / ${result.total} · ${t('Pass mark','Порог')} ${result.threshold} / ${result.total}`;
      if (result.passed) {
        academySession.removeItem(draft);
        mark(s);
        $('#earlier-pass')?.remove();
        if (shortTest) {
          target.innerHTML = notice(t('Test passed','Тест пройден')+' · '+summary,true);
          $('#page-back')?.removeAttribute('disabled');
          target.scrollIntoView({block:'nearest'});
          return;
        }
        const finished = complete(course);
        const remaining = course.steps.filter(step => !done(course,step));
        const title = finished ? completionTitle() : t('Exam passed','Экзамен сдан');
        const next = finished ? '' : `<p>${t('Steps left to complete this course','Осталось пройти для завершения курса')} · ${remaining.length}</p>
          <div class="row">${remaining.map(step=>link(course,step,tr(step.title))).join('')}</div>
`;
        // Use the learner's confirmed match. No final mapping is shipped in the public script.
        const vessel = archive && answers.vessel.toUpperCase();
        const tower = archive && Object.keys(spec.timeline.records).find(k=>k!==vessel);
        const reward = archive ? `<h2>${t('The curator can label both charts now','Теперь куратор знает, как подписать оба графика')}</h2>${postcard(tower,vessel)}
          <p>${t('Try the same check on a bus timetable. Two routes each have four arrivals in 20 minutes. Would you expect the same wait? Compare the longest gaps between arrivals.',
            'А если сравнить два автобусных маршрута? На каждом за 20 минут пришло четыре автобуса. Чтобы понять, где вам грозит долгая пересадка, сравните самые длинные паузы между рейсами.')}</p>` : '';
        $('#body').innerHTML = `<div class="success"><div class="seal">✓</div>
          <h1>${title}</h1><h3>${tr(course.title)}</h3><p>${summary}</p>${reward}${next}
          <a class="btn" href="#catalog">${t('Back to catalog','В каталог')}</a></div>`;
        if (finished && $('#certificate')) $('.success > a').before($('#certificate'));
        $('.success').scrollIntoView({block:'start'});
      } else {
        const links = result.review.map(key => course.steps.find(a=>a.id===key)).map(a=>link(course,a,tr(a.title)));
        $('#score').innerHTML = notice(summary+'<br>'+t('Review these topics and try again.','Повторите эти темы и попробуйте ещё раз.'))+
          `<div class="row">${links.join('')}</div>`;
        $('#submit').textContent = t('Try again','Повторить попытку');
        $('#score').scrollIntoView({block:'nearest'});
      }
    } catch {
      if (id === generation) $('#score').innerHTML = notice(t('Check the number format and your access.','Проверьте формат числа и доступ к курсу.'));
    } finally {
      if (s.lecture && id===generation) $('#page-back')?.removeAttribute('disabled');
    }
  };
}
// Only public catalog GETs share this retry budget. Never replay a status or order POST.
async function readCatalog(path,retry=true) {
  let response;
  try {
    response = await fetch(path,{cache:'no-store'});
    if (response.ok) {
      const data = await response.json();
      if (path==='/catalog.json') localCertificate = response.headers.get('X-Academy-Demo-Certificate')==='zero';
      return data;
    }
  } catch (error) {
    // Fetch rejects interrupted reads with TypeError. Malformed JSON is a SyntaxError.
    if (!retry || !(error instanceof TypeError)) throw error;
    return readCatalog(path,false);
  }
  if (retry && response.status===503) return readCatalog(path,false);
  throw Error('Catalog unavailable');
}
let catalogLoad;
async function loadCatalog() {
  const lists = await Promise.all([readCatalog('/catalog.json'),readCatalog('/upcoming.json')]);
  if (!lists.every(Array.isArray)) throw Error('Expected catalog lists');
  return lists;
}
function courseMetadata(selected,step,returning) {
  document.head.querySelectorAll('[data-course-meta]').forEach(node=>node.remove());
  const url = new URL(location.href);
  if (selected && !returning) url.searchParams.set('lang',lang);
  else url.searchParams.delete('lang');
  if (url.href !== location.href) history.replaceState(history.state,'',url);
  if (!selected) return;
  const path = step ? route(selected,step) : '#'+selected.id;
  const description = document.createElement('meta');
  description.dataset.courseMeta = '';
  description.name = 'description';
  description.content = (step?.summary || selected.intro)[lang];
  document.head.append(description);
  for (const locale of ['ru','en']) {
    const link = document.createElement('link');
    link.dataset.courseMeta = '';
    link.rel = 'alternate';
    link.hreflang = locale==='en' ? 'en-US' : 'ru';
    link.href = `${location.pathname}?lang=${locale}${path}`;
    document.head.append(link);
  }
}
function loadError(text) {
  main.innerHTML = notice(text)+simple(t('Reload','Обновить'),'reload');
  $('#reload').onclick = () => location.reload();
}
async function render({languageChange = false} = {}) {
  const id = ++generation;
  if (!languageChange) purchaseView = {};
  const view = purchaseView;
  if (modal.open) modal.close();
  if ($('#zoom').open) $('#zoom').close();
  clearTimeout(pending);
  articleEffects.stop();
  appearance(lang);
  stopRun?.();
  document.documentElement.lang = lang;
  if (rehearsal) {
    const strip = $('#rehearsal-note') || document.createElement('p');
    strip.id = 'rehearsal-note';
    strip.className = 'tag';
    strip.textContent = t('Private preview · Simulated orders · Temporary progress',
      'Приватный просмотр · Покупки без списаний · Временный прогресс');
    main.before(strip);
  }
  $('#catalog').textContent = t('← All courses','← Все курсы');
  $('.brand-button').href = t('https://fuzzy-technologies.com/','https://fuzzy-technologies.com/ru/');
  $('.article-lightbox__close').setAttribute('aria-label',t('Close','Закрыть'));

  for (const locale of ['en','ru']) {
    $('#'+locale).classList.toggle('active',lang === locale);
    $('#'+locale).setAttribute('aria-pressed',String(lang === locale));
    $('#'+locale).onclick = () => {
      if (purchaseBusy) return;
      lang = locale;
      academyStorage.setItem('language',lang);
      render({languageChange:true});
    };
  }
  if (!courses) {
    catalogLoad ??= loadCatalog();
    try {
      const lists = await catalogLoad;
      if (id !== generation) return;
      [courses,upcoming] = lists;
    } catch {
      if (id === generation) loadError(t('Could not load the catalog. Check your connection and reload.',
        'Каталог не загрузился. Проверьте соединение и обновите страницу.'));
      return;
    }
  }
  const returning = ['#success','#fail'].includes(location.hash);
  if (returning) {
    const back = academySession.getItem('returnTo') || '#catalog';
    if (location.hash === '#fail') academySession.setItem('failed',back.slice(1).split('/')[0]);
    history.replaceState(null,'','/'+back);
  }
  const [slug,key] = location.hash.slice(1).split('/');
  const preview = slug === 'preview' ? upcoming.find(c=>c.id === key) : null;
  // Aliases resolve only browser bookmarks. All state, API calls and subsequent links use canonical IDs.
  const selected = courses.find(c=>c.id === slug || c.aliases?.includes(slug));
  const overview = selected?.overview && !key && slug!=='catalog' ? selected : null;
  course = selected || courses[0];
  const requested = selected?.steps.find(s=>s.id === key || s.aliases?.includes(key));
  const skipped = requested && !inSequence(selected,requested);
  current = skipped ? firstPending(selected) : requested;
  if ((overview || current) && (selected.id !== slug || current?.id !== key)) {
    history.replaceState(null,'',current ? route(selected,current) : '#'+selected.id);
  }
  main.replaceChildren();
  const shopping = !rehearsal && location.hash === '#shop';
  const page = preview || overview || current;
  courseMetadata(overview || current ? selected : null,current,returning);
  document.body.classList.toggle('reading-page',Boolean(page || shopping));
  if (shopping) {
    $('#catalog').hidden = false;
    document.title = t('Shop','Магазин')+' · Fuzzy Technologies Academy';
    scrollTo(0,0);
    try {
      await shopPage(id);
    } catch {
      if (id === generation) loadError(t('Could not load the shop. Check your connection and reload.',
        'Не удалось загрузить магазин. Проверьте соединение и обновите страницу.'));
    }
    return;
  }
  $('#catalog').hidden = !page;
  document.title = (page ? page.title[lang]+' · ' : '') + 'Fuzzy Technologies Academy';
  scrollTo(0,0);
  if (overview) {
    main.innerHTML = overviewPage(overview);
    certificateButton(overview);
    return;
  }
  if (preview) {
    main.innerHTML = previewPage(preview);
    return;
  }
  if (!current) {
    const listed = courses.filter(c=>c.listed);
    const demo = listed.find(c=>c.access==='demo');
    const cards = await Promise.all(listed.map(async c => {
      const state = c.access==='free' ? {status:'free'} : await post('status',{},c);
      if (id===generation) rememberPreview(c,state.status);
      if (state.status==='paid' && state.key && view===purchaseView) showKey(state.key);
      return catalog(c,state.status);
    }));
    if (id !== generation) return;
    main.innerHTML = `<section class="articles-heading">
      <p class="eyebrow">${t('by Fuzzy Technologies','от Fuzzy Technologies')}</p>
      <div class="section-title"><h1>${t('Courses','Каталог курсов')}</h1>
        ${rehearsal?'':`<a class="shop-link" href="#shop">${bagIcon}${t('Shop','Магазин')}</a>`}
      </div>
      ${banner()}
      <div class="catalog-intro">
        <p class="hero-lead">${t('Original, self-paced courses by Fuzzy Technologies with practical exercises and automatic feedback.',
          'Авторские курсы от Fuzzy Technologies для самостоятельного обучения с практикой и автоматической проверкой.')}</p>
        ${demo ? `<a class="demo-link" href="${courseHome(demo)}">${t('Try the demo','Открыть демо')}<span>${tr(demo.title)}</span></a>` : ''}
      </div>
      </section><div class="article-feed">${upcoming.map(previewCard).join('')}${cards.join('')}</div>`;
    teamTooltip();
    articleEffects.catalog();
    return;
  }
  const free = course.access==='free';
  const status = free ? {status:'free'} : await post('status',{},selected);
  if (view !== purchaseView || selected !== course) return;
  if (status.status==='paid' && status.key) showKey(status.key);
  if (id !== generation) return;
  rememberPreview(course,status.status);
  if (status.status!=='paid' && status.status!=='pending') purchaseView = {};
  main.innerHTML = `<article class="article-content${course.cover==='lumen'?' lumen':''}">
    <p class="eyebrow"><a href="${course.overview?courseHome(course):'#catalog'}">${tr(course.label)} · ${tr(course.title)}</a></p>
    <nav class="syllabus" aria-label="${t('Course outline','Программа курса')}"></nav>
    <h1>${tr(current.title)}</h1>
    <div class="quiet between"><span>${kind(current)} · ${current.minutes} ${t('min','мин')}</span>
      <span id="progress"></span></div>
    ${!course.overview?`<details><summary>${t('Course details','Об условиях курса')}</summary>
      ${courseConditions(course)}${stepAccess(course,current)}</details>`:''}
    ${current.summary ? `<p class="step-intro">${tr(current.summary)}</p>` : ''}
    ${skipped?`<p class="notice" role="status">${t(
      'This step comes first. Complete it to keep going.',
      'Вы перешли к первому непройденному шагу. Завершите его, чтобы двигаться дальше.')}</p>`:''}
    ${course.steps.some(s=>versionedExam(course,s) && historicalMark(course,s.id) && !done(course,s)) ?
      `<p class="small" id="earlier-pass">${t('Your earlier pass is saved. Take the new exam to complete this edition.',
        'Прошлый зачёт сохранён. Чтобы завершить эту версию, сдайте новый экзамен.')}</p>`:''}
    <div id="body"></div>
    ${hasCertificate(course) && status.status==='paid'?'<div id="certificate"></div>':''}
    <nav id="lesson-nav" class="article-navigation" aria-label="${t('Lesson navigation','Переходы между уроками')}"></nav>
    <div id="course-tools"></div>
    ${!standalone && status.status==='paid'?`<details id="access-tools"><summary>${t('Access granted','Доступ открыт')}</summary>
      <p class="small">${t('Replacing the key invalidates the previous one.','После замены старый ключ перестанет работать.')}</p>
      <div class="row">
        ${simple(t('Replace key','Заменить ключ'),'rotate')}
      </div></details>`:''}</article>`;
  updateProgress();
  courseTools(course,status,id);
  purchaseAction($('#rotate'),id,async () => {
    const original = purchaseView;
    try {
      const replacement = await post('rotate',{},selected);
      if (original !== purchaseView || selected !== course) return;
      purchaseView = {};
      showKey(replacement.key);
    } catch {
      if (id === generation) showDialog(notice(t('Could not replace the key. Check your connection and try again.',
        'Не удалось заменить ключ. Проверьте соединение и попробуйте ещё раз.')));
    }
  });
  const opened = free || course.open_modules?.includes(current.module);
  const base = standalone && !opened ? '/practice/' : opened ? `/materials/${course.id}/` : `/api/${course.id}/files/`;
  if (current.kind === 'lesson' && current.text) lesson(current,current,`/pulse-${course.id}-${current.id}.svg`);
  else if (!opened && status.status !== 'paid') locked(status,id);
  else if (current.lecture) await exam(current,base,id);
  else if (current.kind === 'lesson') {
    const data = await (await get(base+current.id+'.json')).json();
    if (id === generation) lesson(current,data,base+current.id+'.svg');
  }
  else if (current.kind === 'lab') await lab(current,base,id);
  else await exam(current,base,id);
}
addEventListener('unhandledrejection', () => {
  loadError(t('Could not load this step. Check your connection and reload.','Шаг не загрузился. Проверьте соединение и обновите страницу.'));
});
// Progress in another tab can change the next available step while the editor is open.
addEventListener('storage',event => {
  if (!current || !$('#progress') || event.storageArea!==academyStorage) return;
  if (event.key===null || event.key==='exam-version-'+course.id ||
      course.steps.some(s=>event.key===`done-${course.id}-${s.id}`)) updateProgress();
});
addEventListener('hashchange',render);
render();
