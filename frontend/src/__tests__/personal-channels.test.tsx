import { afterEach, it, vi, expect } from 'vitest';
import { cleanup, render, screen, fireEvent } from '@testing-library/react';
import PersonalChannels from '../components/PersonalChannels';

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const items = ['wechat','dingtalk','feishu'].map(provider=>({ provider, configured: provider !== 'feishu', enabled:true }));
function setup(self: boolean) {
  const fetch = vi.fn(async (url: string) => new Response(JSON.stringify(
    url.endsWith('chat') ? { reply:'1. 研发群' } : url.endsWith('dingtalk') ? { code:'TEST-PAIR' } : { self, items }
  )));
  vi.stubGlobal('fetch', fetch);
  render(<PersonalChannels uid="alice" admin />);
  return fetch;
}
it.each(['飞书','钉钉'])('shows the %s QR and waits for account confirmation', async name => {
  vi.stubGlobal('fetch',vi.fn(async (url:string, opts?: RequestInit) => {
    const action = JSON.parse(String(opts?.body || '{}')).action;
    return new Response(JSON.stringify(action === 'start' ? {url:'https://example.org/authorize',ticket:'ticket'} :
      action === 'poll' ? {status:'scanned', label:'Alice · 1234'} :
      {self:true,items:items.map(item=>({...item,configured:true,qr_ready:true}))}));
  }));
  render(<PersonalChannels uid="alice" admin />);
  fireEvent.click(await screen.findByRole('button',{name:name+'扫码接入'}));
  expect(await screen.findByTitle(name+'授权二维码')).toBeInTheDocument();
  expect(screen.queryByText('确认绑定')).toBeNull();
  expect(await screen.findByText('Alice · 1234', {}, {timeout:3500})).toBeInTheDocument();
  expect(screen.getByText('确认绑定')).toBeInTheDocument();
});
it('limits pairing and the private assistant to the signed-in user', async () => {
  setup(false);
  await screen.findByText('微信');
  expect(screen.queryByText('扫码接入')).toBeNull();
  expect(screen.queryByText('打开助手')).toBeNull();
  expect(screen.getByText('待配置机器人')).toBeInTheDocument();
});
it('discovers groups through the assistant and generates private pairing instructions', async () => {
  const fetch = setup(true);
  fireEvent.click(await screen.findByText('打开助手'));
  fireEvent.click(screen.getByText('我的群'));
  expect(await screen.findByText('1. 研发群')).toBeInTheDocument();
  fireEvent.click(screen.getByText('获取配对码'));
  expect(await screen.findByText('绑定 TEST-PAIR')).toBeInTheDocument();
  expect(fetch).toHaveBeenCalledWith('/api/personal-channels/users/alice/dingtalk',
    expect.objectContaining({body:JSON.stringify({action:'pair'})}));
});
