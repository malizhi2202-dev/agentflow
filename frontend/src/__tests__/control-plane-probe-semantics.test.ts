import { describe, expect, it } from 'vitest';
import { getHealthColor, getHealthLabel } from '../pages/AgentControlPlane';
describe('control plane probe semantics', () => {
  it('keeps unconfigured and unknown probes neutral', () => {
    expect(getHealthLabel('skipped')).toBe('未配置探针');
    expect(getHealthColor('skipped')).toBe('var(--text-muted)');
    expect(getHealthColor('unknown')).toBe('var(--text-muted)');
    expect(getHealthColor('unhealthy')).toBe('var(--red)');
    expect(getHealthColor('healthy')).toBe('var(--green)');
  });
});
