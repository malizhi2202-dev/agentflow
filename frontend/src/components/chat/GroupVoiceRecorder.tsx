import { useCallback, useEffect, useRef, useState } from 'react';
import { Mic, Square, X } from 'lucide-react';

type Phase = 'idle' | 'requesting' | 'recording' | 'review';
const formats = ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus', 'audio/mp4'];

/** Only records an audio attachment. No recognition, model call or background recording. */
export default function GroupVoiceRecorder({ active, disabled, onFile, onPendingChange }: {
  active: boolean; disabled: boolean; onFile: (file: File) => void; onPendingChange: (pending: boolean) => void;
}) {
  const [phase, setPhase] = useState<Phase>('idle');
  const [error, setError] = useState('');
  const [seconds, setSeconds] = useState(0);
  const [recording, setRecording] = useState<{ file: File; url: string } | null>(null);
  const generation = useRef(0);
  const media = useRef<MediaStream | null>(null);
  const recorder = useRef<MediaRecorder | null>(null);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);
  const previewUrl = useRef<string | null>(null);
  const supported = typeof MediaRecorder !== 'undefined' && !!navigator.mediaDevices?.getUserMedia;

  const releaseDevice = useCallback(() => {
    if (timer.current !== null) { clearInterval(timer.current); timer.current = null; }
    media.current?.getTracks().forEach(track => track.stop()); media.current = null;
  }, []);
  const dispose = useCallback(() => {
    const previous = recorder.current; recorder.current = null;
    if (previous) {
      previous.ondataavailable = null; previous.onstop = null; previous.onerror = null;
      if (previous.state !== 'inactive') previous.stop();
    }
    releaseDevice();
    if (previewUrl.current) URL.revokeObjectURL(previewUrl.current);
    previewUrl.current = null;
  }, [releaseDevice]);
  const cancel = useCallback(() => {
    ++generation.current; dispose(); setRecording(null); setPhase('idle'); setSeconds(0); setError('');
  }, [dispose]);
  useEffect(() => { onPendingChange(phase !== 'idle'); }, [phase, onPendingChange]);
  useEffect(() => { if (!active || disabled) cancel(); }, [active, disabled, cancel]);
  useEffect(() => () => { ++generation.current; dispose(); }, [dispose]);
  useEffect(() => {
    const hide = () => { if (document.visibilityState === 'hidden') cancel(); };
    document.addEventListener('visibilitychange', hide);
    return () => document.removeEventListener('visibilitychange', hide);
  }, [cancel]);

  const stop = () => {
    const current = recorder.current;
    if (current?.state === 'recording') current.stop();
    releaseDevice();
  };
  const start = async () => {
    if (!supported || !active || disabled || phase !== 'idle') return;
    const version = ++generation.current;
    setError(''); setSeconds(0); setPhase('requesting');
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (version !== generation.current) { stream.getTracks().forEach(track => track.stop()); return; }
      media.current = stream;
      const mimeType = formats.find(format => MediaRecorder.isTypeSupported(format));
      const next = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
      recorder.current = next;
      const chunks: Blob[] = [];
      next.ondataavailable = event => { if (version === generation.current && event.data.size) chunks.push(event.data); };
      next.onerror = () => {
        if (version !== generation.current) return;
        ++generation.current; dispose(); setPhase('idle'); setError('录音失败，请检查麦克风后重试');
      };
      next.onstop = () => {
        if (version !== generation.current) return;
        recorder.current = null; releaseDevice();
        // Strip codecs from the MIME sent to the upload endpoint's content sniffer.
        const type = (next.mimeType || chunks[0]?.type || 'audio/webm').split(';')[0];
        const blob = new Blob(chunks, { type });
        if (!blob.size) { setPhase('idle'); setError('没有录到声音，请重新录音'); return; }
        const extension = type === 'audio/mp4' ? 'm4a' : type === 'audio/ogg' ? 'ogg' : 'webm';
        const file = new File([blob], `语音-${Date.now()}.${extension}`, { type });
        const url = URL.createObjectURL(file); previewUrl.current = url;
        setRecording({ file, url }); setPhase('review');
      };
      next.start(1000); setPhase('recording');
      const began = Date.now();
      timer.current = setInterval(() => {
        const elapsed = Math.floor((Date.now() - began) / 1000); setSeconds(Math.min(elapsed, 120));
        if (elapsed >= 120) stop();
      }, 250);
    } catch (failure) {
      if (version !== generation.current) return;
      dispose(); setPhase('idle');
      setError(failure instanceof DOMException && ['NotAllowedError', 'SecurityError'].includes(failure.name)
        ? '未获得麦克风权限，请在浏览器中允许后重试'
        : '麦克风不可用，请检查设备或上传音频文件');
    }
  };

  return <div className="group-voice" aria-label="群语音录制">
    {phase === 'idle' ? <button type="button" className="btn btn-ghost btn-sm" aria-label="开始录音"
      disabled={!active || disabled || !supported} onClick={() => void start()}><Mic size={16} /> 录音</button>
      : <div className="group-voice-controls">
        <span role="status" className="group-muted">{phase === 'requesting' ? '等待麦克风权限…'
          : phase === 'recording' ? `正在录音 ${seconds} 秒 · 最长 2 分钟` : '录音未转写 · 作为音频附件发送'}</span>
        {phase === 'recording' && <button type="button" className="btn btn-sm" onClick={stop}>
          <Square size={14} /> 停止录音</button>}
        {phase === 'review' && recording && <>
          <audio controls preload="metadata" src={recording.url} aria-label="录音试听" />
          <button type="button" className="btn btn-primary btn-sm" disabled={disabled} onClick={() => {
            onFile(recording.file); cancel();
          }}>添加到群消息</button>
        </>}
        <button type="button" className="btn btn-ghost btn-sm" onClick={cancel}><X size={14} /> 取消录音</button>
      </div>}
    {!supported && <small className="group-muted">此浏览器无法录音，可上传音频文件。</small>}
    {error && <p role="alert" className="group-error">{error}</p>}
  </div>;
}
