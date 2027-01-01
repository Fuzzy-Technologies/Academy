'use strict';

// Keep the public pages readable when storage is disabled. A write that fails
// because of quota is surfaced to the caller, never reported as a saved file.
function storageArea(name) {
  try {
    const rehearsal = document.documentElement.dataset.rehearsal;
    if (rehearsal) {
      const store = window.sessionStorage;
      const prefix = rehearsal+'-'+name+'-';
      store.getItem(prefix+'language');
      return {
        getItem: key=>store.getItem(prefix+key),
        setItem: (key,value)=>store.setItem(prefix+key,value),
        removeItem: key=>store.removeItem(prefix+key)
      };
    }
    const store = window[name];
    store.getItem('language');
    return store;
  } catch {
    const values = new Map();
    return {
      getItem: key=>values.get(key) ?? null,
      setItem: (key,value)=>values.set(key,String(value)),
      removeItem: key=>values.delete(key)
    };
  }
}
const academyStorage = storageArea('localStorage');
const academySession = storageArea('sessionStorage');

function firstLanguage() {
  const valid = value=>['en','ru'].includes(value);
  const url = new URL(location.href);
  const explicit = url.searchParams.get('lang');
  if (valid(explicit)) {
    academyStorage.setItem('language',explicit);
    url.searchParams.delete('lang');
    history.replaceState(history.state,'',url);
    return explicit;
  }
  const preference = academyStorage.getItem('language');
  if (valid(preference)) return preference;

  // A first-party edge may return Server-Timing: country;desc="RU" on
  // navigation. Never probe external IP or location services from a lesson.
  const navigation = performance.getEntriesByType('navigation')[0];
  const country = navigation?.serverTiming?.find(item=>item.name==='country')?.description;
  if (/^[A-Z]{2}$/.test(country || '')) return country==='RU' ? 'ru' : 'en';
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const russianZones = [
    'Europe/Kaliningrad','Europe/Moscow','Europe/Kirov','Europe/Volgograd',
    'Europe/Astrakhan','Europe/Saratov','Europe/Ulyanovsk','Europe/Samara',
    'Asia/Yekaterinburg','Asia/Omsk','Asia/Novosibirsk','Asia/Novokuznetsk',
    'Asia/Barnaul','Asia/Tomsk','Asia/Krasnoyarsk','Asia/Irkutsk','Asia/Chita',
    'Asia/Yakutsk','Asia/Khandyga','Asia/Vladivostok','Asia/Ust-Nera',
    'Asia/Magadan','Asia/Sakhalin','Asia/Srednekolymsk','Asia/Kamchatka','Asia/Anadyr'
  ];
  return russianZones.includes(zone) || /^ru(?:-|$)|-RU$/i.test(navigator.language) ? 'ru' : 'en';
}

function appearance(locale) {
  const html = document.documentElement;
  const theme = document.querySelector('#theme');
  const apply = dark=>{
    html.dataset.theme = dark ? 'dark' : 'light';
    theme.textContent = dark ? '☀' : '☾';
    theme.title = locale==='ru' ? (dark?'Светлая тема':'Тёмная тема') : (dark?'Light theme':'Dark theme');
    theme.setAttribute('aria-label',theme.title);
  };
  apply(academyStorage.getItem('theme')!=='light');
  theme.onclick = ()=>{
    apply(html.dataset.theme!=='dark');
    academyStorage.setItem('theme',html.dataset.theme);
  };
  const strip = document.querySelector('.storage-strip');
  strip.hidden = academyStorage.getItem('storage-note-v1')==='seen';
  strip.querySelectorAll('button').forEach(button=>button.onclick=()=>{
    strip.hidden=true;
    academyStorage.setItem('storage-note-v1','seen');
  });
}

if (document.documentElement.hasAttribute('data-document')) {
  appearance(document.documentElement.lang);
  for (const link of document.querySelectorAll('.language-switch a')) {
    link.addEventListener('click',()=>{
      academyStorage.setItem('language',link.lang);
      if (document.documentElement.dataset.document==='privacy') {
        link.hash = location.hash==='#email-consent' ? location.hash : '';
      }
    });
  }
}
