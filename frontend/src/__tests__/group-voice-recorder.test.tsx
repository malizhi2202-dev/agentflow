import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import GroupVoiceRecorder from '../components/chat/GroupVoiceRecorder';
import GroupComposer from '../components/chat/GroupComposer';

class Recorder {
  static isTypeSupported = () => true;
  static instances: Recorder[] = [];
  state = 'inactive'; mimeType = 'audio/webm;codecs=opus';
  ondataavailable: ((event: { data: Blob }) => void) | null = null;
  onstop: (() => void) | null = null;
  onerror: (() => void) | null = null;
  constructor() { Recorder.instances.push(this); }
  start() { this.state = 'recording'; }
  stop() { this.state = 'inactive'; this.ondataavailable?.({ data: new Blob(['voice'], { type: this.mimeType }) }); this.onstop?.(); }
}
const getUserMedia = vi.fn();
const stopped = vi.fn();
const stream = () => ({ getTracks: () => [{ stop: stopped }] });
const onFile = vi.fn();
const onPendingChange = vi.fn();
const createUrl = vi.fn(() => 'blob:voice-preview');
const revokeUrl = vi.fn();
const props = { active: true, disabled: false, onFile, onPendingChange };
beforeEach(() => {
  vi.clearAllMocks(); Recorder.instances = [];
  getUserMedia.mockReset(); getUserMedia.mockResolvedValue(stream());
  vi.stubGlobal('navigator', { mediaDevices: { getUserMedia } });
  vi.stubGlobal('MediaRecorder', Recorder);
  vi.stubGlobal('URL', class extends URL {
    static createObjectURL = createUrl;
    static revokeObjectURL = revokeUrl;
  });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); vi.useRealTimers(); });
const start = async () => { fireEvent.click(screen.getByRole('button', { name: '开始录音' })); await screen.findByRole('button', { name: '停止录音' }); };

