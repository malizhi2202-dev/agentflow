import { act } from '@testing-library/react';

/** Flush already-resolved fetch/json promises from mock APIs inside React act(). */
export async function flushImmediateEffects(fetchMock?: { mock?: { results?: Array<{ value: unknown }> } }): Promise<void> {
  await act(async () => {
    const pending = fetchMock?.mock?.results?.map(result => Promise.resolve(result.value).catch(() => undefined)) || [];
    await Promise.all(pending);
    for (let i = 0; i < 6; i += 1) await Promise.resolve();
  });
}
