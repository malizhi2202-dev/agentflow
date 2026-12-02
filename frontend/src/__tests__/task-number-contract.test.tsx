import { describe, expect, it } from 'vitest';
import { taskIdentifier } from '../stores/collab';

describe('task number contract', () => {
  it('uses the canonical identifier and falls back for legacy task responses', () => {
    expect(taskIdentifier({ id: 17, number: 17, identifier: 'AF-17' })).toBe('AF-17');
    expect(taskIdentifier({ id: 18 })).toBe('TASK-18');
  });
});
