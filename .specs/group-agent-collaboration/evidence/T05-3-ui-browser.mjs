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
const messages=Array.from({length:160},(_,i)=>message(i+1,i===19?'来源需求：请研究 Agent 帮我梳理市场机会。':i===54?'附件来源：请整理这份 PDF。':`群内讨论记录 ${i+1}`));
const workItems=[{id:8,source_message_id:20,requester_user_id:'alice',revision:1,status:'awaiting_runtime',nodes:[{id:3,agent_id:9,status:'blocked',reason_code:'model_connection_required'}]},
{id:9,source_message_id:55,requester_user_id:'alice',revision:1,status:'awaiting_material',nodes:[{id:4,agent_id:9,status:'blocked',reason_code:'attachment_parse_required'}]}];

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
 else if(path.endsWith('/requests'))response={items:workItems};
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
   const candidates=messages.filter(m=>m.id>after&&m.id<before); const rows=after?candidates.slice(0,50):candidates.slice(-50);
   response={messages:rows,has_more:!after&&candidates.length>50,next_before_id:rows[0]?.id||null,next_after_id:rows.at(-1)?.id||null,event_watermark:messages.length+readCursor};
  }
 }
 await route.fulfill({status,contentType:'application/json',body:JSON.stringify(response)});
});
const failures=[];const check=(ok,label)=>(ok?checks:failures).push(label);
const out='/home/malizhi/ai/agentflow/.specs/group-agent-collaboration/evidence/T05-3-ui-';
try{
 await page.goto(`http://127.0.0.1:${port}/group-message-qa.html`);
 await page.getByRole('button',{name:'产品试用版协作',exact:true}).click();
 await page.getByRole('textbox',{name:'输入群消息'}).waitFor();await page.waitForTimeout(200);
 await page.getByRole('textbox',{name:'输入群消息'}).fill('还没发送的需求草稿');
 await page.getByRole('button',{name:'工作',exact:true}).click();await page.getByText('工作 #8',{exact:true}).waitFor();
 check(await page.getByText('等待模型连接',{exact:true}).isVisible()&&await page.getByText('等待附件解析',{exact:true}).isVisible(),'展示等待模型和附件两类真实阻塞原因');
 await page.screenshot({path:out+'desktop.png',fullPage:true});
 await page.setViewportSize({width:390,height:844});await page.waitForTimeout(100);
 check(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'390px 工作卡无横向溢出');await page.screenshot({path:out+'mobile.png',fullPage:true});
 const before=readCursor;messages.push(message(161,'工作标签打开期间的新消息'));
 for(const stream of streams)stream.write(`id: 501\nevent: message.created\ndata: ${JSON.stringify({conversation_id:41,message_id:161})}\n\n`);
 await page.waitForTimeout(6000);check(readCursor===before,'工作标签期间收到新消息不标记已读');
 await page.getByRole('button',{name:'群聊',exact:true}).click();
 check(await page.getByRole('textbox',{name:'输入群消息'}).inputValue()==='还没发送的需求草稿','工作与群聊切换保留普通未发送草稿');
 await page.getByRole('button',{name:'工作',exact:true}).click();await page.getByText('工作 #8',{exact:true}).waitFor();
 await page.locator('.group-work-card').filter({has:page.getByText('工作 #8',{exact:true})}).getByRole('button',{name:'查看原消息'}).click();
 await page.locator('#group-message-20').waitFor();await page.waitForTimeout(250);
 const sourceVisible=await page.locator('#group-message-20').evaluate(el=>{const r=el.getBoundingClientRect(),p=el.closest('[role="log"]').getBoundingClientRect();return r.top>=p.top-2&&r.bottom<=p.bottom+2;});
 check(sourceVisible,'来源消息超出最新 50 条时自动加载历史并滚动定位');
 check(requests.filter(r=>r.path==='/api/chat/groups/41/messages'&&r.method==='GET').length>=3,'来源历史定位使用群消息接口补页');
 await page.screenshot({path:out+'source-mobile.png',fullPage:true});
 if(errors.length)failures.push(...errors);
}catch(e){failures.push(e.stack);await page.screenshot({path:out+'failure.png',fullPage:true});}
finally{const result={passed:failures.length===0,mode:'isolated API fixtures; no model execution',url:page.url(),checks,failures,errors,readCursor,requests:requests.map(({body,...r})=>r)};await writeFile(out+'result.json',JSON.stringify(result,null,2));console.log(JSON.stringify(result,null,2));await browser.close();for(const stream of streams)stream.end();await server.close();}
