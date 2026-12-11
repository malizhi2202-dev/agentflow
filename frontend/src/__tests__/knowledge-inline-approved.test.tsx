import { render, screen, fireEvent } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import KnowledgeSpacesSection from '../components/knowledge/KnowledgeSpacesSection';
vi.mock('../components/project/ProjectMemorySpace', () => ({ default: ({ projectId }: { projectId: number }) => <div>资料空间 {projectId}</div> }));
describe('project knowledge browsing', () => {
  it('switches documents inline and navigates only with the separate project action', () => {
    const open = vi.fn();
    render(<KnowledgeSpacesSection projects={[{ id: 1, name: '项目甲' }, { id: 2, name: '项目乙' }]} loading={false} search="" onOpenProject={open} />);
    fireEvent.change(screen.getByRole('combobox', { name: '选择项目空间' }), { target: { value: '2' } });
    expect(screen.getByText('资料空间 2')).toBeTruthy();
    expect(open).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: '查看项目 ↗' }));
    expect(open).toHaveBeenCalledWith(2);
  });
});

it('selects any project without a second paginated sidebar', () => {
  render(<KnowledgeSpacesSection projects={Array.from({ length: 21 }, (_, index) => ({ id: index + 1, name: `项目${index + 1}` }))} loading={false} search="" />);
  fireEvent.change(screen.getByRole('combobox', { name: '选择项目空间' }), { target: { value: '2' } });
  expect(screen.getByText('资料空间 2')).toBeTruthy();
  fireEvent.change(screen.getByRole('combobox', { name: '选择项目空间' }), { target: { value: '21' } });
  expect(screen.queryByText('资料空间 2')).toBeNull();
  expect(screen.getByText('资料空间 21')).toBeTruthy();
});
