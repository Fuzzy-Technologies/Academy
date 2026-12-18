// Loopback rehearsal only. The site build and service packages omit this file.
(() => {
  'use strict';
  if (location.hostname !== '127.0.0.1' || location.protocol !== 'http:') return;
  const panel = document.createElement('section');
  panel.id = 'metrics-demo';
  const description = document.createElement('p');
  const accept = document.createElement('button');
  const decline = document.createElement('button');
  const withdraw = document.createElement('button');
  panel.append(description, accept, decline, withdraw);
  document.querySelector('footer').before(panel);
  let choice = 'unset';
  const pending = new Set();
  function publicEvent() {
    if (location.pathname!=='/' || location.search) return null;
    if (location.hash==='#catalog' || !location.hash) return 'catalog_view';
    if (/^#preview\/[a-z][a-z0-9-]{0,39}$/.test(location.hash) &&
        upcoming?.some(item => location.hash==='#preview/'+item.id)) return 'announcement_view';
    return null;
  }
  function show() {
    const ru = document.documentElement.lang === 'ru';
    panel.hidden = !publicEvent();
    panel.setAttribute('aria-label', ru ? 'Статистика сайта' : 'Site metrics');
    description.textContent = ru ?
      'Разрешить локальный подсчёт просмотров каталога и анонсов до перезагрузки?' :
      'Allow local counts of catalog and announcement views until reload?';
    accept.textContent = ru ? 'Разрешить' : 'Allow';
    decline.textContent = ru ? 'Отказаться' : 'Decline';
    withdraw.textContent = ru ? 'Отозвать согласие' : 'Withdraw consent';
    accept.hidden = choice==='allow';
    decline.hidden = choice!=='unset';
    withdraw.hidden = choice!=='allow';
  }
  function cancel() {
    for (const controller of pending) controller.abort();
    pending.clear();
  }
  function count() {
    const event = publicEvent();
    if (!event || choice!=='allow') return;
    const controller = new AbortController();
    pending.add(controller);
    fetch('/metrics-demo-receiver', {
      method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({event}),
      redirect:'error', credentials:'omit', referrerPolicy:'no-referrer', signal:controller.signal
    }).catch(()=>{}).finally(()=>pending.delete(controller));
  }
  accept.onclick = () => {
    if (choice==='allow' || !publicEvent()) return;
    choice='allow';
    show();
    count();
  };
  decline.onclick = withdraw.onclick = () => {
    choice='off';
    cancel();
    show();
  };
  addEventListener('hashchange', event => {
    cancel();
    show();
    // The router can replace a return fragment before this listener runs.
    // Count only a navigation to the very public route still on screen.
    if (!event.newURL) return;
    const target = new URL(event.newURL);
    if (target.origin!==location.origin || target.pathname!=='/' || target.hash!==location.hash ||
        (target.search && !/^\?lang=(en|ru)$/.test(target.search))) return;
    count();
  });
  addEventListener('pagehide', () => {
    choice='unset';
    cancel();
  });
  addEventListener('pageshow', show);
  new MutationObserver(show).observe(document.documentElement, {attributeFilter:['lang']});
  show();
})();
