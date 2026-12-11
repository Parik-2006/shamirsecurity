import React, { useCallback, useEffect, useRef, useState } from 'react';

const STORAGE_PREFIX = 'shamirsecurity:tutorial:v1:';
const CARD_WIDTH = 360;

function wasSeen(id) {
  try { return Boolean(window.localStorage.getItem(`${STORAGE_PREFIX}${id}`)); }
  catch { return false; }
}

function remember(id, result) {
  try { window.localStorage.setItem(`${STORAGE_PREFIX}${id}`, result); }
  catch { /* Tutorial preferences are optional when browser storage is unavailable. */ }
}

function isVisible(element) {
  if (!element) return false;
  const rect = element.getBoundingClientRect();
  const style = window.getComputedStyle(element);
  return rect.width > 0 && rect.height > 0
    && style.display !== 'none' && style.visibility !== 'hidden'
    && style.opacity !== '0';
}

function getPosition(rect, cardHeight, avoid = []) {
  const margin = 16;
  const width = Math.min(CARD_WIDTH, window.innerWidth - margin * 2);
  const centeredLeft = Math.min(
    Math.max(margin, rect ? rect.left + rect.width / 2 - width / 2 : (window.innerWidth - width) / 2),
    window.innerWidth - width - margin,
  );

  const boundedTop = (value) => Math.min(Math.max(margin, value), Math.max(margin, window.innerHeight - cardHeight - margin));
  const candidates = [];
  if (rect) {
    const sideTop = boundedTop(rect.top + rect.height / 2 - cardHeight / 2);
    if (window.innerWidth - rect.right >= width + margin * 2) candidates.push({ left: rect.right + margin, top: sideTop, width });
    if (rect.left >= width + margin * 2) candidates.push({ left: rect.left - width - margin, top: sideTop, width });
    candidates.push({ left: centeredLeft, top: boundedTop(rect.bottom + margin), width });
    candidates.push({ left: centeredLeft, top: boundedTop(rect.top - cardHeight - margin), width });
  }
  candidates.push({ left: margin, top: margin, width });
  candidates.push({ left: window.innerWidth - width - margin, top: margin, width });
  candidates.push({ left: centeredLeft, top: Math.max(margin, window.innerHeight - Math.min(cardHeight, window.innerHeight - margin * 2) - margin), width });

  const clearOfImportantContent = (candidate) => !avoid.some((box) => (
    candidate.left < box.right && candidate.left + width > box.left
    && candidate.top < box.bottom && candidate.top + cardHeight > box.top
  ));
  const selected = candidates.find(clearOfImportantContent) || candidates[0];
  return { ...selected, bottom: 'auto' };
}

