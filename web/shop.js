'use strict';

const bagIcon = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" aria-hidden="true"><path d="M4.5 7h15L21 21H3L4.5 7Z"/><path d="M8 10V6a4 4 0 1 1 8 0v4"/></svg>';

function externalLink(url,label) {
  const target = new URL(url);
  if (target.protocol !== 'https:' || !['ridero.ru','web.tribute.tg','www.avito.ru','t.me'].includes(target.hostname)) {
    throw Error('Unknown shop destination');
  }
  return `<a href="${escapeText(target.href)}" target="_blank" rel="noopener noreferrer">${label}</a>`;
}

let shopLoad;
async function shopPage(id) {
  shopLoad ??= readCatalog('/shop.json').finally(() => { shopLoad = null; });
  const shop = await shopLoad;
  if (id !== generation) return;
  if (!Array.isArray(shop?.items) || !shop.ui?.[lang]) throw Error('Invalid shop');
  const labels = shop.ui[lang];
  function picture(path,label,width,height,original) {
    const source = original ? ` data-original="${escapeText(original)}"` : '';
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
        ${picture(item.cover,title,item.cover_width,item.cover_height,item.cover_original)}
        ${item.gallery ? `<div class="variants">${item.gallery.map(img=>
          `<figure>${picture(img.image,tr(img.caption),img.width,img.height,img.original)}<figcaption>${tr(img.caption)}</figcaption></figure>`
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
    <div class="section-title"><h1>${t('Shop','Магазин')}</h1>
      ${externalLink(shop.shop_url,escapeText(labels.shop_label))}</div>
    ${shop.items.map(product).join('')}
    <a class="btn" href="#catalog">${t('All courses','Все курсы')}</a></section>`;
}
