'use strict';
const $ = s => document.querySelector(s);
const main = $('main'), modal = $('#modal');
let lang = localStorage.getItem('language') || 'en';
let courses, course, current, generation = 0, pending, stopRun;
const t = (en, ru) => lang === 'ru' ? ru : en;
const escapeText = text => String(text).replace(/[&<>"']/g, x => ({
  '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
})[x]);
const tr = obj => escapeText(obj[lang]);
const done = (c, s) => localStorage.getItem(`done-${c.id}-${s.id}`) === '1';
const mark = s => localStorage.setItem(`done-${course.id}-${s.id}`, '1');
const route = (c, s) => `#${c.id}/${s.id}`;
const kind = step => ({
  lesson:t('Lesson','Урок'), lab:t('Python lab','Практикум Python'), exam:t('Final exam','Экзамен')
})[step.kind];
const money = c => `${Number(c.price)} ₽`;
const simple = (text, id) => `<button type="button" class="sub" id="${id}">${text}</button>`;
const storageNote = () => t('Progress stays in this browser.','Прогресс хранится в этом браузере.');
const link = (c, s, label) => `<a class="btn" href="${route(c,s)}">${label} <span>→</span></a>`;

async function get(url, data) {
  const options = data === undefined ? {} : {
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)
  };
  const response = await fetch(url,options);
  if (!response.ok) throw Error(String(response.status));
  return response;
}
async function post(action, data = {}, c = course) {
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
function showKey(key) {
  showDialog(`<h2>${t('Access granted','Доступ открыт')}</h2>
    <p>${t('Save your recovery key in a password manager. It opens this course on another device.',
          'Сохраните ключ восстановления в менеджере паролей. Он откроет курс на другом устройстве.')}</p>
    <pre id="key">${escapeText(key)}</pre>
    <p class="small">${t('If you lose both the key and the session, we cannot recover them automatically.',
        'Если потеряете и ключ, и сессию, автоматически восстановить доступ не получится.')}</p>
    <button id="saved">${t('I saved the key','Ключ сохранён')}</button>`);
  $('#saved').onclick = () => modal.close();
}
function recover(c) {
  showDialog(`<h2>${t('Restore access','Восстановить доступ')}</h2>
    <p>${tr(c.title)}</p><form id="restore"><label>${t('Recovery key','Ключ восстановления')}
    <input id="token" autocomplete="off" type="password" maxlength="43" required></label>
    <p class="small">${storageNote()} ${t('Only access transfers.','На другое устройство переносится только доступ.')}</p>
    <div id="issue"></div><button>${t('Restore','Восстановить')}</button></form>`);
  $('#restore').onsubmit = async event => {
    event.preventDefault();
    try {
      await post('recover', {key:$('#token').value.trim()},c);
      modal.close();
      if (!current) location.hash = route(c,c.steps.find(s => s.kind !== 'lesson') || c.steps[0]);
      else render();
    } catch {
      if ($('#issue')) $('#issue').innerHTML = notice(t('Check your key and course.','Проверьте ключ и выбранный курс.'));
    }
  };
}
function syllabus(c, active, status) {
  return `<div class="syllabus">${c.steps.map((s,i) => {
    const free = s.kind === 'lesson', completed = done(c,s), open = status === 'paid';
    const badge = free ? t('Free','Бесплатно') : open ? t('Open','Открыто') : t('With purchase','По покупке');
    return `<a href="${route(c,s)}" class="step ${s === active?'current':''}" data-step="${s.id}">
      <span class="num">${completed?'✓':String(i+1).padStart(2,'0')}</span>
      <div><span class="meta">${kind(s)} · ${s.minutes} ${t('min','мин')}</span>${tr(s.title)}</div>
      ${active?'':`<span class="tag ${free||open?'free':''}">${badge}</span><span class="arr">→</span>`}</a>`;
  }).join('')}</div>`;
}
function catalog(c,status) {
  const total = c.steps.reduce((sum,s) => sum + s.minutes,0);
  const started = c.steps.some(s => done(c,s));
  const next = c.steps.find(s => !done(c,s)) || c.steps[0];
  const label = started ? t('Continue','Продолжить') : t('Start for free','Начать бесплатно');
  return `<section><div class="hero"><div>
    <span class="eyebrow">${tr(c.label)} · ${total} ${t('min','мин')} · Python</span>
    <h1>${tr(c.title)}</h1><p>${tr(c.intro)}</p>${link(c,next,label)}
    </div></div><div class="row between"><h2>${t('Course outline','Программа курса')}</h2>
    <span class="small">${status === 'paid'?t('Access granted','Доступ открыт'):t('Full course','Весь курс')+' · '+money(c)}</span></div>
    ${syllabus(c,null,status)}</section>`;
}
function nextStep(s) {
  const next = course.steps[course.steps.indexOf(s)+1];
  return next ? link(course,next,tr(next.title)) : `<a href="#catalog">${t('Catalog','Каталог')}</a>`;
}
function lesson(s) {
  const q = s.quiz;
  $('#body').innerHTML = `<p>${tr(s.text)}</p>
    <div class="pulses" role="img" aria-label="${s.samples.join(', ')}">${s.samples.map(n =>
      `<div><span>${'<i></i>'.repeat(n)}</span>${n}</div>`).join('')}</div>
    <p class="formula">${escapeText(s.formula)}</p>
    <h2>${t('Quick check','Проверьте себя')}</h2><p>${tr(q.question)}</p>
    <form id="quiz"><div class="row">${q.options.map(value =>
      `<label class="choice"><input required type="radio" name="${q.id}" value="${escapeText(value)}">${escapeText(value)}</label>`).join('')}</div>
    <div class="row"><button id="check">${t('Check answer','Проверить')}</button></div></form>
    <div id="feedback">${done(course,s)?notice(tr(q.why),true)+nextStep(s):''}</div>`;
  $('#quiz').onsubmit = event => {
    event.preventDefault();
    const correct = new FormData(event.target).get(q.id) === q.correct;
    if (correct) mark(s);
    $('#feedback').innerHTML = correct ? notice(tr(q.why),true)+nextStep(s) : notice(tr(q.hint));
    $('#feedback').scrollIntoView({block:'nearest'});
  };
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
function locked(status,id) {
  const sim = status.simulator;
  const waiting = status.status === 'pending';
  const failed = status.status === 'failed' || (waiting && sessionStorage.getItem('failed') === course.id);
  const message = failed ? t('Payment failed','Платёж не прошёл') :
    waiting ? t('Waiting for confirmation','Ждём подтверждения') :
    status.status === 'revoked' ? t('Access revoked','Доступ отозван') : '';
  $('#body').innerHTML = `<p>${t('One payment opens all steps and future updates. Study in any order, without an account.',
    'Одна покупка открывает все шаги и обновления курса. Можно учиться в любом порядке, без регистрации.')}</p>
    <span class="tag">${sim?t('Local simulator · no money','Локальный имитатор · без списаний'):t('Robokassa · test mode','Robokassa · тестовый режим')}</span>
    ${message?notice(message):''}
    <div class="row">${waiting && sim ?
      `<button id="pay">${t('Simulate success','Подтвердить оплату')}</button>${simple(t('Simulate failure','Отклонить платёж'),'reject')}` :
      `<button id="buy">${t('Test purchase','Тестовая покупка')} · ${money(course)}</button>`}
    ${simple(t('I have a key','У меня есть ключ'),'have')}</div>
    <p class="small">${t('Keep your recovery key after payment. The payment service may ask for an email or phone for a receipt.',
       'После оплаты сохраните ключ восстановления. Для чека платёжный сервис может запросить email или телефон.')}</p>`;
  $('#have').onclick = () => recover(course);
  if ($('#buy')) $('#buy').onclick = async event => {
    event.target.disabled = true;
    sessionStorage.setItem('returnTo', location.hash);
    sessionStorage.removeItem('failed');
    const order = await post('order');
    if (order.checkout?.url) checkoutForm(order.checkout);
    else render();
  };
  for (const button of ['pay','reject']) {
    if ($('#'+button)) $('#'+button).onclick = async () => {
      await post('simulate',{success:button === 'pay'});
      render();
    };
  }
  if (waiting && !sim) {
    const check = async () => {
      if (id !== generation) return;
      const update = await post('status');
      if (update.status === 'paid') {
        if (update.key) showKey(update.key);
        render();
      } else if (id === generation) pending = setTimeout(check,4000);
    };
    pending = setTimeout(check,4000);
  }
}

let runtime;
async function loadRuntime() {
  const manifest = await (await get('/runtime.json')).json();
  const files = {};
  await Promise.all(Object.entries(manifest).map(async ([name,parts]) => {
    const bytes = await Promise.all(parts.map(async path => (await get('/'+path)).arrayBuffer()));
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
async function runPython(code, spec) {
  runtime ||= loadRuntime().catch(e => {runtime = null; throw e;});
  const files = await runtime;
  runtime = null;
  const tests = spec.examples.map(test => ({samples:spec.samples,...test}));
  return new Promise(resolve => {
    const frame = document.createElement('iframe');
    frame.setAttribute('sandbox','allow-scripts');
    const channel = new MessageChannel();
    const timeout = setTimeout(() => finish({error:t('Time limit reached. Check your loops.','Время вышло. Проверьте циклы.')}),20000);
    function finish(data) {
      clearTimeout(timeout);
      frame.remove();
      channel.port1.close();
      stopRun = null;
      resolve(data);
    }
    stopRun = () => finish({});
    channel.port1.onmessage = e => finish(e.data);
    frame.onload = () => frame.contentWindow.postMessage({code,files,tests},'*',[channel.port2,...Object.values(files)]);
    frame.src = '/runner.html';
    document.body.append(frame);
  });
}
async function lab(s,base,id) {
  const name = s.id+'-'+lang;
  const [book,html,spec] = await Promise.all([
    get(base+name+'.ipynb').then(r=>r.json()),get(base+name+'.html').then(r=>r.text()),
    get(base+s.id+'.json').then(r=>r.json())
  ]);
  if (id !== generation) return;
  const draft = `draft-${course.id}-${s.id}`;
  const [,data,edit] = book.cells;
  const intro = new DOMParser().parseFromString(html,'text/html').querySelector('p').textContent;
  $('#body').innerHTML = `<p>${escapeText(intro)}</p>
    <img src="${base}${s.id}.svg" alt="${spec.samples.join(', ')}">
    <span class="meta">01 · ${t('Data','Данные')}</span><pre>${escapeText(data.source)}</pre>
    <label class="meta" for="edit">02 · ${t('Your solution','Ваше решение')}</label>
    <textarea spellcheck="false" id="edit" autocapitalize="off"></textarea>
    <div class="row"><button id="run" class="runner">▷ ${t('Run both cells','Запустить обе ячейки')}</button>
      ${simple('↓ .ipynb','download')}</div>
    <p class="phone small">${t('Run Python on a computer. You can read and download the notebook here.',
      'Запуск Python доступен на компьютере. Здесь можно прочитать и скачать ноутбук.')}</p>
    <div id="output"></div>
    <details><summary>${t('Run locally on Windows, macOS or Linux','Запуск на Windows, macOS или Linux')}</summary>
    <p>${t('Install Python 3.13 or later. Open a terminal in your download folder. Run these commands, open the notebook and select Run All Cells.',
       'Установите Python 3.13 или новее. Откройте терминал в папке загрузок. Выполните команды, откройте ноутбук и выберите Run All Cells.')}</p>
    Windows<pre>py -3.13 -m pip install jupyterlab
py -3.13 -m jupyterlab</pre>macOS / Linux<pre>python3 -m venv .venv
.venv/bin/python -m pip install jupyterlab
.venv/bin/python -m jupyterlab</pre></details>
    <div class="row">${nextStep(s)}</div>`;
  const editor = $('#edit');
  editor.value = localStorage.getItem(draft) ?? edit.source;
  editor.oninput = () => {
    localStorage.setItem(draft,editor.value);
    $('#output').replaceChildren();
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
  $('#run').onclick = async event => {
    const button = event.currentTarget;
    button.disabled = true;
    const source = editor.value;
    const output = $('#output');
    output.innerHTML = notice(t('Starting Python in your browser…','Запускаем Python в браузере…'),true);
    try {
      const result = await runPython(data.source+'\n'+source,spec);
      if (id !== generation || source !== editor.value) return;
      const success = result.ok === true;
      if (success) mark(s);
      const note = success ? t('Both checks passed. Ready for the exam!','Обе проверки пройдены. Можно переходить к экзамену!') :
        (result.failed ? `[${escapeText(result.failed)}] → ${escapeText(result.actual)}. ` : escapeText(result.error || '')) +
        ' '+tr(spec.hint);
      output.innerHTML = `<pre>${escapeText(result.output || '')}</pre>`+notice(note,success);
      output.scrollIntoView({block:'nearest'});
    } catch {
      output.innerHTML = notice(t('Python could not start. Retry or download your notebook.',
        'Не удалось запустить Python. Повторите запуск или скачайте ноутбук.'));
    } finally { button.disabled = false; }
  };
}
async function exam(s,base,id) {
  const spec = await (await get(base+s.id+'.json')).json();
  if (id !== generation) return;
  $('#body').innerHTML = `<p>${t('Pass mark','Порог прохождения')} · ${spec.threshold} / ${spec.questions.length}.
    ${t('Unlimited attempts.','Число попыток не ограничено.')}</p>
    <form id="exam">${spec.questions.map((q,i) =>
      `<div class="question"><h3>${i+1}. ${tr(q.text)}</h3>
      ${q.kind === 'choice' ? Object.entries(q.options).map(([v,label]) =>
        `<label class="choice"><input type="radio" name="${q.id}" value="${escapeText(v)}" required>${tr(label)}</label>`).join('') :
        `<p><input name="${q.id}" inputmode="decimal" aria-label="${tr(q.text)}" required maxlength="20" placeholder="${t('Enter a number','Введите число')}"></p>`}
      </div>`).join('')}
    <button id="submit">${t('Submit exam','Сдать экзамен')}</button></form><div id="score"></div>`;
  $('#exam').onsubmit = async event => {
    event.preventDefault();
    const answers = Object.fromEntries(new FormData(event.target));
    try {
      const result = await post('exam',{step:s.id,answers});
      if (id !== generation) return;
      const summary = `${t('Score','Результат')} · ${result.score} / ${result.total} · ${t('Pass mark','Порог')} ${result.threshold} / ${result.total}`;
      if (result.passed) {
        mark(s);
        $('article').innerHTML = `<div class="success"><div class="seal">✓</div>
          <h1>${t('Course completed','Курс пройден')}</h1><h3>${tr(course.title)}</h3><p>${summary}</p>
          <a class="btn" href="#catalog">${t('Back to catalog','В каталог')}</a></div>`;
      } else {
        const links = result.review.map(key => course.steps.find(a=>a.id===key)).map(a=>link(course,a,tr(a.title)));
        $('#score').innerHTML = notice(summary+'<br>'+t('Review these topics and try again.','Повторите эти темы и попробуйте ещё раз.'))+
          `<div class="row">${links.join('')}</div>`;
        $('#submit').textContent = t('Try again','Повторить попытку');
      }
    } catch {
      if (id === generation) $('#score').innerHTML = notice(t('Check the number format and your access.','Проверьте формат числа и доступ к курсу.'));
    }
  };
}
async function render() {
  const id = ++generation;
  clearTimeout(pending);
  stopRun?.();
  document.documentElement.lang = lang;
  $('#catalog').textContent = t('Catalog','Каталог');
  $('#recover').textContent = t('Use a key','Ввести ключ');
  $('#privacy').textContent = storageNote();
  for (const locale of ['en','ru']) {
    $('#'+locale).setAttribute('aria-pressed',String(lang === locale));
    $('#'+locale).onclick = () => {lang=locale;localStorage.setItem('language',lang);render();};
  }
  courses ||= await (await get('/catalog.json')).json();
  if (['#success','#fail'].includes(location.hash)) {
    const back = sessionStorage.getItem('returnTo') || '#catalog';
    if (location.hash === '#fail') sessionStorage.setItem('failed',back.slice(1).split('/')[0]);
    history.replaceState(null,'','/'+back);
  }
  const [slug,key] = location.hash.slice(1).split('/');
  course = courses.find(c=>c.id === slug) || courses[0];
  current = course.steps.find(s=>s.id === key);
  $('#recover').onclick = () => recover(course);
  main.replaceChildren();
  scrollTo(0,0);
  if (!current) {
    const cards = await Promise.all(courses.map(async c => {
      const state = await post('status',{},c);
      if (state.key) showKey(state.key);
      return catalog(c,state.status);
    }));
    if (id === generation) main.innerHTML = cards.join('');
    return;
  }
  const status = await post('status');
  if (status.key) showKey(status.key);
  if (id !== generation) return;
  main.innerHTML = `<div class="layout"><aside>
    <a class="plain" href="#catalog">← ${tr(course.title)}</a>${syllabus(course,current,status.status)}
    ${status.status==='paid'?`<details><summary>${t('Access granted','Доступ открыт')}</summary>
      <p class="small">${t('Replacing the key invalidates the previous one.','После замены старый ключ перестанет работать.')}</p>
      ${simple(t('Replace key','Заменить ключ'),'rotate')}</details>`:''}</aside>
    <article><span class="eyebrow">${tr(course.label)} · ${kind(current)}</span>
    <h1>${tr(current.title)}</h1><div id="body"></div></article></div>`;
  if ($('#rotate')) $('#rotate').onclick = async () => showKey((await post('rotate')).key);
  const base = `/api/${course.id}/files/`;
  if (current.kind === 'lesson') lesson(current);
  else if (status.status !== 'paid') locked(status,id);
  else if (current.kind === 'lab') await lab(current,base,id);
  else await exam(current,base,id);
}
addEventListener('unhandledrejection', () => {
  main.innerHTML = notice(t('Could not load this step. Check your connection and reload.','Шаг не загрузился. Проверьте соединение и обновите страницу.'))+
    simple(t('Reload','Обновить'),'reload');
  $('#reload').onclick = () => location.reload();
});
addEventListener('hashchange',render);
render();