/** An informational, keyboard accessible tour. It never reads page field values. */
export default function Tutorial({ id, title = 'Page guide', steps = [], autoStart = true }) {
  const [open, setOpen] = useState(false);
  const [index, setIndex] = useState(0);
  const [target, setTarget] = useState(null);
  const [targetAvailable, setTargetAvailable] = useState(false);
  const [position, setPosition] = useState(null);
  const triggerRef = useRef(null);
  const dialogRef = useRef(null);
  const autoStartedId = useRef(null);
  const currentStep = steps[index];
  const currentTarget = currentStep?.target;

  useEffect(() => {
    if (!autoStart || !id || autoStartedId.current === id) return;
    autoStartedId.current = id;
    if (wasSeen(id)) return undefined;

    let started = false;
    const timer = window.setTimeout(() => {
      started = true;
      window.dispatchEvent(new Event('sv:tutorial-start'));
      setIndex(0);
      setOpen(true);
    }, 0);
    return () => {
      window.clearTimeout(timer);
      if (!started && autoStartedId.current === id) autoStartedId.current = null;
    };
  }, [autoStart, id]);

  const close = useCallback((result, restoreFocus = true) => {
    remember(id, result);
    setOpen(false);
    setTarget(null);
    if (restoreFocus) window.requestAnimationFrame(() => triggerRef.current?.focus());
  }, [id]);

  useEffect(() => {
    const finishFromFlow = (event) => {
      if (event.detail?.id === id) close('completed');
    };
    const skipFromFlow = (event) => {
      if (event.detail?.id === id) close('skipped');
    };
    const rememberOnPageExit = () => {
      if (open) remember(id, 'skipped');
    };
    window.addEventListener('sv:tutorial-finish', finishFromFlow);
    window.addEventListener('sv:tutorial-skip', skipFromFlow);
    window.addEventListener('pagehide', rememberOnPageExit);
    return () => {
      window.removeEventListener('sv:tutorial-finish', finishFromFlow);
      window.removeEventListener('sv:tutorial-skip', skipFromFlow);
      window.removeEventListener('pagehide', rememberOnPageExit);
    };
  }, [close, id, open]);

  const refreshTarget = useCallback(() => {
    if (!open || !currentStep) return;
    const avoid = [...document.querySelectorAll(
      '[role="alert"], [role="alertdialog"], [aria-modal="true"], .sv-alert-error, .sv-alert-warning, .sv-mfa-warning, [data-tutorial="rotation-confirm"]',
    )]
      .filter(isVisible)
      .map((element) => {
        const box = element.getBoundingClientRect();
        return { left: box.left - 8, right: box.right + 8, top: box.top - 8, bottom: box.bottom + 8 };
      });
    const element = currentTarget ? document.querySelector(currentTarget) : null;
    const enabled = element && !element.disabled && element.getAttribute('aria-disabled') !== 'true';
    if (!enabled || !isVisible(element)) {
      setTarget(null);
      setTargetAvailable(false);
      setPosition(getPosition(null, Math.min(340, window.innerHeight * 0.7), avoid));
      return;
    }
    const bounds = element.getBoundingClientRect();
    setTarget({ top: bounds.top, left: bounds.left, width: bounds.width, height: bounds.height });
    setTargetAvailable(true);
    setPosition(getPosition(bounds, Math.min(340, window.innerHeight * 0.7), avoid));
  }, [currentStep, currentTarget, open]);

  useEffect(() => {
    if (!open) return undefined;
    let frame;
    let opacityRetries = 0;
    const settleTarget = () => {
      const element = currentTarget ? document.querySelector(currentTarget) : null;
      const enabled = element && !element.disabled && element.getAttribute('aria-disabled') !== 'true';
      if (enabled) {
        const bounds = element.getBoundingClientRect();
        const style = window.getComputedStyle(element);
        const stillEntering = bounds.width > 0 && bounds.height > 0
          && style.display !== 'none' && style.visibility !== 'hidden' && style.opacity === '0';
        if (stillEntering && opacityRetries < 30) {
          opacityRetries += 1;
          frame = window.requestAnimationFrame(settleTarget);
          return;
        }
        if (!isVisible(element)) {
          element.scrollIntoView({ block: 'center', behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
        }
      }
      refreshTarget();
    };
    frame = window.requestAnimationFrame(settleTarget);
    window.addEventListener('resize', refreshTarget);
    window.addEventListener('scroll', refreshTarget, true);
    return () => {
      window.cancelAnimationFrame(frame);
      window.removeEventListener('resize', refreshTarget);
      window.removeEventListener('scroll', refreshTarget, true);
    };
  }, [currentTarget, open, refreshTarget]);

  useEffect(() => {
    if (!open || !document.body) return undefined;
    const dismissForConfirmation = () => {
      if (document.querySelector('[role="alertdialog"], [aria-modal="true"]')) {
        close('skipped', false);
      }
    };
    const observer = new MutationObserver(dismissForConfirmation);
    observer.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['aria-modal', 'role'] });
    return () => observer.disconnect();
  }, [close, open]);

  useEffect(() => {
    if (!open) return undefined;
    const onKeyDown = (event) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        close('skipped');
      } else if (!(event.target instanceof HTMLElement && event.target.matches('input, textarea, select, [contenteditable="true"]'))) {
        if (event.key === 'ArrowRight') {
          event.preventDefault();
          if (index < steps.length - 1) setIndex((value) => value + 1);
          else close('completed');
        } else if (event.key === 'ArrowLeft' && index > 0) {
          event.preventDefault();
          setIndex((value) => value - 1);
        }
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [close, index, open, steps.length]);

  useEffect(() => {
    if (open) dialogRef.current?.focus();
  }, [index, open]);

  const start = (event) => {
    triggerRef.current = event.currentTarget;
    window.dispatchEvent(new Event('sv:tutorial-start'));
    setIndex(0);
    setOpen(true);
  };

  const previous = () => setIndex((value) => Math.max(0, value - 1));
  const next = () => {
    if (index >= steps.length - 1) close('completed');
    else setIndex((value) => value + 1);
  };

  if (!id || steps.length === 0) return null;

  return (
    <>
      <button ref={triggerRef} type="button" className="sv-tutorial-trigger" onClick={start} aria-label={`Help: ${title}`}>
        <span aria-hidden="true">?</span> Help
      </button>
      {open && currentStep && (
        <div className="sv-tutorial-layer">
          {targetAvailable && target ? (
            <>
              <div className="sv-tutorial-dim sv-tutorial-dim-top" style={{ height: Math.max(0, target.top - 9) }} />
              <div className="sv-tutorial-dim sv-tutorial-dim-left" style={{ top: Math.max(0, target.top - 9), width: Math.max(0, target.left - 9), height: target.height + 18 }} />
              <div className="sv-tutorial-dim sv-tutorial-dim-right" style={{ top: Math.max(0, target.top - 9), left: target.left + target.width + 9, height: target.height + 18 }} />
              <div className="sv-tutorial-dim sv-tutorial-dim-bottom" style={{ top: target.top + target.height + 9 }} />
              <div
                className="sv-tutorial-spotlight"
                aria-hidden="true"
                style={{ top: target.top - 5, left: target.left - 5, width: target.width + 10, height: target.height + 10 }}
              />
            </>
          ) : <div className="sv-tutorial-dim sv-tutorial-dim-full" />}

          <section
            ref={dialogRef}
            className="sv-tutorial-card"
            role="dialog"
            aria-modal="false"
            aria-labelledby="sv-tutorial-title"
            aria-describedby="sv-tutorial-description"
            tabIndex={-1}
            style={position || undefined}
          >
            <div className="sv-tutorial-card-top">
              <span className="sv-tutorial-kicker">{title}</span>
              <button type="button" className="sv-tutorial-close" onClick={() => close('skipped')} aria-label="Close tutorial">×</button>
            </div>
            <div className="sv-tutorial-progress" aria-label={`Step ${index + 1} of ${steps.length}`}>
              <div className="sv-tutorial-progress-track"><span style={{ width: `${((index + 1) / steps.length) * 100}%` }} /></div>
              <span>Step {index + 1} of {steps.length}</span>
            </div>
            <h2 id="sv-tutorial-title">{currentStep.title}</h2>
            <p id="sv-tutorial-description">{currentStep.text}</p>
            {!targetAvailable && currentTarget && (
              <p className="sv-tutorial-unavailable" role="status">This control is not available in the current view. You can continue reading the guide.</p>
            )}
            <div className="sv-tutorial-actions">
              <button type="button" className="sv-btn sv-btn-ghost" onClick={() => close('skipped')}>Skip</button>
              <div className="sv-tutorial-navigation">
                {index > 0 && <button type="button" className="sv-btn sv-btn-ghost" onClick={previous}>Previous</button>}
                <button type="button" className="sv-btn sv-btn-primary" onClick={next}>{index === steps.length - 1 ? 'Finish' : 'Next'}</button>
              </div>
            </div>
          </section>
        </div>
      )}
    </>
  );
}
