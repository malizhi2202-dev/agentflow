import { createServer } from '/home/malizhi/ai/agentflow/frontend/node_modules/vite/dist/node/index.js';
import react from '/home/malizhi/ai/agentflow/frontend/node_modules/@vitejs/plugin-react/dist/index.js';
import { chromium } from '/home/malizhi/.npm/_npx/e41f203b7505f1fb/node_modules/playwright/index.mjs';
import { writeFile } from 'node:fs/promises';
const entry = `import React from 'react'; import {createRoot} from 'react-dom/client';
import Center from '/src/pages/ConversationCenter.tsx'; import {useAuth} from '/src/stores/auth.ts';
import {setActiveWorkspaceId, installWorkspaceFetchContext} from '/src/lib/workspaceContext.ts';
import '/src/styles/tokens.css'; import '/src/styles/ui.css'; import '/src/styles/prototype.css'; import '/src/styles/visual-refresh.css';
setActiveWorkspaceId(7); installWorkspaceFetchContext(); useAuth.setState({currentUser:{id:'alice',name:'Alice',role:'user'}});
createRoot(document.getElementById('root')).render(React.createElement(Center));`;
const streams = new Set();
const server = await createServer({root:'/home/malizhi/ai/agentflow/frontend',configFile:false,plugins:[react(),{
 name:'group-qa', resolveId(id){if(id==='/group-qa-entry.js') return '\0group-qa-entry';},
 load(id){if(id==='\0group-qa-entry') return entry;},
 configureServer(vite){vite.middlewares.use(async(req,res,next)=>{if(req.url?.startsWith('/api/chat/groups/')&&req.url.includes('/events')){ res.writeHead(200,{'Content-Type':'text/event-stream','Cache-Control':'no-cache'});res.write(':connected\n\n');streams.add(res);const heartbeat=setInterval(()=>res.write(':ping\n\n'),10000);req.on('close',()=>{streams.delete(res);clearInterval(heartbeat);});return;} if(req.url!=='/group-message-qa.html') return next();
 res.setHeader('Content-Type','text/html');res.end(await vite.transformIndexHtml(req.url,
 '<!doctype html><html><head><meta charset="utf-8"><title>AgentFlow 群消息验收</title><meta name="viewport" content="width=device-width,initial-scale=1"><style>html,body,#root{height:100%;margin:0}</style></head><body><div id="root"></div><script type="module" src="/group-qa-entry.js"></script></body></html>'));});}
}],server:{host:'127.0.0.1',port:0,watch:{ignored:['**/node_modules/**','**/.git/**']}}});
await server.listen();
const port=server.httpServer.address().port;
const browser=await chromium.launch({headless:true,executablePath:'/home/malizhi/.cache/ms-playwright/chromium_headless_shell-1254/chrome-headless-shell-linux64/chrome-headless-shell'});
const page=await browser.newPage({viewport:{width:1440,height:960}});
const errors=[]; const expectedErrors=[]; let expectedFailures=0; let losePost=null; const requests=[]; const checks=[];
page.on('pageerror',e=>errors.push(e.message));page.on('console',m=>{if(['error','warning'].includes(m.type())){if(expectedFailures>0&&m.text().includes('ERR_FAILED')){expectedFailures--;expectedErrors.push(m.text());}else errors.push(m.text());}});
const group={id:41,kind:'group',workspace_id:7,owner_id:'alice',agent_id:null,channel_type:'web',title:'产品试用版协作',created_at:'',updated_at:''};
const members=[{id:1,conversation_id:41,user_id:'alice',member_kind:'user',role:'owner'},
 {id:2,conversation_id:41,user_id:'bob',member_kind:'user',role:'member'},
 {id:3,conversation_id:41,agent_id:9,member_kind:'agent',role:'member'}];
const agents=[{id:9,name:'研究 Agent',owner_id:'alice',workspace_id:7,runtime:'custom',status:'running'}];
const people=[{user_id:'alice',name:'Alice'},{user_id:'bob',name:'Bob'}];
let readCursor=0;
const message=(id,content,role='user',sender='bob')=>({id,conversation_id:41,role,content,sender_user_id:role==='user'?sender:null,
 agent_id:role==='agent'?9:null,status:'done',mentions:[],mention_all:false,reply_to_message_id:null,client_message_id:'seed-'+id,created_at:'2026-11-30T09:41:00'});
