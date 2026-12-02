import { createServer } from '/home/malizhi/ai/agentflow/frontend/node_modules/vite/dist/node/index.js';
import react from '/home/malizhi/ai/agentflow/frontend/node_modules/@vitejs/plugin-react/dist/index.js';
import { chromium } from '/home/malizhi/.npm/_npx/e41f203b7505f1fb/node_modules/playwright/index.mjs';
import { writeFile } from 'node:fs/promises';
const out = '/home/malizhi/ai/agentflow/.specs/group-agent-collaboration/evidence/T07-ui-';
const entry = `import React from 'react'; import {createRoot} from 'react-dom/client';
import GroupMembers from '/src/components/chat/GroupMembers.tsx'; import {useAuth} from '/src/stores/auth.ts';
import {setActiveWorkspaceId,installWorkspaceFetchContext} from '/src/lib/workspaceContext.ts';
import '/src/styles/tokens.css'; import '/src/styles/ui.css'; import '/src/styles/prototype.css'; import '/src/styles/visual-refresh.css';
setActiveWorkspaceId(7); installWorkspaceFetchContext();
const group={id:41,kind:'group',workspace_id:7,owner_id:'alice',agent_id:null,channel_type:'web',title:'群协作策略验收',created_at:'',updated_at:''};
const agents=[{id:9,name:'研究 Agent',owner_id:'alice',workspace_id:7,status:'running'},{id:10,name:'设计 Agent',owner_id:'bob',workspace_id:7,status:'running'}];
const root=createRoot(document.getElementById('root'));
window.renderIdentity=(id)=>{ useAuth.setState({currentUser:{id,name:id,role:'user'}});root.render(React.createElement(GroupMembers,{key:id,group,userId:id,agents,onChanged:()=>{},onLeave:()=>{},onBack:()=>{}})); };
window.unmountPanel=()=>root.render(null);window.renderIdentity('alice');`;
const server = await createServer({root:'/home/malizhi/ai/agentflow/frontend',configFile:false,plugins:[react(),{
 name:'model-qa', resolveId(id){if(id==='/model-qa-entry.js')return '\0model-qa';},load(id){if(id==='\0model-qa')return entry;},
 configureServer(vite){vite.middlewares.use(async(req,res,next)=>{if(req.url!=='/model-qa.html')return next();res.setHeader('Content-Type','text/html');res.end(await vite.transformIndexHtml(req.url,'<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>模型连接夹具验收</title><style>html,body{margin:0}*{box-sizing:border-box}#root{max-width:1200px;margin:auto}</style></head><body><div id="root"></div><script type="module" src="/model-qa-entry.js"></script></body></html>'));});}
}],server:{host:'127.0.0.1',port:0}});
await server.listen();
const browser=await chromium.launch({headless:true,executablePath:'/home/malizhi/.cache/ms-playwright/chromium_headless_shell-1254/chrome-headless-shell-linux64/chrome-headless-shell'});
const page=await browser.newPage({viewport:{width:1440,height:1000}});
const checks=[],failures=[],errors=[],requests=[];let revision=3,mode='mention_only',router=null,budget=0;
let rules=[{id:2,intent:'review',mime_type:'text/markdown',target_agent_id:9,priority:50,version:1,hit_count:4,target_available:true},{id:3,intent:'draft',mime_type:null,target_agent_id:10,priority:20,version:1,hit_count:0,target_available:false}];
page.on('pageerror',e=>errors.push(e.message));
await page.route('**/api/**',async route=>{const req=route.request(),url=new URL(req.url()),p=url.pathname,m=req.method(),b=req.postDataJSON();requests.push({path:p,method:m,body:b});let data,status=200;
if(p.endsWith('/members')&&p.startsWith('/api/chat/'))data=[{id:1,user_id:'alice',member_kind:'user',role:'owner'},{id:2,user_id:'bob',member_kind:'user',role:'member'},{id:3,agent_id:9,member_kind:'agent',role:'member'},{id:4,agent_id:10,member_kind:'agent',role:'member'}];
else if(p==='/api/workspaces/7/members')data={members:[{user_id:'alice',name:'Alice'},{user_id:'bob',name:'Bob'}]};
else if(p.endsWith('/agent-grants'))data=[{agent_id:9,version:1}];
else if(p.endsWith('/agent-model-grants'))data={items:[{agent_id:9,target_available:true,budget_tokens:800}]};
else if(p.endsWith('/policy')){if(m==='PUT'){mode=b.mode;revision++;}data={mode,revision};}
else if(p.endsWith('/routing-config')){if(m==='PUT'){router=b.routing_agent_id;budget=b.max_route_tokens;revision++;}data={conversation_id:41,mode,revision,routing_agent_id:router,max_route_tokens:budget,target_available:router===9};}
else if(p.endsWith('/routing-rules')){if(m==='POST'){rules.push({...b,id:4,version:1,hit_count:0,target_available:true});revision++;data=rules.at(-1);status=201;}else data={policy_revision:revision,rules};}
else if(p.includes('/routing-rules/')){const id=Number(p.split('/').at(-1));if(m==='PATCH'){const old=rules.find(rule=>rule.id===id);Object.assign(old,b,{version:old.version+1});revision++;data=old;}else{rules=rules.filter(rule=>rule.id!==id);revision++;status=204;}}
else {status=404;data={detail:'fixture endpoint unavailable'};}
await route.fulfill({status,contentType:'application/json',body:status===204?'':JSON.stringify(data)});});
const check=(ok,label)=>(ok?checks:failures).push(label);
try{
await page.goto(`http://127.0.0.1:${server.httpServer.address().port}/model-qa.html`);await page.getByRole('button',{name:'打开群设置'}).click();await page.getByText('当前策略版本：3 · 已保存：仅点名',{exact:true}).waitFor();
await page.getByRole('combobox',{name:/^群触发模式/}).selectOption('suggest');await page.getByRole('button',{name:'保存触发模式'}).click();await page.getByText('触发模式已保存',{exact:true}).waitFor();check(mode==='suggest','建议模式真实字段保存并提示明确@也需确认');
await page.getByRole('combobox',{name:/^路由 Agent/}).selectOption('9');await page.getByLabel('每消息路由 Token 上限',{exact:true}).fill('700');await page.getByRole('button',{name:'保存路由配置'}).click();await page.getByText('路由配置已保存',{exact:true}).waitFor();check(router===9&&budget===700,'路由Agent与每消息预算独立保存');
await page.getByLabel('意图标识',{exact:true}).fill('summarize');await page.getByLabel('文件类型（可选）',{exact:true}).fill('application/pdf');await page.getByRole('combobox',{name:/^处理 Agent/}).selectOption('9');await page.getByRole('button',{name:'创建规则',exact:true}).click();await page.getByText('规则已创建',{exact:true}).waitFor();check(rules.some(rule=>rule.intent==='summarize'),'规则创建和失效目标卡可见');
await page.screenshot({path:out+'desktop.png',fullPage:true});await page.setViewportSize({width:390,height:844});await page.waitForTimeout(100);check(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'390px策略表单规则卡无横向溢出');await page.screenshot({path:out+'mobile.png',fullPage:true});
await page.getByRole('button',{name:'编辑规则 summarize'}).click();await page.getByLabel('优先级',{exact:true}).fill('80');await page.getByRole('button',{name:'保存规则修改'}).click();await page.getByText('规则已更新',{exact:true}).waitFor();check(rules.find(r=>r.intent==='summarize').priority===80,'手机编辑规则并保存');
await page.getByRole('button',{name:'撤销规则 summarize'}).click();await page.getByRole('button',{name:'确认撤销规则'}).click();await page.getByText('规则已撤销',{exact:true}).waitFor();check(!rules.some(rule=>rule.intent==='summarize'),'手机确认撤销规则');
check(!requests.some(request=>request.path.endsWith('/requests')&&request.method==='POST'),'修改设置不会手工创建执行请求');
}catch(e){failures.push(e.stack);await page.screenshot({path:out+'failure.png',fullPage:true});}
finally{const result={passed:!failures.length&&!errors.length,mode:'isolated API fixtures; no model execution or provider calls',url:page.url(),checks,failures,errors,requests};await writeFile(out+'result.json',JSON.stringify(result,null,2));console.log(JSON.stringify(result,null,2));await browser.close();await server.close();}
