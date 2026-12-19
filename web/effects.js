// Articles image fragments and electrical text profiles, scoped to Academy routes.
(() => {
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const timingProfiles = [13700, 15100, 16900, 18400, 19700, 21300];
  const colors = ['#ff234f', '#ff2bd6', '#a855f7', '#7c3aed', '#55e7ff'];
  const timers = new Set();
  const targets = [];

  const randomBetween = (minimum, maximum) => minimum + Math.random() * (maximum - minimum);

  function clearTimers() {
    timers.forEach((timer) => window.clearTimeout(timer));
    timers.clear();
  }

  function createTarget(image, index) {
    if (image.closest('.digital-media-frame')) return null;

    const frame = document.createElement('span');
    const surface = document.createElement('span');
    const overlay = document.createElement('span');

    frame.className = 'digital-media-frame';
    surface.className = 'digital-glitch-surface';
    overlay.className = 'digital-glitch-overlay';
    overlay.setAttribute('aria-hidden', 'true');

    const media = image.closest('picture') || image;
    media.parentNode.insertBefore(frame, media);
    frame.appendChild(surface);
    surface.appendChild(media);
    surface.appendChild(overlay);

    for (let fragmentIndex = 0; fragmentIndex < 8; fragmentIndex += 1) {
      const fragment = document.createElement('i');
      fragment.className = 'digital-glitch-fragment';
      overlay.appendChild(fragment);
    }

    const target = {
      overlay,
      profile: timingProfiles[index % timingProfiles.length]
    };
    targets.push(target);
    return target;
  }

  function configureFragment(fragment, fragmentIndex, activeCount, duration) {
    const cyanAccent = fragmentIndex === activeCount - 1 && Math.random() < 0.28;
    const colorLimit = cyanAccent ? colors.length : colors.length - 1;
    const color = cyanAccent ? colors[colors.length - 1] : colors[Math.floor(Math.random() * colorLimit)];
    const width = randomBetween(8, 55);
    const left = randomBetween(0, 100 - width);
    const thickFragment = Math.random() < 0.16;
    const height = thickFragment ? randomBetween(5.5, 8) : randomBetween(1, 5);
    const delay = Math.round(randomBetween(0, Math.min(150, duration * 0.18)));

    fragment.hidden = fragmentIndex >= activeCount;
    if (fragment.hidden) return;

    fragment.style.setProperty('--fragment-x', `${left.toFixed(2)}%`);
    fragment.style.setProperty('--fragment-y', `${randomBetween(5, 94).toFixed(2)}%`);
    fragment.style.setProperty('--fragment-width', `${width.toFixed(2)}%`);
    fragment.style.setProperty('--fragment-height', `${height.toFixed(1)}px`);
    fragment.style.setProperty('--fragment-color', color);
    const alpha = randomBetween(0.48, 0.9);
    fragment.style.setProperty('--fragment-alpha-faint', (alpha * 0.22).toFixed(2));
    fragment.style.setProperty('--fragment-alpha-low', (alpha * 0.34).toFixed(2));
    fragment.style.setProperty('--fragment-alpha-peak', alpha.toFixed(2));
    fragment.style.setProperty('--fragment-alpha-fall', (alpha * 0.82).toFixed(2));
    fragment.style.setProperty('--fragment-shift-a', `${Math.round(randomBetween(-6, 6))}px`);
    fragment.style.setProperty('--fragment-shift-b', `${Math.round(randomBetween(-4, 4))}px`);
    fragment.style.setProperty('--fragment-delay', `${delay}ms`);
    fragment.style.setProperty('--fragment-duration', `${duration - delay}ms`);
  }

  function trigger(target) {
    if (reducedMotion.matches) return;

    const duration = Math.round(randomBetween(560, 860));
    const fragments = target.overlay.children;
    const activeCount = Math.round(randomBetween(3, 8));

    target.overlay.style.setProperty('--glitch-duration', `${duration}ms`);
    Array.from(fragments).forEach((fragment, index) => {
      configureFragment(fragment, index, activeCount, duration);
    });

    target.overlay.classList.add('is-corrupting');
    const finishTimer = window.setTimeout(() => {
      target.overlay.classList.remove('is-corrupting');
      timers.delete(finishTimer);
    }, duration + 30);
    timers.add(finishTimer);
  }

  function schedule(target, initialDelay) {
    const wait = initialDelay ?? Math.round(target.profile * randomBetween(0.92, 1.08));
    const timer = window.setTimeout(() => {
      timers.delete(timer);
      trigger(target);
      schedule(target);
    }, wait);
    timers.add(timer);
  }

  function start() {
    clearTimers();
    targets.forEach((target) => target.overlay.classList.remove('is-corrupting'));
    if (reducedMotion.matches) return;

    targets.forEach((target, index) => {
      const phase = 1800 + ((index * 2900) % 9700);
      schedule(target, phase);
    });
  }
  /* Electrical text glitch */
  function initializeTextGlitches() {
    if (!Element.prototype.animate) return;

    const tierProfiles = {
      strong: { intensity: 1, idleMin: 12000, idleMax: 18000 },
      medium: { intensity: 0.8, idleMin: 16000, idleMax: 24000 },
      subtle: { intensity: 0.52, idleMin: 22000, idleMax: 35000 }
    };
    const targetTiers = new Map();
    const textTimers = new Set();
    const textAnimations = new Map();

    document.querySelectorAll('.articles-heading .eyebrow').forEach((target) => {
      targetTiers.set(target, 'subtle');
    });
    document.querySelectorAll('.article-preview-copy h2').forEach((target) => {
      targetTiers.set(target, 'medium');
    });
    document.querySelectorAll('.site-title a, .articles-heading h1').forEach((target) => {
      targetTiers.set(target, 'strong');
    });

    const textTargets = Array.from(targetTiers, ([element, tier]) => ({ element, tier }));
    textTargets.forEach(({ element, tier }) => {
      element.classList.add('text-glitch-target', `text-glitch-target--${tier}`);
    });

    function clearTextActivity() {
      textTimers.forEach((timer) => window.clearTimeout(timer));
      textTimers.clear();
      textAnimations.forEach((animation, element) => {
        animation.cancel();
        element.classList.remove('is-text-glitching');
      });
      textAnimations.clear();
    }

    function eventDuration() {
      return Math.round(500 + ((Math.random() + Math.random()) / 2) * 1000);
    }

    function pulseCenters(count) {
      const centers = {
        2: [0.2, 0.7],
        3: [0.18, 0.46, 0.72],
        4: [0.15, 0.34, 0.54, 0.74]
      }[count];
      return centers.map((center) => center + randomBetween(-0.018, 0.018));
    }

    function glitchStyle(intensity, variant, displacementVariation = 1) {
      const displacement = Math.min(3, 2.15 * intensity * displacementVariation);
      const secondary = Math.max(0.45, displacement * 0.82);
      const glow = Math.max(1.5, 6.5 * intensity);
      const saturation = 1 + 0.18 * intensity;
      const shadows = [
        `-${displacement.toFixed(2)}px 0 #ff234f, ${secondary.toFixed(2)}px 0 #a855f7, 0 0 ${glow.toFixed(2)}px #55e7ff77`,
        `${displacement.toFixed(2)}px 0 #ff2bd6, -${secondary.toFixed(2)}px 0 #7c3aed, 0 0 ${glow.toFixed(2)}px #ff234f66`,
        `-${secondary.toFixed(2)}px 0 #ff234f, ${displacement.toFixed(2)}px 0 #ff2bd6, 0 0 ${glow.toFixed(2)}px #55e7ff66`
      ];
      return {
        textShadow: shadows[variant % shadows.length],
        filter: `saturate(${saturation.toFixed(3)})`
      };
    }

    function buildElectricalFrames(element, tier, duration, pulseCount) {
      const profile = tierProfiles[tier];
      const computed = window.getComputedStyle(element);
      const rest = { textShadow: computed.textShadow, filter: computed.filter };
      const centers = pulseCenters(pulseCount);
      const firstPulse = randomBetween(0.78, 0.9);
      const strongestPulse = Math.min(1.08, firstPulse * randomBetween(1.1, 1.25));
      const pulseStrengths = centers.map((unused, index) => {
        if (index === 0) return firstPulse;
        if (index === centers.length - 1) return strongestPulse;
        return randomBetween(0.72, 0.96);
      });
      const displacementVariation = randomBetween(0.92, 1.08);
      const frames = [
        { ...rest, offset: 0, easing: 'cubic-bezier(0.2, 0.8, 0.2, 1)' },
        { ...glitchStyle(profile.intensity * 0.12, 0, displacementVariation), offset: 0.04 }
      ];

      centers.forEach((center, index) => {
        const pulse = pulseStrengths[index] * profile.intensity;
        const microSpan = Math.min(randomBetween(30, 80) / duration, 0.065);
        const prePulse = center - randomBetween(0.055, 0.075);
        const dip = center + microSpan + randomBetween(0.025, 0.045);

        frames.push(
          {
            ...glitchStyle(pulse * randomBetween(0.28, 0.4), index, displacementVariation),
            offset: prePulse,
            easing: 'cubic-bezier(0.2, 0.8, 0.2, 1)'
          },
          {
            ...glitchStyle(pulse, index, displacementVariation),
            offset: center,
            easing: 'steps(1, end)'
          },
          {
            ...glitchStyle(pulse * randomBetween(0.48, 0.64), index + 1, displacementVariation),
            offset: center + microSpan * 0.48,
            easing: 'steps(1, end)'
          },
          {
            ...glitchStyle(pulse * randomBetween(0.76, 0.9), index + 2, displacementVariation),
            offset: center + microSpan,
            easing: 'cubic-bezier(0.2, 0.8, 0.2, 1)'
          },
          {
            ...glitchStyle(pulse * randomBetween(0.12, 0.22), index + 1, displacementVariation),
            offset: dip
          }
        );
      });

      frames.push(
        { ...glitchStyle(profile.intensity * 0.18, 2, displacementVariation), offset: 0.88 },
        { ...glitchStyle(profile.intensity * 0.08, 0, displacementVariation), offset: 0.94 },
        { ...rest, offset: 1 }
      );
      return frames.sort((left, right) => left.offset - right.offset);
    }

    function scheduleTextTarget(target, initialDelay) {
      const profile = tierProfiles[target.tier];
      const delay = initialDelay ?? randomBetween(profile.idleMin, profile.idleMax);
      const timer = window.setTimeout(() => {
        textTimers.delete(timer);
        if (reducedMotion.matches || !target.element.isConnected) return;

        const duration = eventDuration();
        const pulseCount = Math.floor(randomBetween(2, 5));
        const frames = buildElectricalFrames(target.element, target.tier, duration, pulseCount);
        const animation = target.element.animate(frames, {
          duration,
          fill: 'none'
        });

        target.element.classList.add('is-text-glitching');
        textAnimations.set(target.element, animation);
        animation.onfinish = () => {
          target.element.classList.remove('is-text-glitching');
          textAnimations.delete(target.element);
          if (!reducedMotion.matches) scheduleTextTarget(target);
        };
      }, delay);
      textTimers.add(timer);
    }

    function startTextGlitches() {
      clearTextActivity();
      if (reducedMotion.matches) return;
      textTargets.forEach((target, index) => {
        const profile = tierProfiles[target.tier];
        const phase = randomBetween(1200, profile.idleMax * 0.72) + index * 37;
        scheduleTextTarget(target, phase);
      });
    }

    startTextGlitches();
    return clearTextActivity;
  }

  let clearText, opening, gate = 0;
  const zoom = document.querySelector('#zoom');
  const overlay = zoom.querySelector('.digital-glitch-overlay');
  const large = zoom.querySelector('img');
  const original = zoom.querySelector('#original');
  const caption = zoom.querySelector('#zoom-caption');
  for (let n=0; n<6; n++) {
    const fragment = document.createElement('i');
    fragment.className = 'digital-glitch-fragment';
    overlay.append(fragment);
  }

  function stopOpening() {
    gate++;
    clearTimeout(opening);
    overlay.classList.remove('is-corrupting');
  }

  function stop() {
    clearTimers();
    clearText?.();
    clearText = null;
    targets.forEach(target => target.overlay.classList.remove('is-corrupting'));
    targets.length = 0;
    document.querySelectorAll('.text-glitch-target').forEach(el => {
      el.classList.remove('text-glitch-target', 'text-glitch-target--strong',
        'text-glitch-target--medium', 'text-glitch-target--subtle', 'is-text-glitching');
    });
  }

  function catalog() {
    if (reducedMotion.matches || document.body.classList.contains('reading-page')) return;
    document.querySelectorAll('.team-banner, .article-preview-image').forEach((img,index) => {
      const current = img.closest('.digital-media-frame');
      if (current) targets.push({overlay:current.querySelector('.digital-glitch-overlay'),
        profile:timingProfiles[index % timingProfiles.length]});
      else createTarget(img,index);
    });
    start();
    clearText = initializeTextGlitches();
  }

  async function expand(image) {
    stopOpening();
    const active = gate;
    large.src = image.src;
    large.alt = image.alt;
    caption.textContent = image.closest('.course-figure')?.querySelector('figcaption')?.textContent || '';
    caption.hidden = !caption.textContent;
    original.hidden = !image.dataset.original;
    if (!original.hidden) {
      original.href = image.dataset.original;
      original.textContent = document.documentElement.lang === 'ru' ? 'Открыть оригинал ↗' : 'Open original ↗';
    }
    if (caption.hidden) {
      zoom.removeAttribute('aria-describedby');
      zoom.setAttribute('aria-label',image.alt);
    } else {
      zoom.setAttribute('aria-label',document.documentElement.lang === 'ru' ? 'Иллюстрация' : 'Illustration');
      zoom.setAttribute('aria-describedby',caption.id);
    }
    zoom.showModal();
    zoom.classList.add('is-open');
    document.documentElement.classList.add('article-lightbox-open');
    try {
      await large.decode();
    } catch (error) {
      // Closing or replacing the preview can cancel a pending image decode.
      if (active !== gate || !zoom.open) return;
      throw error;
    }
    if (active !== gate || reducedMotion.matches || !zoom.open) return;
    const duration = Math.round(randomBetween(480, 650));
    const count = Math.round(randomBetween(3, 6));
    overlay.style.width = large.clientWidth + 'px';
    overlay.style.height = large.clientHeight + 'px';
    overlay.style.setProperty('--glitch-duration',duration+'ms');
    Array.from(overlay.children).forEach((piece,i) => configureFragment(piece,i,count,duration));
    overlay.classList.add('is-corrupting');
    opening = setTimeout(stopOpening,duration+30);
  }

  zoom.addEventListener('click', e => {
    if (e.target !== large && e.target !== original && e.target !== caption) zoom.close();
  });
  zoom.onclose = () => {
    if (zoom.open) return;
    stopOpening();
    zoom.classList.remove('is-open');
    document.documentElement.classList.remove('article-lightbox-open');
    large.removeAttribute('src');
    original.removeAttribute('href');
    original.hidden = true;
    caption.hidden = true;
    caption.textContent = '';
  };
  document.addEventListener('click',event => {
    const trigger = event.target.closest('.article-lightbox-trigger');
    if (trigger) expand(trigger.querySelector('img'));
  });
  reducedMotion.addEventListener('change', () => {
    stopOpening();
    stop();
    catalog();
  });
  window.articleEffects = {stop, catalog};
})();