const messages=[...Array.from({length:8},(_,i)=>message(92+i,`协作记录 ${i+1}：我们先核对需求，再邀请大家确认方案。`)),
 message(100,'请整理这份需求，并请研究 Agent 核对主要问题。'),
 {...message(101,'我已整理出三个需要确认的问题：试用目标、交付范围与验收时间。','agent'),reply_to_message_id:100},
 message(102,'我来确认交付范围，先把需求与待确认问题列出来。','user','alice')];
const unread=()=>({unread_count:messages.filter(m=>m.id>readCursor&&m.sender_user_id!=='alice').length,last_read_message_id:readCursor,event_watermark:messages.length+readCursor});
await page.route('**/api/**',async route=>{
 const req=route.request(),url=new URL(req.url()),path=url.pathname,method=req.method(),body=req.postDataJSON();
 requests.push({path,method,body,workspace:req.headers()['x-workspace-id']});
 if(path.endsWith('/events'))return route.continue();
 let response=[],status=200;
 if(path==='/api/agents')response={agents};
 else if(path==='/api/chat/pinned-agents')response={agents:[]};
 else if(path==='/api/chat/groups')response=[group];
 else if(path==='/api/workspaces/7/members')response={members:people};
 else if(path.endsWith('/members'))response=members;
 else if(path.endsWith('/agent-grants'))response=[{agent_id:9,status:'authorized',capabilities:['chat'],version:1}];
 else if(path.endsWith('/unread'))response=unread();
 else if(path.endsWith('/read')){readCursor=Math.max(readCursor,body.last_read_message_id);response=unread();}
 else if(path.endsWith('/messages')){
  if(method==='POST'){
   if(losePost==='none'){losePost=null;return route.abort('failed');}
   let existing=messages.find(m=>m.client_message_id===body.client_message_id);
   if(!existing){existing={...message(messages.at(-1).id+1,body.content,'user','alice'),...body};messages.push(existing);status=201;}
   if(losePost==='commit'){losePost=null;return route.abort('failed');}
   response={message:existing,event_watermark:messages.length+readCursor};
  }else{
   const after=Number(url.searchParams.get('after_id')||0),before=Number(url.searchParams.get('before_id')||Infinity);
   const rows=messages.filter(m=>m.id>after&&m.id<before);
   response={messages:rows,has_more:false,next_before_id:rows[0]?.id||null,next_after_id:rows.at(-1)?.id||null,event_watermark:messages.length+readCursor};
  }
 }
 await route.fulfill({status,contentType:'application/json',body:JSON.stringify(response)});
});
try{
 await page.goto(`http://127.0.0.1:${port}/group-message-qa.html`);
 if(await page.title()!=='AgentFlow 群消息验收')throw Error('wrong page');
 await page.getByRole('button',{name:'产品试用版协作',exact:true}).click();
 await page.getByRole('textbox',{name:'输入群消息'}).waitFor();
 await page.getByText('我已整理出三个需要确认的问题：试用目标、交付范围与验收时间。',{exact:true}).waitFor();
 if(await page.getByRole('button',{name:'工作',exact:true}).isEnabled())throw Error('unfinished feature enabled');
 await page.waitForTimeout(200);
 await page.screenshot({path:'/tmp/agentflow-t04-2-desktop.png',fullPage:true});checks.push('三栏群聊/作者/引用与四页导航边界');
 await page.getByRole('button',{name:'回复消息 100'}).click();
 await page.getByRole('button',{name:'提及成员',exact:true}).click();
 await page.getByRole('combobox',{name:'搜索提及成员'}).fill('Bob');
 await page.getByRole('combobox',{name:'搜索提及成员'}).press('Enter');
 await page.getByRole('textbox',{name:'输入群消息'}).fill('请确认本周的试用时间。');
 await page.getByRole('button',{name:'发送群消息'}).click();
 await page.getByText('请确认本周的试用时间。',{exact:true}).waitFor();
 const sent=requests.find(r=>r.path==='/api/chat/groups/41/messages'&&r.method==='POST');
 if(sent.body.reply_to_message_id!==100||sent.body.mentions.join()!=='2'||!sent.body.client_message_id||'sender_user_id'in sent.body)throw Error('send contract');
 checks.push('键盘选择结构化@与引用，群API真实身份合同');
 await page.getByRole('log',{name:'群消息记录'}).evaluate(el=>{el.scrollTop=0;el.dispatchEvent(new Event('scroll'));});
 messages.push(message(104,'成员的新消息不会抢走你的阅读位置。'));
 for(const stream of streams)stream.write(`id: ${messages.length+readCursor}\nevent: message.created\ndata: ${JSON.stringify({conversation_id:41,message_id:104})}\n\n`);
 await page.getByText('成员的新消息不会抢走你的阅读位置。',{exact:true}).waitFor({timeout:12000});
 if(await page.getByRole('log',{name:'群消息记录'}).evaluate(el=>el.scrollTop)>50)throw Error('reading position moved');
 await page.getByRole('button',{name:/回到最新消息/}).click();
 await page.waitForTimeout(200);
 if(readCursor!==104)throw Error('read cursor not advanced');
 checks.push('补查新消息不抢滚动，回到最新后更新个人已读');
 await page.getByRole('button',{name:'成员',exact:true}).click();await page.getByRole('button',{name:'返回群聊'}).click();
 await page.getByRole('textbox',{name:'输入群消息'}).waitFor();checks.push('成员管理与群聊往返');
 for(const mode of ['commit','none']){
  losePost=mode;expectedFailures++;
  const content=mode==='commit'?'响应丢失但已提交':'响应丢失且未提交';
  await page.getByRole('textbox',{name:'输入群消息'}).fill(content);
  await page.getByRole('button',{name:'发送群消息'}).click();
  await page.getByRole('button',{name:'重试发送'}).waitFor();
  const pending=await page.evaluate(()=>JSON.parse(sessionStorage.getItem('agentflow:group-outgoing:v1:alice:7:41')));
  if(pending.content!==content)throw Error('pending draft not saved');
  await page.reload();await page.getByRole('button',{name:'产品试用版协作',exact:true}).click();
  await page.getByRole('textbox',{name:'输入群消息'}).waitFor();
  if(mode==='none'){
   if(await page.getByRole('textbox',{name:'输入群消息'}).inputValue()!==content)throw Error('draft not restored after reload');
   await page.getByRole('button',{name:'重试发送'}).click();
   await page.getByText(content,{exact:true}).waitFor();
   const repeated=requests.filter(r=>r.method==='POST'&&r.body?.content===content);
   if(repeated.length!==2||repeated[0].body.client_message_id!==repeated[1].body.client_message_id)throw Error('reload changed idempotency key');
  }else{
   await page.getByText(content,{exact:true}).waitFor();
   if(await page.getByRole('button',{name:'重试发送'}).count())throw Error('committed draft not reconciled');
   if(requests.filter(r=>r.method==='POST'&&r.body?.content===content).length!==1)throw Error('reconciled message posted twice');
  }
  if(await page.evaluate(()=>sessionStorage.getItem('agentflow:group-outgoing:v1:alice:7:41'))!==null)throw Error('confirmed draft not cleared');
  checks.push(mode==='commit'?'刷新恢复：已提交消息对账去重':'刷新恢复：未提交消息保留原key重试');
 }
 await page.setViewportSize({width:390,height:844});await page.waitForTimeout(150);
 if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw Error('mobile overflow');
 if(await page.getByRole('complementary',{name:'群工作空间'}).isVisible())throw Error('mobile context visible');
 await page.screenshot({path:'/tmp/agentflow-t04-2-mobile.png',fullPage:true});checks.push('390px 群聊分层、输入区可用、无横向溢出');
 if(await page.locator('vite-error-overlay').count())throw Error('Vite overlay');
 if(errors.length)throw Error(errors.join('\n'));
 const result={passed:true,mode:'isolated API-contract fixtures, not backend E2E',url:page.url(),viewports:['1440x960','390x844'],checks,errors,expected_errors:expectedErrors,
 mutations:requests.filter(r=>r.method!=='GET')};
 await writeFile('/tmp/agentflow-t04-2-browser-result.json',JSON.stringify(result,null,2));console.log(JSON.stringify(result,null,2));
}catch(e){await page.screenshot({path:'/tmp/agentflow-t04-2-failure.png',fullPage:true});console.error(e);console.error(errors);process.exitCode=1;}
finally{await browser.close();await server.close();}
