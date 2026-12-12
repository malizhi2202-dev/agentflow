import { render, screen, fireEvent } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import ReadableContent from '../components/ui/ReadableContent';

describe('任务结构化内容', () => {
  it('显示摘要并保留完整原文', () => {
    const value = JSON.stringify({ title: '更新任务', result: [1, 2], message: '[提示] 数据已同步', count: 0, id: 33 });
    const { container } = render(<ReadableContent content={value} />);
    expect(screen.getByText('更新任务')).toBeVisible();
    expect(screen.getByText('2 项')).toBeVisible();
    expect(screen.getByText('[提示] 数据已同步')).toBeVisible();
    const raw = container.querySelector('pre');
    expect(raw).not.toBeVisible();
    fireEvent.click(screen.getByText(/查看原始数据/));
    expect(raw).toBeVisible();
    expect(raw?.textContent).toEqual(value);
  });

  it('保留普通文本和未完成的输入', () => {
    const { rerender } = render(<ReadableContent content="[未完成] 文字" />);
    expect(screen.getByText('[未完成] 文字')).toBeVisible();
    rerender(<ReadableContent content="{无效}"><em>原有展示</em></ReadableContent>);
    expect(screen.getByText('原有展示')).toBeVisible();
  });

  it('识别 JSON 代码块中的数组', () => {
    render(<ReadableContent content={'\x60\x60\x60json\n[{"status":"done"}]\n\x60\x60\x60'} />);
    expect(screen.getByText('1 个字段')).toBeVisible();
  });
});
