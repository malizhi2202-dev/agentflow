import { render, screen } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import MemoryAutomaticOverview from '../components/knowledge/MemoryAutomaticOverview';
describe('automatic memory overview', () => {
 it('shows real paused status and source failure without an extraction action', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({ running: false, paused_reasons: ['extractor_unconfigured'], interval_seconds: 45, memory_counts: { L1: 8 }, recent_conversations: [{ conversation_id: 7, kind: 'direct', error_code: 'model_timeout', last_attempt_at: null, next_attempt_at: null }] }) }));
  render(<MemoryAutomaticOverview />);
  expect(await screen.findByText('已暂停：尚未配置抽取模型')).toBeTruthy();
  expect(screen.getByText('8 条（含候选）')).toBeTruthy();
  expect(screen.queryByRole('button', { name: /抽取/ })).toBeNull();
  vi.unstubAllGlobals();
 });
});
