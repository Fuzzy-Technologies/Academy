'use strict';

// Reviewed public artwork. Never construct an external destination from a catalog field.
const originalBase = 'https://storage.yandexcloud.kz/history-math-media-kz/originals/';
const originals = new Map([
  ['journal-algebra-cover.webp','297db2e2183b76ad52903079c0e6585eab87377a851c8fa4704f8b3a9363ba6d/algebra-cover.png'],
  ['journal-algebra-gift.webp','9e661e95347e25708b608f7c195b46754b5f2d07416a761b967446017fc6c7bf/algebra-gift.jpg'],
  ['journal-algebra-paperback.webp','6b1a7e48de3bedc61777916c780e825f3a05f25dc3148370e52539ecba5525db/algebra-paperback.jpg'],
  ['journal-calendar-2026.webp','d731bd2a29bbded2ce242830d55cbdd0c89bd2e005b1ccd8c4b545d464e782e7/calendar-2026.jpg'],
  ['journal-equations-cover.webp','fc1b6a5158537b6ac6d1663ed101591bb61e8bf1e1536e03519f799fe1ad002b/equations-cover.png'],
  ['journal-history-cover.webp','979bfef7786c2c5d60a2771d13edd87f4460c4717ddd01abdf368b4a658126fd/history-cover.png'],
  ['journal-road-of-life.webp','498b71373bd11f5a80688b9cb0d759ba2d07b1a1808221379759efad02cb9c84/road-of-life.jpg']
]);

const bagIcon = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" aria-hidden="true"><path d="M4.5 7h15L21 21H3L4.5 7Z"/><path d="M8 10V6a4 4 0 1 1 8 0v4"/></svg>';

function externalLink(url,label) {
  const target = new URL(url);
  if (target.protocol !== 'https:' || !['ridero.ru','web.tribute.tg','www.avito.ru','t.me'].includes(target.hostname)) {
    throw Error('Unknown shop destination');
  }
  return `<a href="${escapeText(target.href)}" target="_blank" rel="noopener noreferrer">${label}</a>`;
}

async function shopPage(id) {
  const shop = await (await get('/shop.json')).json();
  if (id !== generation) return;
  const labels = shop.ui[lang];
  function picture(path,label,width,height) {
    const original = originals.get(path);
    const source = original ? ` data-original="${originalBase}${original}"` : '';
    return `<button class="article-lightbox-trigger" type="button" aria-label="${t('Enlarge','Увеличить')} · ${label}">
      <img loading="lazy" src="/${escapeText(path)}" width="${Number(width)}" height="${Number(height)}" alt="${label}"${source}></button>`;
  }
  function edition(offer) {
    return `<section class="edition"><h3>${tr(offer.title)}</h3>
      <div>${offer.links.map(link=>externalLink(link.url,tr(link.label))).join('')}</div>
      ${offer.note ? `<p class="small">${tr(offer.note)}</p>` : ''}</section>`;
  }
  function product(item) {
    const title = tr(item.title);
    return `<article class="product">
      <div class="book-art">
        ${picture(item.cover,title,item.cover_width,item.cover_height)}
        ${item.gallery ? `<div class="variants">${item.gallery.map(img=>
          `<figure>${picture(img.image,tr(img.caption),img.width,img.height)}<figcaption>${tr(img.caption)}</figcaption></figure>`
        ).join('')}</div>` : ''}
      </div>
      <div class="book-copy">
        <p class="eyebrow">${tr(item.kind)}</p>
        <h2>${title}</h2><p class="subtitle">${tr(item.subtitle)}</p>
        <p class="author">${tr(item.author)}</p>
        <p>${tr(item.description)}</p>
        <div role="group" aria-label="${escapeText(labels.editions_label)}">
          ${item.offers.filter(o=>o.enabled).map(edition).join('')}
        </div>
      </div>
    </article>`;
  }
  main.innerHTML = `<section class="store">
    <div class="section-title"><h1>${t('Our shop','Наш магазин')}</h1>
      ${externalLink(shop.shop_url,escapeText(labels.shop_label))}</div>
    ${shop.items.map(product).join('')}
    <a class="btn" href="#catalog">${t('All courses','Все курсы')}</a></section>`;
}
