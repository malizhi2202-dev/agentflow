import { useTranslation } from '../../language';
import { useAtMenu, type AtItem } from '../AtMenu';
import { useEffect, useRef, useState } from 'react';
import { AtSign, Send, X, Paperclip, File as FileIcon } from 'lucide-react';
import type { GroupMessage, GroupMessageDraft, GroupUpload } from './types';
import GroupVoiceRecorder from './GroupVoiceRecorder';

export interface MentionOption { id: number; name: string; kind: 'user' | 'agent'; available: boolean }
export default function GroupComposer({ options, reply, onCancelReply, onSend, onDiscard, initialDraft, focusOnMount, uncertain, disabled, sending, failed,
  uploads = [], onFiles, onRemoveUpload, onRetryUpload, active = true,
}: { options: MentionOption[]; reply: Pick<GroupMessage, 'id' | 'content'> | null; onCancelReply: () => void;
  onSend: (draft?: GroupMessageDraft) => Promise<boolean>; onDiscard: () => void; uncertain: boolean;
  initialDraft?: GroupMessageDraft | null;
  focusOnMount?: boolean;
  active?: boolean;
  uploads?: GroupUpload[];
  onFiles?: (files: File[]) => void;
  onRemoveUpload?: (id: string) => void;
  onRetryUpload?: (id: string) => void;
  disabled: boolean; sending: boolean; failed: boolean }) {
  const uiText = useTranslation();
  const [content, setContent] = useState(initialDraft?.content || '');
  const [mentions, setMentions] = useState<number[]>(initialDraft?.mentions || []);
  const [mentionAll, setMentionAll] = useState(initialDraft?.mention_all || false);
  const [picker, setPicker] = useState(false);
  const [search, setSearch] = useState('');
  const [activeOption, setActiveOption] = useState(0);
  const [voicePending, setVoicePending] = useState(false);

  const textarea = useRef<HTMLTextAreaElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  useEffect(() => { if (focusOnMount) textarea.current?.focus(); }, [focusOnMount]);
  const choices = [{ id: 0, name: '所有人', kind: 'user' as const, available: true }, ...options]
    .filter(option => option.name.toLowerCase().includes(search.toLowerCase()));
  const locked = disabled || sending || failed;
  const attachmentIds = uploads.flatMap(upload => upload.attachment ? [upload.attachment.id] : []);
  const filesPending = uploads.some(upload => upload.status !== 'uploaded');
  const canSend = !filesPending && !voicePending && (!!content.trim() || attachmentIds.length > 0);
  const submit = async (retry = false) => {
    if (disabled || sending || (!retry && (failed || !canSend))) return;
    const ok = await onSend(retry ? undefined : { content, mentions, mention_all: mentionAll,
      reply_to_message_id: reply?.id || null, ...(attachmentIds.length ? { attachment_ids: attachmentIds } : {}) });
    if (ok) { at.reset(); setContent(''); setMentions([]); setMentionAll(false); onCancelReply(); textarea.current?.focus(); }
  };
  const pick = (id: number) => {
    setMentionAll(id === 0);
    setMentions(ids => id === 0 ? [] : ids.includes(id) ? ids : [...ids, id]);
    setPicker(false);
    setSearch('');
  };
  const items: AtItem[] = [
    { id: 0, kind: '所有人', name: '所有人', hint: '群内成员和已授权的 Agent' },
    ...options.filter(option => option.available).map((option): AtItem => ({
      id: option.id, kind: option.kind === 'agent' ? 'Agent' : '成员', name: option.name,
      hint: option.kind === 'agent' ? '提及群内 Agent' : '提及群成员',
    })),
  ];
  const at = useAtMenu(textarea, content, setContent, items, Infinity, false, '', item => pick(Number(item.id)));
  const choose = (index: number) => {
    const choice = choices[index];
    if (!choice?.available) return;
    pick(choice.id); textarea.current?.focus();
  };
  return <form className="group-composer" onSubmit={event => { event.preventDefault(); void submit(); }}>
    {uploads.length > 0 && <ul className="group-upload-list" aria-label="待发送附件">
      {uploads.map(upload => <li key={upload.localId} className={`group-upload-item ${upload.status}`}>
        <FileIcon size={18} aria-hidden="true" /><span className="group-upload-name"><strong>{upload.filename}</strong>
          <small role="status">{upload.status === 'uploading' ? '正在上传' : upload.status === 'uploaded' ? '已上传 · 待发送' : upload.error || '上传失败'}</small></span>
        {upload.status === 'error' && upload.file && <button className="btn btn-ghost btn-sm" type="button" disabled={locked}
          aria-label={`重试上传 ${upload.filename}`} onClick={() => onRetryUpload?.(upload.localId)}>{uiText('重试', 'Retry')}</button>}
        <button className="btn btn-ghost btn-sm" type="button" disabled={locked}
          aria-label={`${upload.status === 'uploading' ? '取消上传' : '移除附件'} ${upload.filename}`}
          onClick={() => onRemoveUpload?.(upload.localId)}><X size={15} /></button>
      </li>)}
    </ul>}
    {reply && <div className="group-reply-draft"><span>回复 #{reply.id}：{reply.content.slice(0, 100)}</span>
      <button className="btn btn-ghost btn-sm" type="button" aria-label="取消引用" disabled={locked} onClick={onCancelReply}><X size={14} /></button></div>}
    {(mentionAll || mentions.length > 0) && <div className="group-mention-chips" aria-label="已选择的提及">
      {mentionAll && <button type="button" className="chip" disabled={locked} onClick={() => setMentionAll(false)}> @所有人 ×</button>}
      {mentions.map(id => <button type="button" key={id} className="chip" disabled={locked}
        aria-label={`移除提及 ${options.find(option => option.id === id)?.name || `成员 #${id}`}`}
        onClick={() => setMentions(ids => ids.filter(value => value !== id))}>
        @{options.find(option => option.id === id)?.name || `成员 #${id}`} ×</button>)}
    </div>}
    {picker && <div className="group-mention-picker" onKeyDown={event => {
      if (event.key === 'Escape') { event.preventDefault(); setPicker(false); textarea.current?.focus(); }
      if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
        event.preventDefault(); setActiveOption(index => choices.length
          ? (index + (event.key === 'ArrowDown' ? 1 : -1) + choices.length) % choices.length : 0);
      }
      if (event.key === 'Enter') { event.preventDefault(); choose(activeOption); }
    }}>
      <input className="input" autoFocus aria-label="搜索提及成员" role="combobox" aria-expanded="true"
        aria-controls="group-mention-options" aria-activedescendant={choices[activeOption] ? `group-mention-${choices[activeOption].id}` : undefined}
        value={search} onChange={event => { setSearch(event.target.value); setActiveOption(0); }} />
      <div role="listbox" id="group-mention-options" aria-label="提及候选">
        {choices.map((option, index) => <button type="button" role="option" tabIndex={-1} id={`group-mention-${option.id}`}
          aria-selected={index === activeOption} aria-disabled={!option.available} key={option.id}
          onClick={() => choose(index)} className="group-mention-option">
          @{option.name} <span className="group-muted">{option.id ? option.kind === 'agent' ? 'Agent' : uiText('人类', 'Human') : ''}
            {!option.available ? ' · 未授权' : ''}</span>
        </button>)}
        {!choices.length && <p className="group-muted">没有匹配的成员</p>}
      </div>
    </div>}
    {onFiles && <GroupVoiceRecorder active={active} disabled={locked || uploads.length >= 10}
      onFile={file => onFiles([file])} onPendingChange={setVoicePending} />}
    {active && !locked && !picker && at.menu}
    <textarea ref={textarea} aria-label="输入群消息" placeholder="输入 @ 提及群成员或所有人…"
      value={content} maxLength={4000} disabled={locked}
      {...at.props}
      onKeyDown={event => {
        if (at.keyDown(event)) return;
        if (event.key === 'Enter' && !event.shiftKey) {
          event.preventDefault(); void submit();
        }
      }} />
    <div className="group-compose-footer">
      {onFiles && <><input ref={fileInput} type="file" multiple tabIndex={-1} className="group-file-input" aria-label="选择群附件"
        disabled={locked || uploads.length >= 10} onChange={event => {
          const files = Array.from(event.target.files || []); event.target.value = ''; if (files.length) onFiles(files);
        }} /><button type="button" className="btn btn-ghost btn-sm" aria-label={uiText('添加附件', 'Attach file')}
          title="每条消息最多 10 个附件；图片最大 20 MiB，其他文件最大 100 MiB" disabled={locked || uploads.length >= 10}
          onClick={() => fileInput.current?.click()}><Paperclip size={16} /><span>附件</span></button></>}
      <button type="button" className="btn btn-ghost btn-sm" disabled={locked} aria-expanded={picker}
        onClick={() => { setPicker(value => !value); setActiveOption(0); }}><AtSign size={16} /> 提及成员</button>
      <span className="group-muted">{uiText('Enter 发送 · Shift+Enter 换行', 'Enter to send · Shift+Enter for a new line')}</span>
      {failed ? <button type="button" className="btn btn-primary" disabled={disabled || sending}
        onClick={() => void submit(true)}>重试发送</button>
        : <button type="submit" className="btn btn-primary" aria-label="发送群消息" disabled={locked || !canSend}>
          <Send size={16} /> {sending ? uiText('发送中…', 'Sending…') : uiText('发送', 'Send')}</button>}
    </div>
    {failed && <div className="group-failed-draft"><p role="status" className="group-muted">{uncertain
      ? '发送结果未确认。重试不会重复提交；放弃后重新发送，可能与先前已送达的消息重复。'
      : '发送被拒绝。可重试，或放弃本次草稿后重新编辑。'}</p>
      <button type="button" className="btn btn-ghost btn-sm" disabled={sending}
        onClick={() => { onDiscard(); requestAnimationFrame(() => textarea.current?.focus()); }}>放弃本次草稿</button></div>}
  </form>;
}