describe('群语音附件录制生命周期', () => {
  it('权限拒绝给出可重试提示，不回显浏览器原始错误', async () => {
    getUserMedia.mockRejectedValueOnce(new DOMException('device-private-details', 'NotAllowedError'));
    render(<GroupVoiceRecorder {...props} />);
    fireEvent.click(screen.getByRole('button', { name: '开始录音' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('麦克风权限');
    expect(screen.queryByText(/device-private-details/)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: '开始录音' })).toBeEnabled();
    expect(onFile).not.toHaveBeenCalled();
  });
  it('停止即释放设备，试听确认前不上传，音频文件经现有上传回调提交一次', async () => {
    render(<GroupVoiceRecorder {...props} />); await start();
    expect(onPendingChange).toHaveBeenLastCalledWith(true);
    fireEvent.click(screen.getByRole('button', { name: '停止录音' }));
    expect(stopped).toHaveBeenCalledTimes(1);
    expect(await screen.findByLabelText('录音试听')).toHaveAttribute('src', 'blob:voice-preview');
    expect(screen.getByText(/未转写/)).toBeInTheDocument(); expect(onFile).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: '添加到群消息' }));
    expect(onFile).toHaveBeenCalledTimes(1);
    const file = onFile.mock.calls[0][0] as File;
    expect(file.type).toBe('audio/webm'); expect(file.size).toBeGreaterThan(0); expect(file.name).toMatch(/\.webm$/);
    expect(revokeUrl).toHaveBeenCalledWith('blob:voice-preview');
    expect(onPendingChange).toHaveBeenLastCalledWith(false);
  });
  it('等待权限时取消，迟到的麦克风流也会关闭，不开始录音', async () => {
    let grant!: (value: ReturnType<typeof stream>) => void;
    getUserMedia.mockReturnValueOnce(new Promise(resolve => { grant = resolve; }));
    render(<GroupVoiceRecorder {...props} />);
    fireEvent.click(screen.getByRole('button', { name: '开始录音' }));
    fireEvent.click(screen.getByRole('button', { name: '取消录音' }));
    await act(async () => grant(stream()));
    expect(stopped).toHaveBeenCalledTimes(1); expect(Recorder.instances).toHaveLength(0); expect(onFile).not.toHaveBeenCalled();
  });
  it('切换工作标签时释放录音设备并清除未提交录音', async () => {
    const { rerender } = render(<GroupVoiceRecorder {...props} />); await start();
    rerender(<GroupVoiceRecorder {...props} active={false} />);
    expect(stopped).toHaveBeenCalledTimes(1); expect(onFile).not.toHaveBeenCalled();
    rerender(<GroupVoiceRecorder {...props} />);
    expect(screen.getByRole('button', { name: '开始录音' })).toBeEnabled();
    expect(screen.queryByLabelText('录音试听')).not.toBeInTheDocument();
  });
  it('取消后可重复录音，试听卸载时销毁对象 URL', async () => {
    const { unmount } = render(<GroupVoiceRecorder {...props} />); await start();
    fireEvent.click(screen.getByRole('button', { name: '取消录音' })); await start();
    fireEvent.click(screen.getByRole('button', { name: '停止录音' }));
    await screen.findByLabelText('录音试听'); unmount();
    expect(getUserMedia).toHaveBeenCalledTimes(2); expect(stopped).toHaveBeenCalledTimes(2);
    expect(revokeUrl).toHaveBeenCalledWith('blob:voice-preview'); expect(onFile).not.toHaveBeenCalled();
  });
  it('卸载后权限请求才返回，也释放设备', async () => {
    let grant!: (value: ReturnType<typeof stream>) => void;
    getUserMedia.mockReturnValueOnce(new Promise(resolve => { grant = resolve; }));
    const { unmount } = render(<GroupVoiceRecorder {...props} />);
    fireEvent.click(screen.getByRole('button', { name: '开始录音' })); unmount();
    await act(async () => grant(stream())); expect(stopped).toHaveBeenCalledTimes(1); expect(onFile).not.toHaveBeenCalled();
  });
  it('录制异常释放设备，用户可以重新开始', async () => {
    render(<GroupVoiceRecorder {...props} />); await start();
    act(() => Recorder.instances[0].onerror?.());
    expect(await screen.findByRole('alert')).toHaveTextContent('录音失败');
    expect(stopped).toHaveBeenCalledTimes(1); expect(screen.getByRole('button', { name: '开始录音' })).toBeEnabled();
  });
  it('不支持录音时给出附件上传替代入口提示', () => {
    vi.stubGlobal('MediaRecorder', undefined); render(<GroupVoiceRecorder {...props} />);
    expect(screen.getByRole('button', { name: '开始录音' })).toBeDisabled();
    expect(screen.getByText(/上传音频文件/)).toBeInTheDocument();
  });
  it('达到两分钟自动停止并释放设备', async () => {
    vi.useFakeTimers(); render(<GroupVoiceRecorder {...props} />);
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: '开始录音' })); });
    act(() => vi.advanceTimersByTime(120000));
    expect(stopped).toHaveBeenCalledTimes(1); expect(screen.getByLabelText('录音试听')).toBeInTheDocument();
    expect(onFile).not.toHaveBeenCalled();
  });
  it('浏览器页面转到后台时停止录制并释放设备', async () => {
    render(<GroupVoiceRecorder {...props} />); await start();
    vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden');
    fireEvent(document, new Event('visibilitychange'));
    expect(stopped).toHaveBeenCalledTimes(1); expect(onFile).not.toHaveBeenCalled();
    expect(screen.queryByRole('button', { name: '停止录音' })).not.toBeInTheDocument();
  });
  it('录音和试听期间阻止按钮及 Enter 发送已有文字，取消后恢复草稿发送', async () => {
    const send = vi.fn().mockResolvedValue(true);
    render(<GroupComposer options={[]} reply={null} onCancelReply={vi.fn()} onSend={send}
      onDiscard={vi.fn()} uncertain={false} disabled={false} sending={false} failed={false} onFiles={vi.fn()} />);
    const input = screen.getByRole('textbox', { name: '输入群消息' });
    fireEvent.change(input, { target: { value: '和语音一起发送的说明' } }); await start();
    expect(screen.getByRole('button', { name: '发送群消息' })).toBeDisabled();
    fireEvent.keyDown(input, { key: 'Enter' }); expect(send).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: '停止录音' }));
    expect(screen.getByRole('button', { name: '发送群消息' })).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: '取消录音' }));
    expect(input).toHaveValue('和语音一起发送的说明');
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: '发送群消息' })); });
    expect(send).toHaveBeenCalledTimes(1);
  });
});
