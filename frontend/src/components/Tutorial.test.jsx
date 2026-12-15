// @vitest-environment jsdom
import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import Tutorial from './Tutorial';

const twoSteps = [
  { title: 'First point', text: 'A short explanation.' },
  { title: 'Second point', text: 'Another short explanation.' },
];

beforeEach(() => {
  window.localStorage.clear();
  window.requestAnimationFrame = (callback) => window.setTimeout(() => callback(performance.now()), 0);
  window.cancelAnimationFrame = (id) => window.clearTimeout(id);
  window.matchMedia = vi.fn().mockImplementation((query) => ({
    matches: query.includes('prefers-reduced-motion'),
    media: query,
    onchange: null,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  }));
  HTMLElement.prototype.scrollIntoView = vi.fn();
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.localStorage.clear();
});

describe('Tutorial', () => {
  it('starts on the first visit and supports previous, next, and finish', async () => {
    const { unmount } = render(
      <React.StrictMode>
        <Tutorial id="first-visit" title="Vault guide" steps={twoSteps} />
      </React.StrictMode>,
    );
    await waitFor(() => expect(screen.getByRole('dialog')).toBeTruthy());
    expect(screen.getByText('Step 1 of 2')).toBeTruthy();
    expect(screen.getByText('First point')).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: 'Next' }));
    expect(screen.getByText('Step 2 of 2')).toBeTruthy();
    expect(screen.getByText('Second point')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Previous' }));
    expect(screen.getByText('First point')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Next' }));
    fireEvent.click(screen.getByRole('button', { name: 'Finish' }));

    expect(window.localStorage.getItem('shamirsecurity:tutorial:v1:first-visit')).toBe('completed');
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    unmount();

    render(<Tutorial id="first-visit" title="Vault guide" steps={twoSteps} />);
    await new Promise((resolve) => window.setTimeout(resolve, 10));
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('remembers Skip and allows the user to replay Help', async () => {
    render(<Tutorial id="replay" steps={twoSteps} />);
    await waitFor(() => expect(screen.getByRole('dialog')).toBeTruthy());
    fireEvent.click(screen.getByRole('button', { name: 'Skip' }));
    expect(window.localStorage.getItem('shamirsecurity:tutorial:v1:replay')).toBe('skipped');
    expect(screen.queryByRole('dialog')).toBeNull();

    fireEvent.click(screen.getByRole('button', { name: 'Help: Page guide' }));
    expect(screen.getByRole('dialog')).toBeTruthy();
    expect(screen.getByText('First point')).toBeTruthy();
  });

  it('supports arrow navigation and Escape without consuming arrow keys in fields', async () => {
    render(
      <>
        <input aria-label="Username" />
        <Tutorial id="keyboard" steps={twoSteps} />
      </>,
    );
    await waitFor(() => expect(screen.getByRole('dialog')).toBeTruthy());

    fireEvent.keyDown(window, { key: 'ArrowRight' });
    expect(screen.getByText('Step 2 of 2')).toBeTruthy();
    fireEvent.keyDown(screen.getByLabelText('Username'), { key: 'ArrowLeft' });
    expect(screen.getByText('Step 2 of 2')).toBeTruthy();
    fireEvent.keyDown(window, { key: 'ArrowLeft' });
    expect(screen.getByText('Step 1 of 2')).toBeTruthy();
    fireEvent.keyDown(window, { key: 'Escape' });
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(window.localStorage.getItem('shamirsecurity:tutorial:v1:keyboard')).toBe('skipped');
  });

  it('handles missing and disabled targets without blocking the guide', async () => {
    const step = [{ title: 'Unavailable control', text: 'You can still continue.', target: '[data-tutorial="missing"]' }];
    const { unmount } = render(<Tutorial id="missing-target" steps={step} />);
    await waitFor(() => expect(screen.getByRole('status').textContent).toContain('not available'));
    fireEvent.click(screen.getByRole('button', { name: 'Finish' }));
    unmount();

    render(
      <>
        <button type="button" data-tutorial="disabled-control" disabled>Unavailable control</button>
        <Tutorial
          id="disabled-target"
          steps={[{ ...step[0], target: '[data-tutorial="disabled-control"]' }]}
        />
      </>,
    );
    await waitFor(() => expect(screen.getByRole('status').textContent).toContain('not available'));
  });

  it('keeps the current step across an authentication stage transition', async () => {
    const stageOne = [{ title: 'Verify share', text: 'Choose the local share.' }, ...twoSteps];
    const stageTwo = [{ title: 'Verify code', text: 'Use the current authenticator code.' }, ...twoSteps];
    const { rerender } = render(<Tutorial id="unlock-flow" steps={stageOne} />);
    await waitFor(() => expect(screen.getByRole('dialog')).toBeTruthy());
    fireEvent.click(screen.getByRole('button', { name: 'Next' }));
    expect(screen.getByText('First point')).toBeTruthy();

    rerender(<Tutorial id="unlock-flow" steps={stageTwo} />);
    expect(screen.getByText('First point')).toBeTruthy();
    expect(screen.getByText('Step 2 of 3')).toBeTruthy();
  });

  it('stores only the tutorial outcome and never copies a field value into the overlay or storage', async () => {
    const secretValue = 'test-only-sensitive-value';  // pragma: allowlist secret
    render(
      <>
        <input type="password" aria-label="Master password" value={secretValue} readOnly />
        <Tutorial id="privacy" steps={[{ title: 'Password field', text: 'Enter your password on the page.' }]} />
      </>,
    );
    await waitFor(() => expect(screen.getByRole('dialog')).toBeTruthy());
    expect(screen.getByRole('dialog').textContent).not.toContain(secretValue);
    fireEvent.click(screen.getByRole('button', { name: 'Finish' }));

    expect(window.localStorage.length).toBe(1);
    expect(window.localStorage.key(0)).toBe('shamirsecurity:tutorial:v1:privacy');
    expect(window.localStorage.getItem('shamirsecurity:tutorial:v1:privacy')).toBe('completed');
    expect(window.localStorage.getItem('shamirsecurity:tutorial:v1:privacy')).not.toContain(secretValue);
  });

  it('does not run the highlighted control automatically', async () => {
    const action = vi.fn();
    render(
      <>
        <button type="button" data-tutorial="protected-action" onClick={action}>Rotate key</button>
        <Tutorial
          id="informational-only"
          steps={[{ title: 'Review first', text: 'This guide never performs the action.', target: '[data-tutorial="protected-action"]' }]}
        />
      </>,
    );
    await waitFor(() => expect(screen.getByRole('dialog')).toBeTruthy());
    expect(action).not.toHaveBeenCalled();
  });

  it('dismisses when a security confirmation opens and leaves focus with the confirmation', async () => {
    render(<Tutorial id="confirmation" steps={twoSteps} />);
    await waitFor(() => expect(screen.getByRole('dialog')).toBeTruthy());
    const confirmation = document.createElement('div');
    confirmation.setAttribute('role', 'dialog');
    confirmation.setAttribute('aria-modal', 'true');
    confirmation.tabIndex = -1;
    confirmation.textContent = 'Confirm this protected operation';
    document.body.appendChild(confirmation);
    confirmation.focus();

    await waitFor(() => expect(screen.queryByText('Confirm this protected operation')).toBeTruthy());
    await waitFor(() => expect(screen.queryByText('First point')).toBeNull());
    expect(window.localStorage.getItem('shamirsecurity:tutorial:v1:confirmation')).toBe('skipped');
    expect(document.activeElement).toBe(confirmation);
    confirmation.remove();
  });

  it('keeps the tutorial card clear of visible security warnings', async () => {
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function getRect() {
      if (this.matches?.('[data-tutorial="position-target"]')) {
        return { x: 490, y: 250, top: 250, right: 530, bottom: 280, left: 490, width: 40, height: 30, toJSON() {} };
      }
      if (this.classList?.contains('sv-mfa-warning')) {
        return { x: 0, y: 0, top: 0, right: 1024, bottom: 80, left: 0, width: 1024, height: 80, toJSON() {} };
      }
      return { x: 0, y: 0, top: 0, right: 0, bottom: 0, left: 0, width: 0, height: 0, toJSON() {} };
    });
    render(
      <>
        <div className="sv-mfa-warning">Important account warning</div>
        <button type="button" data-tutorial="position-target">Account control</button>
        <Tutorial id="warning-placement" steps={[{ title: 'Account control', text: 'Review the button.', target: '[data-tutorial="position-target"]' }]} />
      </>,
    );
    await waitFor(() => expect(screen.getByRole('dialog')).toBeTruthy());
    const card = screen.getByRole('dialog');
    expect(Number.parseFloat(card.style.top)).toBeGreaterThanOrEqual(88);
  });

  it('waits for animated targets to become visible before announcing them as unavailable', async () => {
    let frameCount = 0;
    window.requestAnimationFrame = (callback) => window.setTimeout(() => {
      frameCount += 1;
      if (frameCount >= 2) screen.getByRole('button', { name: 'Animated target' }).style.opacity = '1';
      callback(performance.now());
    }, 0);
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function getRect() {
      if (this.matches?.('[data-tutorial="animated-target"]')) {
        return { x: 140, y: 160, top: 160, right: 300, bottom: 200, left: 140, width: 160, height: 40, toJSON() {} };
      }
      return { x: 0, y: 0, top: 0, right: 0, bottom: 0, left: 0, width: 0, height: 0, toJSON() {} };
    });
    render(
      <>
        <button type="button" data-tutorial="animated-target" style={{ opacity: 0 }}>Animated target</button>
        <Tutorial id="animated-target-tour" steps={[{ title: 'Visible control', text: 'The target is animating.', target: '[data-tutorial="animated-target"]' }]} />
      </>,
    );
    await waitFor(() => expect(screen.getByRole('dialog')).toBeTruthy());
    await waitFor(() => expect(document.querySelector('.sv-tutorial-spotlight')).toBeTruthy());
    expect(screen.queryByRole('status')).toBeNull();
  });
});
