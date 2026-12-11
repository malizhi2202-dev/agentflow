import { describe, expect, it } from 'vitest';
import { utcTimestamp } from '../utils/utcTimestamp';
describe('API UTC timestamps', () => {
  it('normalizes naive UTC and preserves explicit offsets', () => {
    expect(utcTimestamp('2026-12-09T07:40:46').toISOString()).toBe('2026-12-09T07:40:46.000Z');
    expect(utcTimestamp('2026-12-09T15:40:46+08:00').toISOString()).toBe('2026-12-09T07:40:46.000Z');
    expect(utcTimestamp('2026-12-09T07:40:46Z').toISOString()).toBe('2026-12-09T07:40:46.000Z');
  });
});
