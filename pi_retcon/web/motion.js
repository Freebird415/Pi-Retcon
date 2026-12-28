'use strict';

// Small Web Animations helpers. Every helper is a no-op when the visitor asks
// for reduced motion, so callers can use them unconditionally.
const motion = (() => {
  const media = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: no-preference)') : null;
  const enabled = () => Boolean(media && media.matches);
  const EASE = 'cubic-bezier(.22,.8,.28,1)';
  const SPRING = 'cubic-bezier(.32,1.28,.5,1)';

  function play(el, frames, options = {}) {
    if (!el || !enabled() || typeof el.animate !== 'function') return null;
    try {
      return el.animate(frames, {duration: 240, easing: EASE, fill: 'backwards', ...options});
    } catch {
      return null;
    }
  }

  function rise(el, {distance = 8, duration = 240, delay = 0, scale = 1} = {}) {
    return play(el, [
      {opacity: 0, transform: `translateY(${distance}px) scale(${scale})`},
      {opacity: 1, transform: 'translateY(0) scale(1)'},
    ], {duration, delay});
  }

  function fade(el, {duration = 180, delay = 0} = {}) {
    return play(el, [{opacity: 0}, {opacity: 1}], {duration, delay});
  }

  function stagger(nodes, {distance = 6, duration = 220, step = 22, limit = 14} = {}) {
    if (!enabled()) return;
    Array.prototype.slice.call(nodes, 0, limit).forEach((el, index) => {
      rise(el, {distance, duration, delay: index * step});
    });
  }

  function view(el) {
    return rise(el, {distance: 10, duration: 280});
  }

  function pulse(el) {
    return play(el, [{transform: 'scale(1)'}, {transform: 'scale(1.045)'}, {transform: 'scale(1)'}],
      {duration: 260, easing: SPRING});
  }

  // Number list items so CSS can cascade their entrance.
  function index(container, selector = 'li', limit = 18) {
    if (!container) return;
    container.querySelectorAll(selector).forEach((el, position) => {
      el.style.setProperty('--i', String(Math.min(position, limit)));
    });
  }

  function settle() {
    if (typeof document.getAnimations !== 'function') return true;
    return document.getAnimations().every(animation => animation.playState !== 'running');
  }

  return {enabled, play, rise, fade, stagger, view, pulse, index, settle};
})();

if (typeof window !== 'undefined') window.motion = motion;
