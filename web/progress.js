'use strict';

// Snapshot only course-local marks and Python edits. Never copy a checkout,
// a recovery token, an email address, an exam form or general browser storage.
// Preserve old marks, but distinguish a pass on the revised exam.
function versionedExam(c,s) {
  return c.id==='zero' && s.id==='watch' && c.assessment_version>=2;
}
// Revision 3 adds quiz distractors. The watch exam, correct choices and lab
// checks are identical to revision 2. Keep the actual edition of each pass.
function acceptsPreviousWork(c) {
  return c.id==='zero' && c.cover==='lumen' && c.content_version===4 && c.assessment_version===3;
}
function currentPass(c,edition) {
  return edition===c.assessment_version || (edition===2 && acceptsPreviousWork(c));
}
function attemptKey(c,s) {
  const key = 'attempt-'+c.id+'-'+s.id;
  return versionedExam(c,s) ? key+':'+c.assessment_version : key;
}
function historicalMark(c,id) {
  return academyStorage.getItem('done-'+c.id+'-'+id)==='1';
}
function legacyCompletion(c,marked) {
  return c.legacy_required?.length && c.legacy_required.every(marked) ?
    {content_version:1,assessment_version:1} : null;
}
function firstCompletion(c) {
  const record = academyStorage.getItem('first-completion-'+c.id);
  // An explicit null means these marks have already been migrated.
  if (record !== null) return JSON.parse(record);
  return legacyCompletion(c,id=>historicalMark(c,id));
}
function snapshot(c) {
  const drafts = [];
  for (const step of c.steps.filter(s=>s.kind==='lab')) {
    const saved = academyStorage.getItem(`draft-${c.id}-${step.id}`);
    if (saved !== null) drafts.push([step.id,saved]);
  }
  const edition = c.steps.some(s=>versionedExam(c,s) && done(c,s)) ?
    {exam_version:Number(academyStorage.getItem('exam-version-'+c.id))} : {};
  return {version:1,course:c.id,done:c.steps.filter(s=>historicalMark(c,s.id)).map(s=>s.id),drafts,...edition,
    first_completion:firstCompletion(c)};
}
function restoreSnapshot(c,data) {
  if (data.version!==1 || data.course!==c.id || !Array.isArray(data.done) || !Array.isArray(data.drafts)
      || data.done.length>c.steps.length || data.drafts.length>c.steps.length
      || !data.done.every(id=>c.steps.some(s=>s.id===id))
      || !data.drafts.every(pair=>Array.isArray(pair) && pair.length===2 && typeof pair[1]==='string'
        && c.steps.some(s=>s.id===pair[0] && s.kind==='lab'))) throw Error('Invalid snapshot');
  // Evaluate each history separately. The union of two partial attempts is not evidence of an earlier pass.
  const first = Object.hasOwn(data,'first_completion') ? data.first_completion :
    legacyCompletion(c,id=>data.done.includes(id));
  if (first != null && (!Number.isSafeInteger(first.content_version) || first.content_version < 1 ||
      !Number.isSafeInteger(first.assessment_version) || first.assessment_version < 1)) throw Error('Invalid edition');
  const changes = new Map(data.done.map(id=>[`done-${c.id}-${id}`,'1']));
  for (const [id,code] of data.drafts) changes.set(`draft-${c.id}-${id}`,code);
  if (currentPass(c,data.exam_version) && c.steps.some(s=>versionedExam(c,s) && data.done.includes(s.id))) {
    const key = 'exam-version-'+c.id;
    if (academyStorage.getItem(key)!==String(c.assessment_version)) changes.set(key,String(data.exam_version));
  }
  const local = firstCompletion(c);
  const earlier = first && (!local || (first.content_version<=local.content_version &&
    first.assessment_version<=local.assessment_version));
  changes.set('first-completion-'+c.id,JSON.stringify(earlier ? {
    content_version:first.content_version,assessment_version:first.assessment_version
  } : local));
  const old = Array.from(changes.keys(),key=>[key,academyStorage.getItem(key)]);
  if (old.some(([key,val])=>key.startsWith('draft-') && val!==null && val!==changes.get(key))
      && !confirm(t('Replace the conflicting drafts on this device?','Заменить отличающиеся черновики на этом устройстве?'))) return false;
  try {
    for (const [key,val] of changes) academyStorage.setItem(key,val);
  } catch (error) {
    for (const [key] of old) academyStorage.removeItem(key);
    for (const [key,val] of old) if (val!==null) academyStorage.setItem(key,val);
    throw error;
  }
  return true;
}
async function archiveKey(password,salt) {
  const material = await crypto.subtle.importKey('raw',new TextEncoder().encode(password),'PBKDF2',false,['deriveKey']);
  return crypto.subtle.deriveKey({name:'PBKDF2',hash:'SHA-256',iterations:600000,salt},
    material,{name:'AES-GCM',length:256},false,['encrypt','decrypt']);
}
async function sealProgress(c,password) {
  const payload = new TextEncoder().encode(JSON.stringify(snapshot(c)));
  if (payload.length>262000) throw Error('Size');
  const salt = crypto.getRandomValues(new Uint8Array(16));
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const key = await archiveKey(password,salt);
  const body = await crypto.subtle.encrypt({name:'AES-GCM',iv},key,payload);
  return new Uint8Array([1,...salt,...iv,...new Uint8Array(body)]);
}
async function unsealProgress(bytes,password) {
  if (bytes[0]!==1 || bytes.length<46 || bytes.length>262144) throw Error('Size');
  const key = await archiveKey(password,bytes.slice(1,17));
  const body = await crypto.subtle.decrypt({name:'AES-GCM',iv:bytes.slice(17,29)},key,bytes.slice(29));
  return JSON.parse(new TextDecoder().decode(body));
}
function courseTools(c,status,view) {
  const online = !standalone && c.access==='paid' && status.status==='paid';
  const simulator = standalone && c.access==='demo';
  const tools = $('#course-tools');
  const restore = !standalone && c.access!=='free' && status.status!=='disabled';
  tools.innerHTML = `<div class="course-actions">
    <button id="transfer" class="plain">${t('Transfer progress','Перенести прогресс')}</button>
    ${restore?`<button id="recover" class="plain">${t('Restore access','Восстановить доступ')}</button>`:''}
    <button id="restart" class="plain">${t("Start over","Начать заново")}</button>
  </div>`;
  if (restore) $('#recover').onclick = () => recover(c);
  $('#restart').onclick = () => {
    const message = simulator ? t('Clear this demo’s progress, drafts and simulated payment on this device?',
      'Сбросить прогресс, черновики и тестовую оплату этого курса на устройстве?') :
      t('Clear this course’s progress and drafts on this device? Your access and saved copies will stay intact.',
        'Сбросить прогресс и черновики этого курса на устройстве? Доступ и сохранённые копии останутся.');
    if (!confirm(message)) return;
    for (const s of c.steps) {
      academyStorage.removeItem(`done-${c.id}-${s.id}`);
      academyStorage.removeItem(`draft-${c.id}-${s.id}`);
      academySession.removeItem(`attempt-${c.id}-${s.id}`);
      academySession.removeItem(attemptKey(c,s));
    }
    academyStorage.removeItem('first-completion-'+c.id);
    academyStorage.removeItem('exam-version-'+c.id);
    academyStorage.removeItem(workKey(c));
    if (acceptsPreviousWork(c)) academyStorage.removeItem(workKey(c,2));
    if (simulator) academyStorage.removeItem('demo-order');
    if (location.hash===route(c,c.steps[0])) render();
    else location.hash=route(c,c.steps[0]);
  };
  $('#transfer').onclick = () => {
    showDialog(`<h2>${t('Transfer progress','Перенести прогресс')}</h2>
      <p>${tr(c.title)}</p><p>${t('Save the file and open it on another device with the same passphrase. It contains completed steps and Python drafts. Course access is separate.',
        'Сохраните файл и откройте его на другом устройстве с тем же паролем. В файле будут пройденные шаги и черновики Python. Доступ к курсу восстанавливается отдельно.')}</p>
      <label>${t('File passphrase · at least 10 characters','Пароль для файла · от 10 символов')}
        <input id="passphrase" type="password" maxlength="160" autocomplete="off"></label>
      <p class="small">${online?t('Keep the passphrase. We cannot recover it.','Сохраните пароль. Восстановить его не получится.') :
        t('Progress is saved in this browser only. If you clear its data without keeping both the file and its passphrase, you will lose all your progress and drafts.',
          'Прогресс хранится только в этом браузере. Если вы очистите его данные и у вас не останется файла или пароля к нему, весь прогресс и черновики будут потеряны.')}</p>
      <div class="row"><button id="export">${t('Save file','Сохранить файл')}</button>
      ${simple(t('Open file','Открыть файл'),'import')}<input hidden type="file" id="archive" accept=".academy"></div>
      ${online?`<details><summary>${t('On another device','Через сервер')}</summary>
        <p>${t('Store an encrypted copy with your course access. Load the latest copy before editing on another device.',
          'Зашифрованная копия привязана к доступу к курсу. Перед работой на другом устройстве загрузите последнюю копию.')}</p>
        <div class="row">${simple(t('Save copy','Сохранить копию'),'push')}${simple(t('Load copy','Загрузить копию'),'pull')}</div>
        </details>`:''}
      <p role="status" id="transfer-note"></p>`);
    const password = $('#passphrase');
    const note = $('#transfer-note');
    const revision = 'revision-'+c.id;
    const valid = () => {
      if (password.value.length>=10) return true;
      note.textContent=t('Enter at least 10 characters.','Введите хотя бы 10 символов.');
      password.focus();
      return false;
    };
    const active = () => generation===view && modal.open && note.isConnected;
    async function move(action,file) {
      if (!valid()) return;
      const controls = Array.from(modal.querySelectorAll('button:not(.close)'));
      controls.forEach(b=>b.disabled=true);
      note.textContent=t('Processing…','Обработка…');
      try {
        if (action==='export' || action==='push') {
          const bytes = await sealProgress(c,password.value);
          if (!active()) return;
          if (action==='export') {
            const url = URL.createObjectURL(new Blob([bytes],{type:'application/octet-stream'}));
            const anchor = document.createElement('a');
            anchor.href=url;
            anchor.download=c.id+'.academy';
            anchor.click();
            setTimeout(()=>URL.revokeObjectURL(url),2000);
            note.textContent=t('File prepared.','Файл подготовлен.');
          } else {
            if (bytes.length>11500) throw Error('Size');
            const receipt = await post('save',{revision:Number(academyStorage.getItem(revision)||0),
              packet:btoa(String.fromCharCode(...bytes))},c);
            if (receipt.conflict) {
              note.textContent=t('A newer copy exists. Save a local file, then load the current copy.',
                'На сервере есть новая версия. Сохраните локальный файл, затем загрузите копию.');
              return;
            }
            academyStorage.setItem(revision,String(receipt.revision));
            note.textContent=t('Encrypted copy saved.','Зашифрованная копия сохранена.');
          }
        } else {
          const result = action==='pull' ? await post('load',{},c) : null;
          if (result && !result.packet) {
            note.textContent=t('No copy saved yet.','Копии на сервере пока нет.');
            return;
          }
          if (file && file.size>262144) throw Error('Size');
          const bytes = result ? Uint8Array.from(atob(result.packet),ch=>ch.charCodeAt(0)) : new Uint8Array(await file.arrayBuffer());
          const data = await unsealProgress(bytes,password.value);
          if (!active()) return;
          if (!restoreSnapshot(c,data)) {
            note.textContent=t('Import cancelled.','Загрузка отменена.');
            return;
          }
          if (result) academyStorage.setItem(revision,String(result.revision));
          modal.close();
          await render();
          if (course===c && $('#course-tools')) $('#course-tools').insertAdjacentHTML('beforeend',
            notice(t('Progress and drafts restored.','Прогресс и черновики восстановлены.'),true));
        }
      } catch (error) {
        note.textContent=error.message==='Size' ? t('Size limit exceeded.','Превышен размер копии.') :
          file ? t('Check the file, course and passphrase.','Проверьте файл, курс и пароль.') :
          t('Check the file, course, password and connection.','Проверьте файл, курс, пароль и соединение.');
      } finally {
        controls.forEach(b=>b.disabled=false);
      }
    }
    for (const op of ['export','push','pull']) if ($('#'+op)) $('#'+op).onclick=()=>move(op);
    const input=$('#archive');
    $('#import').onclick=()=>{ if (valid()) input.click(); };
    input.onchange=()=>{
      const file=input.files[0];
      if (file) move('import',file);
      input.value='';
    };
  };
}
