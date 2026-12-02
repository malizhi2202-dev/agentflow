import { createServer } from '/home/malizhi/ai/agentflow/frontend/node_modules/vite/dist/node/index.js';
import react from '/home/malizhi/ai/agentflow/frontend/node_modules/@vitejs/plugin-react/dist/index.js';
import { chromium } from '/home/malizhi/.npm/_npx/e41f203b7505f1fb/node_modules/playwright/index.mjs';
import { writeFile } from 'node:fs/promises';
const out = '/home/malizhi/ai/agentflow/.specs/group-agent-collaboration/evidence/T05-2c-ui-';
const entry = `import React from 'react'; import {createRoot} from 'react-dom/client';
import GroupMembers from '/src/components/chat/GroupMembers.tsx'; import {useAuth} from '/src/stores/auth.ts';
import {setActiveWorkspaceId,installWorkspaceFetchContext} from '/src/lib/workspaceContext.ts';
import '/src/styles/tokens.css'; import '/src/styles/ui.css'; import '/src/styles/prototype.css'; import '/src/styles/visual-refresh.css';
setActiveWorkspaceId(7); installWorkspaceFetchContext();
const group={id:41,kind:'group',workspace_id:7,owner_id:'alice',agent_id:null,channel_type:'web',title:'模型连接与两层授权验收',created_at:'',updated_at:''};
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
const checks=[],failures=[],errors=[],requests=[];
let chatGranted=true,aliceRole='owner',grants=[{id:3,agent_id:9,connection_id:5,model_slug:'fixture-model',budget_tokens:4096,executable:false},{id:4,agent_id:10,connection_id:8,model_slug:'fixture-model',budget_tokens:4096,executable:false}],catalogPending;
page.on('pageerror',error=>errors.push(error.message));page.on('dialog',dialog=>dialog.accept());
await page.route('**/api/**',async route=>{
 const request=route.request(),path=new URL(request.url()).pathname,method=request.method();
 requests.push({path,method}); // Deliberately never record credential bodies.
 let data,status=200;
 if(path==='/api/chat/groups/41/members')data=[{id:1,user_id:'alice',member_kind:'user',role:aliceRole},{id:2,user_id:'bob',member_kind:'user',role:'member'},{id:3,agent_id:9,member_kind:'agent',role:'member'},{id:4,agent_id:10,member_kind:'agent',role:'member'}];
 else if(path==='/api/workspaces/7/members')data={members:[{user_id:'alice',name:'Alice'},{user_id:'bob',name:'Bob'}]};
 else if(path==='/api/chat/groups/41/agent-grants')data=[...(chatGranted?[{agent_id:9,version:1}]:[]),{agent_id:10,version:1}];
 else if(path==='/api/chat/groups/41/agent-grants/9'&&method==='DELETE'){chatGranted=false;status=204;}
 else if(path==='/api/chat/groups/41/agent-model-grants')data={items:grants.map(g=>({...g,target_available:g.agent_id===9?chatGranted:true}))};
 else if(path.startsWith('/api/chat/groups/41/agent-model-grants/')&&method==='DELETE'){grants=grants.filter(g=>g.agent_id!==Number(path.split('/').at(-1)));status=204;}
 else if(path==='/api/group-model-connections'&&method==='GET')data={items:[5,6].map(id=>({id,provider:'openai',status:'catalog_verified',version:1,has_credential:true,verified_at:null,executable:false}))};
 else if(path==='/api/group-model-connections'&&method==='POST'){status=400;data={detail:'fixture-secret-never-render'};}
 else if(path==='/api/group-model-connections/5/models'){await new Promise(resolve=>{catalogPending=resolve;});data={connection_id:5,models:['old-fixture-model']};}
 else if(path==='/api/group-model-connections/6/models')data={connection_id:6,models:['new-fixture-model']};
 else {status=404;data={detail:'unhandled fixture endpoint'};}
 await route.fulfill({status,contentType:'application/json',body:status===204?'':JSON.stringify(data)});
});
const check=(ok,label)=>{(ok?checks:failures).push(label);};
try{
 await page.goto(`http://127.0.0.1:${server.httpServer.address().port}/model-qa.html`);
 await page.getByRole('button',{name:'配置模型连接'}).click();await page.getByText('OpenAI 连接 #5',{exact:true}).waitFor();
 const panel=page.getByRole('region',{name:'模型连接与群 Agent 授权'});
 check(await panel.getByText(/执行通道待验/).count()===4,'连接及模型授权明确执行通道待验');
 const otherGrant=panel.locator('li').filter({has:page.getByText('Agent #10',{exact:true})});
 check(await otherGrant.getByRole('button',{name:'撤销模型授权'}).count()===1,'群主可撤销别人 Agent 的模型授权');
 await page.screenshot({path:out+'desktop.png',fullPage:true});
 await page.setViewportSize({width:390,height:844});
 check(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'390px 无横向溢出');
 await page.screenshot({path:out+'mobile.png',fullPage:true});
 await page.setViewportSize({width:1440,height:1000});
 await page.getByLabel('API Key',{exact:true}).fill('fixture-secret-never-render');
 await page.getByRole('button',{name:'加密保存连接'}).click();await page.getByText('连接凭据保存失败，请检查配置后重新输入',{exact:true}).waitFor();
 check((await page.getByLabel('API Key',{exact:true}).inputValue())===''&&!(await page.locator('body').innerText()).includes('fixture-secret-never-render'),'错误体密钥不回显且提交后立即清空输入');
 await page.getByRole('combobox',{name:/^我的连接/}).selectOption('5');
 await page.getByRole('button',{name:'获取此连接的模型目录'}).click();await page.getByRole('button',{name:'读取目录中…'}).waitFor();
 while(!catalogPending)await page.waitForTimeout(10);
 await page.getByRole('combobox',{name:/^我的连接/}).selectOption('6');catalogPending();await page.waitForTimeout(200);
 const catalogButton=page.getByRole('button',{name:'获取此连接的模型目录'});
 const unlocked=await catalogButton.count()===1&&await catalogButton.isEnabled();check(unlocked,'读取目录期间切换连接后可重新读取');
 if(unlocked){await catalogButton.click();await page.getByText('目录中有 1 个模型，可在“固定模型”输入框选择。',{exact:true}).waitFor();check(await page.locator('datalist option').getAttribute('value')==='new-fixture-model','切换后只显示新连接模型目录');}
 const agentRow=page.locator('.group-member-row').filter({has:page.getByText('研究 Agent',{exact:true})});
 await agentRow.getByRole('button',{name:'撤销授权',exact:true}).click();await page.getByRole('button',{name:'确认操作'}).click();
 await page.getByText('未授权群调用',{exact:true}).waitFor();await page.waitForTimeout(200);
 check(await page.getByText('授权失效',{exact:true}).count()===1,'撤销 chat grant 自动刷新模型授权为失效');
 check(await page.getByRole('combobox',{name:/^我的群 Agent/}).locator('option[value="9"]').count()===0,'未获群调用授权的 Agent 不列入新授权候选');
 aliceRole='member';await page.getByRole('button',{name:'刷新成员',exact:true}).click();await page.waitForTimeout(200);
 const ownInvalid=panel.locator('li').filter({has:page.getByText('研究 Agent',{exact:true})});
 check(await ownInvalid.getByRole('button',{name:'撤销模型授权'}).count()===1,'普通成员可撤销自己已失效的旧模型授权');
 await page.getByLabel('API Key',{exact:true}).fill('fixture-secret-never-render');
 await page.evaluate(()=>window.renderIdentity('bob'));await page.getByRole('button',{name:'配置模型连接'}).click();await page.getByText('OpenAI 连接 #5',{exact:true}).waitFor();
 check(await page.getByLabel('API Key',{exact:true}).inputValue()==='','父组件身份 key 切账号后密码输入为空');
 await page.getByLabel('API Key',{exact:true}).fill('fixture-secret-never-render');await page.evaluate(()=>window.unmountPanel());await page.waitForTimeout(50);await page.evaluate(()=>window.renderIdentity('alice'));
 await page.getByRole('button',{name:'配置模型连接'}).click();await page.getByText('OpenAI 连接 #5',{exact:true}).waitFor();
 check(await page.getByLabel('API Key',{exact:true}).inputValue()==='','卸载再挂载不恢复密钥');
 check(await page.evaluate(()=>!JSON.stringify([localStorage,sessionStorage]).includes('fixture-secret-never-render')),'密钥未写入浏览器持久存储');
}catch(error){failures.push(error.stack);await page.screenshot({path:out+'failure.png',fullPage:true});}
finally{const result={passed:failures.length===0&&errors.length===0,mode:'isolated API fixtures; no paid API; component integration, not production backend E2E',url:page.url(),checks,failures,errors,requests};await writeFile(out+'result.json',JSON.stringify(result,null,2));console.log(JSON.stringify(result,null,2));await browser.close();await server.close();}
