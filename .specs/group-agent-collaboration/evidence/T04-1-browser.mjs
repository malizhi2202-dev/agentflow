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
const server = await createServer({root:'/home/malizhi/ai/agentflow/frontend',configFile:false,plugins:[react(),{
 name:'group-qa', resolveId(id){if(id==='/group-qa-entry.js') return '\0group-qa-entry';},
 load(id){if(id==='\0group-qa-entry') return entry;},
 configureServer(vite){vite.middlewares.use(async(req,res,next)=>{if(req.url!=='/group-qa.html') return next();
 res.setHeader('Content-Type','text/html');res.end(await vite.transformIndexHtml(req.url,
 '<!doctype html><html><head><meta charset="utf-8"><title>AgentFlow 群管理验收</title><meta name="viewport" content="width=device-width,initial-scale=1"><style>html,body,#root{height:100%;margin:0}</style></head><body><div id="root"></div><script type="module" src="/group-qa-entry.js"></script></body></html>'));});}
}],server:{host:'127.0.0.1',port:0,watch:{ignored:['**/node_modules/**','**/.git/**']}}});
await server.listen();
const port=server.httpServer.address().port;
const browser=await chromium.launch({headless:true,executablePath:'/home/malizhi/.cache/ms-playwright/chromium_headless_shell-1254/chrome-headless-shell-linux64/chrome-headless-shell'});
const page=await browser.newPage({viewport:{width:1440,height:960}});
const errors=[]; const requests=[]; const checks=[];
page.on('pageerror',e=>errors.push(e.message));page.on('console',m=>{if(['error','warning'].includes(m.type()))errors.push(m.text());});
let groups=[], members=[], grants=[];
const agents=[{id:9,name:'研究 Agent',owner_id:'alice',runtime:'custom',status:'running'}];
const people=[{user_id:'alice',name:'Alice'},{user_id:'bob',name:'Bob'}];
await page.route('**/api/**',async route=>{
 const request=route.request(),url=new URL(request.url()),path=url.pathname,method=request.method();
 let response=[],status=200;const body=request.postDataJSON();requests.push({path,method,body,workspace:request.headers()['x-workspace-id']});
 if(path==='/api/agents') response={agents};
 else if(path==='/api/chat/pinned-agents')response={agents:[]};
 else if(path==='/api/workspaces/7/members')response={members:people};
 else if(path==='/api/chat/groups'){
  if(method==='POST'){const group={id:41,kind:'group',workspace_id:7,owner_id:'alice',agent_id:null,channel_type:'web',title:body.title,created_at:'',updated_at:''};
   groups=[group];members=[{id:1,conversation_id:41,member_kind:'user',user_id:'alice',agent_id:null,role:'owner',membership_version:1,left_at:null}];grants=[];response=group;status=201;
  }else response=groups;
 }else if(path.endsWith('/members')){
  if(method==='POST'){members.push({id:members.length+1,conversation_id:41,...body,role:'member',membership_version:1,left_at:null});response=members.at(-1);status=201;}else response=members;
 }else if(path.endsWith('/agent-grants'))response=grants;
 else if(path.endsWith('/agent-grants/9')){grants=method==='PUT'?[{agent_id:9,status:'authorized',capabilities:['chat'],version:1}]:[];response=grants[0]||null;}
 else if(path.endsWith('/owner')){members=members.map(m=>({...m,role:m.id===body.member_id?'owner':'member'}));groups[0].owner_id='bob';response=groups[0];}
 else if(path.endsWith('/leave')){groups=[];status=204;}
 await route.fulfill({status,contentType:'application/json',...(status===204?{}:{body:JSON.stringify(response)})});
});
try{
 await page.goto(`http://127.0.0.1:${port}/group-qa.html`);
 if(await page.title()!=='AgentFlow 群管理验收')throw Error('page identity: '+await page.title());
 await page.getByRole('button',{name:'创建群',exact:true}).click();
 await page.getByRole('textbox',{name:'群名称'}).fill('产品协作群');
 await page.getByRole('button',{name:'确认创建'}).click();
 await page.getByRole('heading',{name:'产品协作群'}).waitFor();checks.push('创建群进入成员页');
 await page.getByRole('combobox',{name:'工作区成员'}).selectOption('bob');
 await page.getByRole('button',{name:'邀请入群'}).click(); await page.getByText('Bob',{exact:true}).waitFor();checks.push('邀请人类');
 await page.getByRole('combobox',{name:'成员类型'}).selectOption('agent');
 await page.getByRole('combobox',{name:'可用 Agent'}).selectOption('9');
 await page.getByRole('button',{name:'邀请入群'}).click();await page.getByText('未授权群调用',{exact:true}).waitFor();
 await page.getByRole('button',{name:'授权群调用',exact:true}).click();
 await page.getByRole('button',{name:'确认操作'}).click();await page.getByText('已授权群调用',{exact:true}).waitFor();checks.push('邀请 Agent 后单独确认授权');
 await page.screenshot({path:'/tmp/agentflow-t04-1-desktop.png',fullPage:true});
 await page.getByRole('button',{name:'转让群主'}).click();await page.getByRole('button',{name:'确认操作'}).click();
 await page.getByRole('button',{name:'退出群'}).click();await page.getByRole('button',{name:'确认操作'}).click();
 await page.getByText('还没有加入协作群').waitFor();checks.push('转让后退出');
 await page.setViewportSize({width:390,height:844});
 await page.getByRole('button',{name:'创建群',exact:true}).click();
 await page.getByLabel('群名称',{exact:true}).fill('移动端长群名协作交流与资料整理');
 await page.getByRole('button',{name:'确认创建'}).click();
 await page.getByRole('heading',{name:'移动端长群名协作交流与资料整理'}).waitFor();
 if(await page.locator('aside[aria-label="会话列表"]').isVisible())throw Error('mobile sidebar visible');
 if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw Error('horizontal overflow');
 await page.screenshot({path:'/tmp/agentflow-t04-1-mobile.png',fullPage:true});checks.push('390px 分层页面无横向溢出');
 await page.getByRole('button',{name:'返回会话列表'}).click();await page.getByRole('button',{name:'创建群',exact:true}).waitFor({state:'visible'});
 await page.waitForTimeout(50);if(!await page.getByRole('button',{name:'创建群',exact:true}).evaluate(el=>el===document.activeElement))throw Error('focus not restored');
 checks.push('手机返回列表并恢复焦点');
 if(await page.locator('vite-error-overlay').count())throw Error('Vite overlay');
 if(requests.filter(r=>r.path.startsWith('/api/chat/groups')).some(r=>r.workspace!=='7'))throw Error('workspace header missing');
 if(errors.length)throw Error(errors.join('\n'));
 const result={passed:true,mode:'isolated UI with API contract fixtures (not backend E2E)',url:page.url(),viewports:['1440x960','390x844'],checks,errors,mutations:requests.filter(r=>r.method!=='GET')};
 await writeFile('/tmp/agentflow-t04-1-browser-result.json',JSON.stringify(result,null,2));console.log(JSON.stringify(result,null,2));
}catch(e){await page.screenshot({path:'/tmp/agentflow-t04-1-failure.png',fullPage:true});console.error(e);console.error(errors);process.exitCode=1;}
finally{await browser.close();await server.close();}
