import { afterEach, describe, expect, it, vi } from 'vitest';
import { StrictMode } from 'react';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import GroupAttachments from '../components/chat/GroupAttachments';

const audio = { id: '00000000-0000-0000-0000-000000000001', conversation_id: 41, message_id: 1,
  filename: 'voice.webm', content_type: 'audio/webm', size_bytes: 1024, status: 'uploaded',
  download_url: '/api/chat/groups/41/attachments/00000000-0000-0000-0000-000000000001?workspace_id=7' };
const video = { ...audio, id: '00000000-0000-0000-0000-000000000002', filename: 'demo.webm', content_type: 'video/webm',
  download_url: '/api/chat/groups/41/attachments/00000000-0000-0000-0000-000000000002?workspace_id=7' };
afterEach(() => { cleanup(); vi.restoreAllMocks(); });
const playing = (element: HTMLMediaElement) => {
  Object.defineProperty(element, 'paused', { configurable: true, value: false });
  Object.defineProperty(element, 'networkState', { configurable: true, value: 2 });
  return { pause: vi.spyOn(element, 'pause').mockImplementation(() => {}), load: vi.spyOn(element, 'load').mockImplementation(() => {}) };
};

describe('群音视频附件原生回放', () => {
  it('StrictMode重挂副作用后仍保留媒体地址，真实卸载时清除', () => {
    const view = render(<StrictMode><GroupAttachments conversationId={41} attachments={[audio]} /></StrictMode>);
    const player = screen.getByLabelText('音频播放：voice.webm');
    expect(player.getAttribute('src')).toContain(audio.download_url);
    view.unmount(); expect(player).not.toHaveAttribute('src');
  });
  it('音频视频均有controls和metadata预加载，长文件不自动播放，保留下载及未分析标识', () => {
    render(<GroupAttachments conversationId={41} attachments={[audio, { ...video, size_bytes: 90 * 1024 * 1024 }]} />);
    for (const label of ['音频播放：voice.webm', '视频播放：demo.webm']) {
      const player = screen.getByLabelText(label);
      expect(player).toHaveAttribute('controls'); expect(player).toHaveAttribute('preload', 'metadata');
      expect(player).not.toHaveAttribute('autoplay');
    }
    expect(screen.getByText('音频未转写')).toBeInTheDocument(); expect(screen.getByText('视频未分析')).toBeInTheDocument();
    expect(screen.getAllByRole('link', { name: /下载/ })).toHaveLength(2);
  });
  it('跨群、外域、错误附件路径与已删除文件均不创建播放器', () => {
    const cases = [{ ...audio, conversation_id: 42 }, { ...audio, download_url: 'https://outside.test/audio.webm' },
      { ...audio, download_url: '/api/chat/groups/41/attachments/wrong?workspace_id=7' }, { ...audio, status: 'deleted' }];
    for (const file of cases) {
      const view = render(<GroupAttachments conversationId={41} attachments={[file]} />);
      expect(view.container.querySelector('audio,video')).toBeNull(); expect(screen.queryByRole('link', { name: /下载/ })).not.toBeInTheDocument();
      view.unmount();
    }
  });
  it('播放中的附件删除会暂停、清src和网络资源并卸载播放器', () => {
    const { rerender } = render(<GroupAttachments conversationId={41} attachments={[audio]} />);
    const player = screen.getByLabelText('音频播放：voice.webm') as HTMLMediaElement;
    const { pause, load } = playing(player);
    rerender(<GroupAttachments conversationId={41} attachments={[{ ...audio, status: 'deleted' }]} />);
    expect(pause).toHaveBeenCalledOnce(); expect(load).toHaveBeenCalledOnce(); expect(player).not.toHaveAttribute('src');
    expect(screen.queryByLabelText('音频播放：voice.webm')).not.toBeInTheDocument(); expect(screen.getByText('已删除')).toBeInTheDocument();
  });
  it('群撤权后父层清空消息或离开群时停止并卸载视频', () => {
    const { rerender } = render(<GroupAttachments conversationId={41} attachments={[video]} />);
    const player = screen.getByLabelText('视频播放：demo.webm') as HTMLMediaElement;
    const { pause, load } = playing(player);
    rerender(<GroupAttachments conversationId={41} attachments={[]} />);
    expect(pause).toHaveBeenCalledOnce(); expect(load).toHaveBeenCalledOnce(); expect(player).not.toHaveAttribute('src');
    expect(screen.queryByLabelText('视频播放：demo.webm')).not.toBeInTheDocument();
  });
  it('地址资格变化立即清理旧播放器', () => {
    const { rerender } = render(<GroupAttachments conversationId={41} attachments={[audio]} />);
    const player = screen.getByLabelText('音频播放：voice.webm') as HTMLMediaElement;
    const { pause } = playing(player);
    rerender(<GroupAttachments conversationId={42} attachments={[audio]} />);
    expect(pause).toHaveBeenCalledOnce(); expect(player).not.toHaveAttribute('src');
  });
  it('解码或下载失败卸载播放器并显示可下载的失败态', () => {
    render(<GroupAttachments conversationId={41} attachments={[video]} />);
    const player = screen.getByLabelText('视频播放：demo.webm') as HTMLMediaElement;
    const { pause } = playing(player); fireEvent.error(player);
    expect(screen.queryByLabelText('视频播放：demo.webm')).not.toBeInTheDocument(); expect(pause).toHaveBeenCalledOnce();
    expect(screen.getByText(/播放不可用/)).toBeInTheDocument(); expect(screen.getByRole('link', { name: '下载 demo.webm' })).toBeInTheDocument();
  });
});
