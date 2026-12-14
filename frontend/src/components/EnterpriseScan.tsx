import { useTranslation } from '../language';
import { useEffect, useState } from 'react';
import { QRCodeSVG } from 'qrcode.react';

export default function EnterpriseScan({ name, url, action, close, bound }: {
  name: string; url: string; action: (value: string) => Promise<{status:string;label?:string}>;
  close: () => void; bound: () => void;
}) {
  const uiText = useTranslation();
  const [label, setLabel] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let done = false;
    let timer: number;
    async function poll() {
      try {
        const response = await action('poll');
        if (done) return;
        if (response.status === 'scanned' && response.label) return setLabel(response.label);
        if (response.status === 'expired') return setError('二维码已过期，请重新扫码');
        if (response.status === 'error') return setError('未完成授权，请检查应用权限和账号后重试');
        timer = window.setTimeout(poll, 2200);
      } catch (e) {
        if (!done) setError(e instanceof Error ? e.message : '无法查询授权状态');
      }
    }
    timer = window.setTimeout(poll, 1800);
    return () => { done = true; window.clearTimeout(timer); };
  }, [url]);
  async function confirm() {
    setBusy(true);
    try {
      const result = await action('confirm');
      if (result.status === 'bound') bound();
      else setError('授权已过期，请重新扫码');
    } catch (e) { setError(e instanceof Error ? e.message : '绑定失败'); }
    finally { setBusy(false); }
  }
  return <div className="pc-box" style={{justifyItems:'center'}} aria-label={name+'扫码授权'}>
    <strong>{name} · {label ? '核对本人账号' : uiText('扫码接入', 'Scan to connect')}</strong>
    {error ? <div role="alert">{error}</div> : label ? <>
      <b>{label}</b><small>确认后，此账号可以你的权限使用个人助手。</small>
      <button className="btn btn-primary" disabled={busy} type="button" onClick={confirm}>确认绑定</button>
    </> : <>
      <QRCodeSVG value={url} size={224} marginSize={4} title={name+'授权二维码'} style={{maxWidth:'100%',height:'auto'}} />
      <small>请在 5 分钟内用{name}扫码授权，然后在这里确认。</small>
    </>}
    <button className="btn btn-sm" type="button" disabled={busy} onClick={() => {
      void action('cancel').catch(() => {}); close();
    }}>取消扫码</button>
  </div>;
}
