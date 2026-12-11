// @vitest-environment jsdom
import { describe, expect, it } from 'vitest';

const appSources = Object.entries(import.meta.glob('../**/*.{js,jsx}', {
  eager: true,
  query: '?raw',
  import: 'default',
}))
  .filter(([path]) => !path.includes('.test.'))
  .map(([, source]) => source)
  .join('\n');

describe('tutorial target coverage', () => {
  it('resolves every declared tutorial target to a rendered data-tutorial marker', () => {
    const targets = [...appSources.matchAll(/target:\s*['"]\[data-tutorial=["']([\w-]+)["']\]['"]/g)]
      .map((match) => match[1]);
    const markers = new Set([...appSources.matchAll(/data-tutorial=["']([\w-]+)["']/g)]
      .map((match) => match[1]));
    const missing = [...new Set(targets)].filter((target) => !markers.has(target));

    expect(targets.length).toBeGreaterThan(0);
    expect(missing).toEqual([]);
  });
});
