'use strict';
const $=s=>document.querySelector(s);
const $$=s=>[...document.querySelectorAll(s)];
const esc=(s)=>String(s??'').replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
const escAttr=esc;
const safeColor=c=>/^#[0-9a-f]{6}$/i.test(c||'')?c:'#9eafb1';
const clone=x=>JSON.parse(JSON.stringify(x));
const statusMap={match:['匹配','green'],misplaced:['陈列错位','orange'],suspected_gap:['疑似空位','red'],confirmed_gap:['已确认空位','red'],unknown:['待确认','blue']};
const statusPill=(s)=>{let [label,color]=statusMap[s]||[s,''];return '<span class="pill '+color+'">'+esc(label)+'</span>'}
const nav=[['decision','✳','经营决策 Agent'],['tpm','◫','促销管理 TPM'],['dms','▤','渠道管理 DMS'],['sfa','▣','销售拜访 SFA'],['work','▦','巡检工作台'],['history','◷','巡检记录'],['tasks','☷','整改任务'],['analytics','▥','经营分析'],['agent','◉','历史 Agent 实测'],['knowledge','▤','知识库'],['pilot','◎','商业试点'],['evaluation','◉','视觉评测'],['catalog','▤','商品目录'],['stores','⌂','门店与陈列'],['settings','⚙','模型设置']];
let evaluation=null,data=null,audit=null,view='work',selected=null,filter='exceptions',showOverlay=true,search='',busy=false;
const OFF=!!window.STORELENS_OFFLINE;
const offlineImages=OFF?window.STORELENS_OFFLINE.images:{};
let offlineDB=null, volatile=false;
function localDb(){
 if(offlineDB)return offlineDB;
 try{const s=localStorage.getItem('storelens-v30-demo');offlineDB=s?JSON.parse(s):null}catch{}
 if(!offlineDB||!offlineDB.catalog||!offlineDB.full)offlineDB=clone(window.STORELENS_OFFLINE.db);
 return offlineDB;
}
function saveLocal(){try{localStorage.setItem('storelens-v30-demo',JSON.stringify(offlineDB));volatile=false}catch{if(!volatile)toast('浏览器存储不足或不可用，此次会话变更仅在内存中保留。',true);volatile=true}}
function randomId(){return Math.random().toString(16).slice(2,14).padEnd(12,'0')}
function boxFor(r,c,R,C,l){return [l.left+(c-1)*(l.right-l.left)/C,l.top+(r-1)*(l.bottom-l.top)/R,(l.right-l.left)/C,(l.bottom-l.top)/R]}
function calc(a){
 const s=a.slots, total=s.length, count=k=>s.filter(x=>x.status===k).length, brands={};
 let observed=0;for(const slot of s){let p=a.products.find(x=>x.sku===slot.observed);if(slot.observation==='visible'&&p){brands[p.brand]=(brands[p.brand]||0)+1;observed++}else if(slot.observation==='unknown')brands['未识别/未确认']=(brands['未识别/未确认']||0)+1;}
 const denom=Object.values(brands).reduce((a,b)=>a+b,0);
 const shares=Object.entries(brands).sort((a,b)=>b[1]-a[1]).map(([brand,count])=>({brand,count,percent:denom?Math.round(count/denom*1000)/10:0}));
 return{total,match:count('match'),misplaced:count('misplaced'),gaps:count('suspected_gap')+count('confirmed_gap'),confirmed_gaps:count('confirmed_gap'),unknown:count('unknown'),reviewed:s.filter(x=>x.reviewed).length,observed,compliance:Math.round(count('match')/total*1000)/10,availability:Math.round((count('match')+count('misplaced'))/total*1000)/10,shares,share_denominator:denom}
}
function csvExport(a){let quote=v=>{let s=String(v??'');if(/^[=+\-@\t\r]/.test(s))s="'"+s;return '"'+s.replaceAll('"','""')+'"'};let rows=[['巡检编号','门店','数据来源','巡检状态','货位','预期 SKU','观察 SKU','结论','人工复核','备注'],...a.slots.map(s=>[a.id,a.store.name,a.source,a.status,s.id,s.expected,s.observed,statusMap[s.status]?.[0],s.reviewed?'是':'否',s.note||s.reason])];return '\ufeff'+rows.map(r=>r.map(quote).join(',')).join('\r\n')}
function saveDownload(value,name,mime='text/csv;charset=utf-8'){let a=document.createElement('a');a.href=URL.createObjectURL(new Blob([value],{type:mime}));a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)}
function imgData(file,minW=300,minH=200){return new Promise((resolve,reject)=>{if(!file||!['image/jpeg','image/png','image/webp'].includes(file.type))return reject(Error('请上传 JPG/PNG/WebP 图片'));if(file.size>8*1024*1024)return reject(Error('图片最大 8 MB'));let u=URL.createObjectURL(file),im=new Image();im.onload=()=>{try{if(im.width<minW||im.height<minH)throw Error('图片分辨率太低');if(im.width*im.height>24000000)throw Error('图片像素过大');let ratio=Math.min(1,1300/Math.max(im.width,im.height)),c=document.createElement('canvas');c.width=Math.round(im.width*ratio);c.height=Math.round(im.height*ratio);c.getContext('2d').drawImage(im,0,0,c.width,c.height);resolve(c.toDataURL('image/jpeg',.82))}catch(e){reject(e)}finally{URL.revokeObjectURL(u)}};im.onerror=()=>{URL.revokeObjectURL(u);reject(Error('无效图片'))};im.src=u})}
function recommendations(a){
 const policy=[['review_exception','高','优先逐格复核异常候选','查看照片、SKU 证据及 OCR；不要将疑似空位视为库存缺货。'],['restock_check','高','核查已确认正面空位','检查实物后方、库存和补货安排；未查询库存系统。'],['reset','中','核查并恢复标准陈列','核对计划与实际商品，确认陈列调整是否获批。'],['recheck','中','现场重新核查未知项','补拍商品标签、规格或条码，不猜测 SKU。'],['review_match','低','完成剩余匹配候选复核','逐格核实模型候选，全部复核后方可完成巡检。']];
 const groups={};for(const slot of a.slots){let kind=!slot.reviewed?(slot.status==='match'?'review_match':'review_exception'):({unknown:'recheck',confirmed_gap:'restock_check',misplaced:'reset'})[slot.status];if(kind)(groups[kind]??=[]).push(slot.id)}
 return {mode:'rule_based_read_only',audit_id:a.id,status:a.status,total:a.slots.length,reviewed:a.slots.filter(x=>x.reviewed).length,recommendations:policy.filter(([k])=>groups[k]).map(([type,priority,title,action])=>({type,priority,title,action,slots:groups[type],count:groups[type].length})),warning:'建议由规则助手读取当前巡检生成，不调用 LLM；不会创建任务、修改库存或执行补货。'}
}
function portfolioSummary(audits,tasks){
 const confirmed=audits.filter(a=>a.status==='已确认'), latest=new Map();
 [...confirmed].sort((a,b)=>(b.finalized_at||b.created_at).localeCompare(a.finalized_at||a.created_at)||b.id.localeCompare(a.id)).forEach(a=>{if(!latest.has(a.store.id))latest.set(a.store.id,a)});
 const stores=[...latest.values()].map(a=>({store:a.store.name,audit_id:a.id,total:a.metrics.total,match:a.metrics.match,gaps:a.metrics.confirmed_gaps,misplaced:a.metrics.misplaced,unknown:a.metrics.unknown,compliance:a.metrics.compliance,confirmed_at:a.finalized_at||a.created_at}));
 const sum=k=>stores.reduce((t,a)=>t+a[k],0),total=sum('total'),match=sum('match'),ts={};tasks.forEach(t=>ts[t.status]=(ts[t.status]||0)+1);
 return {stores,confirmed_stores:stores.length,confirmed_audits:confirmed.length,pending_audits:audits.length-confirmed.length,total_slots:total,match,compliance:total?Math.round(1000*match/total)/10:null,gaps:sum('gaps'),misplaced:sum('misplaced'),unknown:sum('unknown'),tasks:ts,warning:'仅统计每店最新已确认巡检；不以重复巡检累加货位。正面空位不是库存缺货，不含销量、价格、收入或 ROI。'}
}
async function offlineAPI(path,method,payload){
 let d=localDb(),p=path.split('/').filter(Boolean);let a=d.full.find(x=>x.id===p[2]);let obj=payload||{},u=()=>{saveLocal();return clone(a)};
 if(path.startsWith('/api/decision/'))return offlineDecision(path,method,obj,d);
 if(path.startsWith('/api/tpm'))return offlineTpm(path,method,obj,d);
 if(path.startsWith('/api/dms'))return offlineDms(path,method,obj,d);
 if(path.startsWith('/api/sfa'))return offlineSfa(path,method,obj,d);
 if(path==='/api/agent/replays')return clone(window.STORELENS_OFFLINE.agent);
 if(path==='/api/knowledge')return clone(window.STORELENS_OFFLINE.knowledge);
 if(path==='/api/agent/chat'){const r=window.STORELENS_OFFLINE.agent.cases.find(x=>x.question===obj.question.trim());if(obj.scope!=='demo'||obj.mode!=='replay'||!r)throw Error('离线只支持六条已实测的问题回放；任意问题需启动本地后端。');return clone(r)}
 if(path==='/api/pilot')return pilotCalc(obj);
 if(path==='/api/analytics')return portfolioSummary(d.full,d.tasks);
 if(path==='/api/evaluation')return clone(window.STORELENS_OFFLINE.evaluation);
 if(path==='/api/bootstrap')return clone({catalog:d.catalog,stores:d.stores,plans:d.plans,audits:d.full.map(({id,created_at,store,plan,source,status,photo,metrics,provider})=>({id,created_at,store,plan,source,status,photo,metrics,provider})),tasks:d.tasks,config:{configured:false,model:'',api_status:'离线体验：无真实 API 调用'}});
 if(p[1]==='inspections'){
   if(p[2]==='demo'){if(!d.templates[p[3]])throw Error('未知样例');a=clone(d.templates[p[3]]);a.id=randomId();a.created_at=new Date().toISOString();d.full.unshift(a);return u()}
   if(p[2]==='upload'){
     let f=payload,store=d.stores.find(x=>x.id===f.get('store_id')),plan=d.plans.find(x=>x.store_id===store?.id);
     if(!plan)throw Error('请先为该门店配置陈列方案');if(f.get('mode')!=='manual')throw Error('离线体验版仅支持人工录入，请运行完整本地服务执行本地视觉或 API');
     let l=Object.fromEntries(['left','top','right','bottom'].map(k=>[k,Number(f.get(k))]));
     if(!(0<=l.left&&l.left<l.right&&l.right<=1&&0<=l.top&&l.top<l.bottom&&l.bottom<=1&&l.right-l.left>=.25&&l.bottom-l.top>=.25))throw Error('网格边界无效');
     const photo=await imgData(f.get('file'));a={id:randomId(),created_at:new Date().toISOString(),store:clone(store),plan:clone(plan),products:clone(d.catalog),photo,source:'上传照片 · 人工录入（离线）',provider:'manual',status:'待复核',meta:{kind:'人工标注',warning:'未运行视觉模型'},layout:l,slots:[]};
     plan.rows.forEach((r,i)=>r.forEach((sku,j)=>a.slots.push({id:(i+1)+'-'+(j+1),row:i+1,col:j+1,expected:sku,observed:null,observation:'unknown',status:'unknown',score:null,reason:'未进行自动识别，需人工录入',box:boxFor(i+1,j+1,plan.rows.length,r.length,l),reviewed:false,note:''})));
     a.metrics=calc(a);d.full.unshift(a);return u();
   }
   if(!a)throw Error('巡检不存在');
   if(p.length===3&&method==='GET')return clone(a);
   if(p[3]==='report')return csvExport(a);
   if(p[3]==='recommendations')return recommendations(a);
   if(p[3]==='finalize'){if(a.status==='已确认')return clone(a);if(a.slots.some(s=>!s.reviewed))throw Error('所有货位必须先完成复核');
     a.status='已确认';a.finalized_at=new Date().toISOString();for(const s of a.slots.filter(s=>s.status!=='match')){let [type,title,priority]=({confirmed_gap:['restock','补货复核','高'],misplaced:['reset','恢复标准陈列','中'],unknown:['recheck','现场重新确认','中']})[s.status];d.tasks.unshift({id:a.id+'-'+s.id,audit_id:a.id,store_name:a.store.name,slot_id:s.id,title,type,priority,expected:s.expected,observed:s.observed,note:s.note||s.reason,status:'待处理',created_at:a.created_at})}return u();}
   if(a.status==='已确认')throw Error('已确认巡检不可修改');
   if(p[3]==='approve-matches'){if(['dify_api','dify_replay','dify_fused','dify_fused_replay','dify_reference','dify_reference_replay','dify_budget','local_reference'].includes(a.provider))throw Error('识别候选含错判风险，必须逐格人工复核');a.slots.forEach(s=>{if(s.status==='match'&&!s.reviewed){s.reviewed=true;s.note='人工批量确认匹配项'}});a.metrics=calc(a);return u()}
   if(p[3]==='slots'){let s=a.slots.find(s=>s.id===p[4]);if(!s)throw Error('货位不存在');if(!['visible','empty','unknown'].includes(obj.observation))throw Error('无效复核结果');if(obj.observation==='visible'&&!a.products.some(x=>x.sku===obj.sku))throw Error('请从目录选择商品');s.observation=obj.observation;s.observed=obj.observation==='visible'?obj.sku:null;s.status=obj.observation==='visible'?(s.observed===s.expected?'match':'misplaced'):obj.observation==='empty'?'confirmed_gap':'unknown';s.reviewed=true;s.note=obj.note||'';a.metrics=calc(a);return u()}
 }
 if(p[1]==='tasks'&&method==='PATCH'){let t=d.tasks.find(t=>t.id===p[2]);if(!t)throw Error('任务不存在');if(!['待处理','处理中','已完成'].includes(obj.status))throw Error('无效状态');t.status=obj.status;saveLocal();return clone(t)}
 if(path==='/api/catalog'&&method==='POST'){if((obj.variant_terms||[]).length>8||(obj.variant_terms||[]).some(t=>! /^[A-Za-z0-9 -]{1,40}$/.test(t)||!t.trim()))throw Error('规格标记须为可见英文或数字短词');if(!/^[A-Za-z0-9_-]{1,50}$/.test(obj.sku)||!/^#[0-9a-f]{6}$/i.test(obj.color)||!obj.name.trim()||!obj.brand.trim()||obj.price!==null&&(!Number.isFinite(obj.price)||obj.price<0))throw Error('商品信息无效');let current=d.catalog.find(p=>p.sku===obj.sku);if(current?.reference){obj.reference=current.reference;obj.references=current.references||[current.reference];}d.catalog=d.catalog.filter(p=>p.sku!==obj.sku);d.catalog.unshift(obj);saveLocal();return clone(obj)}
 if(p[1]==='catalog'&&p[3]==='reference'&&method==='POST'){let prod=d.catalog.find(x=>x.sku===p[2]);if(!prod)throw Error('商品不存在');let refs=prod.references||(prod.reference?[prod.reference]:[]),append=payload.get('append')==='true';if(append&&refs.length>=4)throw Error('每个 SKU 最多四张参考图；可替换图库');let url=await imgData(payload.get('file'),128,128);prod.references=append?[...refs,url]:[url];prod.reference=prod.references[0];saveLocal();return clone(prod)}
 if(path==='/api/stores'&&method==='POST'){let s={id:randomId(),...obj};d.stores.unshift(s);saveLocal();return clone(s)}
 if(p[1]==='plans'&&method==='PUT'){let rows=obj.rows;if(!rows.length||rows.length>6||!rows[0].length||rows[0].length>12||rows.some(r=>r.length!==rows[0].length||r.some(s=>!d.catalog.some(p=>p.sku===s))))throw Error('无效陈列方案');let plan={id:randomId(),store_id:p[2],...obj};d.plans=d.plans.filter(p=>p.store_id!==plan.store_id);d.plans.unshift(plan);saveLocal();return clone(plan)}
 throw Error('此离线接口未实现');
}
let enterpriseSession=null;
async function api(path,method='GET',body){
 if(OFF)return await offlineAPI(path,method,body);
 const opt={method};if(body instanceof FormData)opt.body=body;else if(body!==undefined){opt.headers={'Content-Type':'application/json'};opt.body=JSON.stringify(body)}
 if(enterpriseSession&&method!=='GET'&&method!=='HEAD'){opt.headers={...(opt.headers||{}),'X-StoreLens-CSRF':enterpriseSession.csrf}}
 let res=await fetch(path,opt);if(!res.ok){let info;try{info=await res.json()}catch{}throw Error(typeof info?.detail==='string'?info.detail:'请求失败 '+res.status)}
 return path.endsWith('/report')?res.text():res.json();
}
const photoSrc=p=>offlineImages[p]||p;
function toast(message,error=false){
 let t=$('#toast');t.innerHTML='<div class="toast '+(error?'error':'')+'">'+esc(message)+'</div>';clearTimeout(toast.timer);toast.timer=setTimeout(()=>t.innerHTML='',4800);
}
async function run(fn,controls=true){if(busy)return;busy=true;try{await fn()}catch(e){toast(e?.message||'操作失败',true)}finally{busy=false;const b=$('#submit-upload');if(b){b.disabled=false;b.textContent='开始巡检'}}}
async function refresh(){data=await api('/api/bootstrap')}
function chooseFirst(){selected=audit?.slots.find(s=>!s.reviewed&&s.status!=='match')?.id||audit?.slots.find(s=>!s.reviewed)?.id||audit?.slots[0]?.id||null}
async function openAudit(id){await run(async()=>{audit=await api('/api/inspections/'+encodeURIComponent(id));view='work';filter='exceptions';chooseFirst();render()})}
function updateAudit(a,advance=false){audit=a;if(advance){let nx=audit.slots.find(s=>!s.reviewed&&s.status!=='match')||audit.slots.find(s=>!s.reviewed);if(nx)selected=nx.id}render()}
function pct(x){return Number(x||0).toFixed(1)+'%'}
function dateFmt(x){return x?new Date(x).toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}):'—'}
function getProduct(sku,products=audit?.products||data?.catalog||[]){return products.find(p=>p.sku===sku)}
function productText(sku,products){let p=getProduct(sku,products);return p?'<span class="sku-mark" style="background:'+safeColor(p.color)+'"></span>'+esc(p.sku):'—'}
function pageHead(title,desc,buttons=''){return '<div class="page-head"><div><h1>'+esc(title)+'</h1><p>'+esc(desc)+'</p></div><div class="action-line">'+buttons+'</div></div>'}
function btn(id,text,cls='',disabled=false){return '<button type="button" id="'+id+'" class="btn '+cls+'" '+(disabled?'disabled':'')+'>'+text+'</button>'}
function empty(title,sub,button=''){return '<div class="empty"><div class="empty-symbol">▤</div><h3>'+esc(title)+'</h3><p>'+esc(sub)+'</p>'+button+'</div>'}
function render(){
 if(!data)return;
 const open=data.tasks.filter(t=>t.status!=='已完成').length;
 $('#app').innerHTML='<div class="shell"><aside class="sidebar"><div class="brand"><span class="brand-mark"></span><div><div class="brand-title">StoreLens</div><div class="brand-sub">RETAIL EXECUTION</div></div></div><div class="nav-label">零售运营</div>'+nav.map(([key,icon,name],i)=>(key==='catalog'?'<div class="nav-label">基础设置</div>':'')+'<button type="button" title="'+name+'" data-view="'+key+'" class="nav-item '+(view===key?'active':'')+'"><span class="nav-icon">'+icon+'</span><span class="nav-text">'+name+'</span>'+(key==='tasks'&&open?'<span class="pill">'+open+'</span>':'')+'</button>').join('')+'<div class="side-bottom"><b>StoreLens V3.0</b><div class="side-mode"><span class="dot"></span>'+ (OFF?'离线体验环境':'本地应用 · 数据库连接')+'</div></div></aside><main class="main"><header class="topbar"><div class="breadcrumb">零售运营 <span> / </span><b>'+nav.find(n=>n[0]===view)[2]+'</b></div><div class="top-actions"><span class="mode-label"><span class="dot" style="background:'+(data.config.configured?'#65ae92':'#bda36a')+'"></span>'+(OFF?'离线体验':data.config.configured?'模型已配置':'本地 · 模型未配置')+'</span>'+(enterpriseSession?'<span class="mode-label">'+esc(enterpriseSession.tenant)+' · '+esc(enterpriseSession.username)+' / '+esc(enterpriseSession.role)+'</span>'+(enterpriseSession.role==='admin'?btn('enterprise-events','审计日志'):'')+btn('enterprise-logout','退出'):'<span class="avatar">SL</span>')+'</div></header><div id="page"></div></main></div>';
 if(enterpriseSession?.role==='admin')bind('enterprise-events',()=>run(async()=>{const r=await api('/api/auth/events');openDialog('企业操作日志','<div class="table-wrap"><table><thead><tr><th>时间</th><th>用户</th><th>动作</th><th>状态</th></tr></thead><tbody>'+r.events.map(v=>'<tr><td>'+esc(new Date(v.ts*1000).toLocaleString())+'</td><td>'+esc(v.username)+' · '+esc(v.role)+'</td><td>'+esc(v.method+' '+v.path)+'</td><td>'+v.status+'</td></tr>').join('')+'</tbody></table></div>',btn('cancel-modal','关闭'));bind('cancel-modal',closeDialog)}));
 if(enterpriseSession)bind('enterprise-logout',()=>run(async()=>{await api('/api/auth/logout','POST');location.reload()}));
 if(view==='decision')renderDecision();else if(view==='tpm')renderTpm();else if(view==='dms')renderDms();else if(view==='sfa')renderSfa();else if(view==='work')renderWork();else if(view==='history')renderHistory();else if(view==='tasks')renderTasks();else if(view==='analytics')renderAnalytics();else if(view==='agent')renderAgent();else if(view==='knowledge')renderKnowledge();else if(view==='pilot')renderPilot();else if(view==='catalog')renderCatalog();else if(view==='stores')renderStores();else if(view==='evaluation')renderEvaluation();else renderSettings();
 $$('[data-view]').forEach(b=>b.onclick=()=>{view=b.dataset.view;if(view==='sfa')sfaData=null;if(view==='dms')dmsData=null;if(view==='tpm')tpmData=null;if(view==='decision')decisionOptions=null;search='';render();window.scrollTo(0,0)});
}
function workHeader(){
 return pageHead('巡检工作台','将货架照片转化为可复核的陈列分析与整改任务。',(sfaActiveVisit?btn('sfa-back','返回拜访日程'):'')+btn('sample','载入样例')+btn('new-audit','＋ 新建巡检','primary'));
}
function renderWork(){
 const page=$('#page');
 if(!audit){page.innerHTML=workHeader()+'<div class="card">'+empty('开始第一次巡检','选择已有陈列方案的门店并上传照片，或载入内置模拟样例。',btn('empty-start','新建巡检','primary'))+'</div>';bind('sfa-back',()=>{view='sfa';sfaData=null;render()});bind('new-audit',openUpload);bind('empty-start',openUpload);bind('sample',openSamples);return}
 let m=audit.metrics,a=audit,s=a.slots.find(x=>x.id===selected)||a.slots[0],approved=a.status==='已确认';
 let kpis=[['陈列合规率',pct(m.compliance),m.match+' / '+m.total+' 个货位符合计划','ok'],['可见商品货位',m.observed,'已观察到的目录内商品，非库存数量',''],['疑似 / 确认空位',m.gaps,m.confirmed_gaps+' 个已人工确认','alert'],['错位 / 未确认',m.misplaced+'<span class="unit"> / '+m.unknown+'</span>','按标准陈列方案比对','alert']];
 let boxHtml=a.slots.map(sl=>{let [x,y,w,h]=sl.box.map(v=>v*100);return '<button type="button" aria-label="货位 '+esc(sl.id)+' '+esc(statusMap[sl.status][0])+'" title="货位 '+esc(sl.id)+' · '+esc(statusMap[sl.status][0])+'" data-slot="'+esc(sl.id)+'" class="slot-box '+sl.status+(sl.id===s.id?' selected':'')+(sl.reviewed?' reviewed':'')+'" style="left:'+x+'%;top:'+y+'%;width:'+w+'%;height:'+h+'%"><span class="slot-tag">'+esc(sl.id)+' '+(sl.status==='match'?'':sl.status==='misplaced'?'错位':sl.status==='unknown'?'待核':'空位')+'</span></button>'}).join('');
 let rows=a.slots.filter(x=>filter==='all'||filter==='unreviewed'&&!x.reviewed||filter==='exceptions'&&x.status!=='match');
 let providerNote=(a.meta?.warning||'')+(a.provider==='dify_budget'?' · '+(a.meta?.workflow_calls??0)+' 次工作流 · '+(a.meta?.image?.bytes??0)+' 字节图片 · '+(a.meta?.total_tokens??'未知')+' token · 实际费用未知。':'')|| (a.provider==='vision_api'?'视觉服务结果仍是候选观察，需人工核实。':'');
 let chart=a.metrics.shares.map(sh=>{let color=a.products.find(p=>p.brand===sh.brand)?.color||'#99a7ad';return '<div class="share-row"><div><span class="sku-mark" style="background:'+safeColor(color)+'"></span>'+esc(sh.brand)+'</div><div class="bar"><span style="width:'+sh.percent+'%;background:'+safeColor(color)+'"></span></div><div class="val">'+esc(sh.count)+' · '+pct(sh.percent)+'</div></div>'}).join('');
 let exp=productText(s.expected),obs=s.observation==='empty'?'空位':s.observation==='unknown'?'未确认':productText(s.observed);
 let options=a.products.map(p=>'<option value="'+escAttr(p.sku)+'" '+(s.observed===p.sku?'selected':'')+'>'+esc(p.sku+' · '+p.name)+'</option>').join('');
 const prior=a.meta?.pre_fusion_observations?.find(v=>v.row===s.row&&v.col===s.col);
 const local=a.meta?.local_evidence?.find(v=>v.row===s.row&&v.col===s.col);
 const evidencePanel=prior?'<div class="fusion-evidence"><div class="mini-label">拒识门证据 · 模型原始候选</div><strong>'+esc(prior.observation==='visible'?prior.observed:prior.observation==='empty'?'空位':'未确认')+'</strong><p class="small">'+esc(prior.reason||'')+'</p><div class="hint-line">独立空位证据：'+(local?.empty_support?'支持':'不足')+' · OCR：'+(local?.ocr_ok?'已执行':'不可用')+'</div></div>':'';
 const detail=a.meta?.reference_details?.find(x=>x.row===s.row&&x.col===s.col);
 const refRank=detail?.family_ranked||detail?.ranked||[];
 const refEvidence=detail?'<div class="fusion-evidence"><div class="mini-label">SKU 参考图库</div><p class="small">'+esc(({verified_candidate:'双证据一致',corrected_candidate:'候选经双证据校正',suggest_for_human:'双证据支持复核候选（未确认）',unverified_review_only:'未独立证实，保留人工核查',unknown_review:'规格不确定',abstain_variant_uncertain:'证据冲突，拒识',not_applicable:'不适用规格门',local_hint_review_only:'本地相似度线索（仅人工复核）',local_low_evidence:'本地图库证据不足',local_model_candidate_review:'模型候选须人工确认'})[detail.decision]||detail.decision)+'</p><div class="reference-rank">'+refRank.slice(0,3).map(rank=>{let p=getProduct(rank.sku);return '<div class="ref-rank-row">'+(p?.reference?'<img src="'+escAttr(photoSrc(p.reference))+'" alt="参考商品">':'')+'<div><b>'+esc(rank.sku)+'</b><div class="small">相似分 '+Number(rank.similarity).toFixed(3)+'</div></div></div>'}).join('')+'</div><p class="hint-line">OCR 规格：'+esc(detail.variant_ocr||'未确认')+' · 相似分非概率</p>'+(detail.suggested_sku&&!s.reviewed&&s.observation==='unknown'?btn('use-reference','填入候选 '+esc(detail.suggested_sku)):'')+'</div>':'';
 let score=s.score!==null&&s.score!==undefined?('<div class="hint-line">'+(a.provider.startsWith('local_')?'色相覆盖 / 暗区比例（非置信概率）':a.provider==='calibration'?'基线色相匹配分数':'模型自评置信度（未校准）')+'：'+Number(s.score).toFixed(2)+'</div>'):'';
 page.innerHTML=workHeader()+
 '<div class="summary-line"><div><div class="row-between"><strong>'+esc(a.store.name)+'</strong><span class="pill '+(approved?'green':'orange')+'">'+esc(a.status)+'</span></div><div class="meta">'+esc(a.plan.name)+' · '+esc(a.id)+' · '+dateFmt(a.created_at)+'</div></div><div class="source-label"><span>◉</span><span>'+esc(a.source)+'</span></div></div>'+
 '<div class="kpi-grid">'+kpis.map(([t,n,h,c])=>'<div class="kpi"><div class="kpi-title">'+t+'</div><div class="kpi-value '+c+'">'+n+'</div><div class="hint">'+h+'</div></div>').join('')+'</div>'+
 '<div class="content-grid"><div><section class="card"><div class="card-head"><div><h2>货架照片与货位定位</h2><small>'+a.plan.rows.length+' 层 × '+a.plan.rows[0].length+' 位 · '+esc(a.meta?.kind||a.source)+'</small></div><div class="toggle"><button id="overlay-on" class="'+(showOverlay?'active':'')+'">标注</button><button id="overlay-off" class="'+(!showOverlay?'active':'')+'">原图</button></div></div><div class="photo-wrap"><div class="photo"><img src="'+escAttr(photoSrc(a.photo))+'" alt="本次巡检货架照片">'+(showOverlay?boxHtml:'')+'</div></div><div class="legend"><span><i></i>匹配</span><span><i class="orange"></i>错位</span><span><i class="red"></i>空位</span><span><i class="gray"></i>待确认</span><span class="photo-help">点击货位进行复核</span></div></section>'+
 '<section class="card section-space"><div class="card-head"><h2>货位明细 <span class="pill">'+rows.length+'</span></h2><div class="toggle"><button data-filter="exceptions" class="'+(filter==='exceptions'?'active':'')+'">异常</button><button data-filter="unreviewed" class="'+(filter==='unreviewed'?'active':'')+'">待复核</button><button data-filter="all" class="'+(filter==='all'?'active':'')+'">全部</button></div></div><div class="table-overflow review-list"><table class="list-table"><thead><tr><th>货位</th><th>计划 SKU</th><th>观察结果</th><th>结论</th><th>复核</th></tr></thead><tbody>'+rows.map(x=>'<tr class="click-row '+(s.id===x.id?'selected':'')+'" data-slot="'+esc(x.id)+'"><td class="strong">'+esc(x.id)+'</td><td>'+productText(x.expected)+'</td><td>'+ (x.observation==='empty'?'空位':x.observation==='unknown'?'未确认':productText(x.observed))+'</td><td>'+statusPill(x.status)+'</td><td><span class="pill '+(x.reviewed?'green':'')+'">'+(x.reviewed?'已复核':'未复核')+'</span></td></tr>').join('')+(rows.length?'':'<tr><td colspan="5" class="muted">此筛选下没有货位。</td></tr>')+'</tbody></table></div></section></div>'+
 '<div class="review-side"><section class="card"><div class="card-head"><div><h2>人工复核</h2><small>确认后才生成整改任务</small></div><span class="pill '+(approved?'green':'orange')+'">'+(approved?'已锁定':'审核中')+'</span></div><div class="review-top"><div class="progress-label"><span>复核进度</span><b>'+m.reviewed+' / '+m.total+'</b></div><div class="progress"><span style="width:'+m.reviewed/m.total*100+'%"></span></div></div>'+
 '<div class="review-card"><div class="row-between"><div><div class="slot-id">货位 '+esc(s.id)+'</div><small>第 '+s.row+' 层 · 第 '+s.col+' 位</small></div>'+statusPill(s.status)+'</div><div class="expected-box"><div><div class="mini-label">标准陈列</div><b>'+exp+'</b></div><div><div class="mini-label">当前观察</div><b>'+obs+'</b></div></div><div class="description">'+esc(s.reason)+'</div>'+score+(s.brand_hint?'<div class="hint-line">品牌线索：'+esc(s.brand_hint)+'</div>':'')+(s.ocr_text?'<div class="hint-line">OCR 原文：'+esc(s.ocr_text)+'</div>':'')+(s.evidence?'<div class="hint-line">'+esc(s.evidence)+'</div>':'')+evidencePanel+refEvidence+
 '<div class="form-field"><label for="observation">人工观察</label><select id="observation" class="input" '+(approved?'disabled':'')+'><option value="visible" '+(s.observation==='visible'?'selected':'')+'>看到商品</option><option value="empty" '+(s.observation==='empty'?'selected':'')+'>确认空位</option><option value="unknown" '+(s.observation==='unknown'?'selected':'')+'>仍无法判断，安排复查</option></select></div><div class="form-field" id="sku-field" '+(s.observation==='visible'?'':'hidden')+'><label for="observed-sku">实际商品 SKU</label><select class="input" id="observed-sku" '+(approved?'disabled':'')+'><option value="">请选择</option>'+options+'</select></div><div class="form-field"><label for="review-note">复核备注（选填）</label><textarea id="review-note" class="input" placeholder="如：遮挡、标签清晰、确认缺位" maxlength="240" rows="2" '+(approved?'disabled':'')+'>'+esc(s.note)+'</textarea></div>'+btn('confirm-slot',s.reviewed?'更新复核':'确认此货位','primary',approved)+'</div><div class="review-actions">'+btn('review-advisor','巡店助手 · 整改建议')+btn('batch-match',['dify_api','dify_replay','dify_fused','dify_fused_replay','dify_reference','dify_reference_replay','dify_budget','local_reference'].includes(a.provider)?'识别候选须逐格确认':'已核对，确认全部匹配项','',approved||['dify_api','dify_replay','dify_fused','dify_fused_replay','dify_reference','dify_reference_replay','dify_budget','local_reference'].includes(a.provider)||!a.slots.some(s=>s.status==='match'&&!s.reviewed))+btn('finalize',approved?'已完成巡检并生成任务':'完成复核，生成整改任务','primary',approved||m.reviewed!==m.total)+btn('export-report','↓ 导出巡检明细 CSV')+btn('print-report','打印巡检报告')+'</div></section>'+
 '<section class="card section-space"><div class="card-head"><div><h2>品牌可见货位占比</h2><small>分母：'+m.share_denominator+' 个非明确空位（含未知）</small></div></div><div class="brand-list">'+(chart||'<p class="small">暂无可用观察数据。</p>')+'</div></section></div></div>'+
 '<div class="note-panel section-space"><b>数据边界：</b>'+esc(providerNote)+' 货位占比按正面网格计数，不能代表货架深度库存；疑似空位并不等于缺货，复核确认后才创建补货复核任务。价格暂未自动识别。</div>';
 bind('sfa-back',()=>{view='sfa';sfaData=null;render()});bind('sample',openSamples);bind('new-audit',openUpload);bind('review-advisor',()=>openAdvisor(a.id));bind('use-reference',()=>{if(!detail?.suggested_sku||!a.products.some(p=>p.sku===detail.suggested_sku))return;$('#observation').value='visible';$('#sku-field').hidden=false;$('#observed-sku').value=detail.suggested_sku;toast('已填入候选，核对后再确认；未保存复核结果')});bind('overlay-on',()=>{showOverlay=true;render()});bind('overlay-off',()=>{showOverlay=false;render()});$$('[data-slot]').forEach(b=>b.onclick=()=>{selected=b.dataset.slot;render()});$$('[data-filter]').forEach(b=>b.onclick=()=>{filter=b.dataset.filter;render()});
 const observe=$('#observation');if(observe)observe.onchange=()=>{$('#sku-field').hidden=observe.value!=='visible'};
 bind('confirm-slot',()=>run(async()=>{const observation=$('#observation').value,sku=$('#observed-sku')?.value;let a=await api('/api/inspections/'+audit.id+'/slots/'+s.id,'PATCH',{observation,sku:observation==='visible'?sku:null,note:$('#review-note').value});updateAudit(audit=a,true);toast('货位 '+s.id+' 已复核')}));
 bind('batch-match',()=>{if(confirm('请确认已逐一查看所有匹配货位。批量标记为人工复核？'))run(async()=>{updateAudit(await api('/api/inspections/'+audit.id+'/approve-matches','POST'),true);toast('匹配货位已批量复核')})});
 bind('finalize',()=>{if(confirm('完成巡检后将锁定结果，并按已复核的异常生成整改任务。是否继续？'))run(async()=>{audit=await api('/api/inspections/'+audit.id+'/finalize','POST');await refresh();render();toast('巡检已确认，整改任务已创建')})});
 bind('export-report',()=>run(async()=>{let csv=await api('/api/inspections/'+audit.id+'/report');saveDownload(csv,'StoreLens-'+audit.id+'.csv');toast('巡检明细已导出')}));
 bind('print-report',()=>printReport());
}
function bind(id,fn){let e=document.getElementById(id);if(e)e.onclick=fn}
async function printReport(){if(!audit)return;let existing=$('.report-print');if(existing)existing.remove();let el=document.createElement('article');el.className='report-print';el.innerHTML='<h1>StoreLens 零售巡检报告</h1><p>巡检编号 '+esc(audit.id)+' · '+esc(audit.store.name)+' · '+esc(audit.status)+'</p><p>'+esc(audit.source)+'</p><p>陈列合规率 '+pct(audit.metrics.compliance)+'；已复核 '+audit.metrics.reviewed+'/'+audit.metrics.total+'；空位 '+audit.metrics.gaps+'；错位 '+audit.metrics.misplaced+'；未确认 '+audit.metrics.unknown+'</p><img alt="货架照片" src="'+escAttr(photoSrc(audit.photo))+'"><table><thead><tr><th>货位</th><th>计划</th><th>观察</th><th>结论</th><th>复核</th><th>备注</th></tr></thead><tbody>'+audit.slots.map(s=>'<tr><td>'+esc(s.id)+'</td><td>'+esc(s.expected)+'</td><td>'+esc(s.observed||s.observation)+'</td><td>'+esc(statusMap[s.status][0])+'</td><td>'+(s.reviewed?'是':'否')+'</td><td>'+esc(s.note||s.reason)+'</td></tr>').join('')+'</tbody></table><p class="small">仅陈列审核用途，不代表整个门店库存及实际补货决策。示例及模拟数据不得作为实际经营报告。</p>';document.body.append(el);try{await el.querySelector("img")?.decode()}catch{}window.print();setTimeout(()=>el.remove(),200)}
function renderHistory(){
 let items=data.audits.filter(a=>!search||[a.id,a.store.name,a.source,a.status].some(v=>v.toLowerCase().includes(search.toLowerCase())));
 $('#page').innerHTML=pageHead('巡检记录','查看历次巡检、数据来源、复核和导出状态。',btn('history-new','＋ 新建巡检','primary'))+'<section class="card"><div class="card-head"><h2>巡检列表 <span class="pill">'+items.length+'</span></h2><input class="input search" id="history-search" placeholder="搜索门店、编号或来源" value="'+escAttr(search)+'"></div>'+(items.length?'<div class="table-overflow"><table class="list-table"><thead><tr><th>巡检编号 / 时间</th><th>门店与来源</th><th>合规率</th><th>人工复核</th><th>状态</th><th></th></tr></thead><tbody>'+items.map(a=>'<tr><td><b>'+esc(a.id)+'</b><div class="small">'+dateFmt(a.created_at)+'</div></td><td><b>'+esc(a.store.name)+'</b><div class="small">'+esc(a.source)+'</div></td><td class="strong">'+pct(a.metrics.compliance)+'</td><td>'+a.metrics.reviewed+'/'+a.metrics.total+'</td><td><span class="pill '+(a.status==='已确认'?'green':'orange')+'">'+esc(a.status)+'</span></td><td><button class="btn slim" data-open="'+esc(a.id)+'">打开</button></td></tr>').join('')+'</tbody></table></div>':empty('没有巡检记录','调整搜索或开始新的巡检。'))+'</section>';
 bind('history-new',openUpload);$('#history-search').oninput=e=>{let pos=e.target.selectionStart;search=e.target.value;renderHistory();$('#history-search').focus();$('#history-search').setSelectionRange(pos,pos)};$$('[data-open]').forEach(b=>b.onclick=()=>openAudit(b.dataset.open))
}
function renderTasks(){
 let cols=['待处理','处理中','已完成'];
 $('#page').innerHTML=pageHead('整改任务','由人工复核后的异常生成，跟踪处理状态。')+'<div class="task-note">补货复核：到现场确认空位和库存；恢复标准陈列：按计划位置调整商品；现场重新确认：图像或 SKU 无法判定时补充证据。</div><div class="task-board">'+cols.map(status=>{let list=data.tasks.filter(t=>t.status===status);return '<div class="task-col"><div class="task-col-head"><h3>'+status+'</h3><span class="pill">'+list.length+'</span></div>'+list.map(t=>'<div class="card task-card"><div class="row-between"><span class="pill '+(t.priority==='高'?'red':'orange')+'">'+esc(t.priority)+'优先级</span><small>货位 '+esc(t.slot_id)+'</small></div><div class="task-name">'+esc(t.title)+'</div><p>'+esc(t.store_name)+'</p><p>计划 SKU：'+esc(t.expected)+'</p><p>观察：'+esc(t.observed|| (t.type==='restock'?'人工确认空位':'待复查'))+'</p><p>'+esc(t.note)+'</p><select class="input" aria-label="任务进度" data-task="'+esc(t.id)+'">'+cols.map(s=>'<option '+(s===status?'selected':'')+'>'+s+'</option>').join('')+'</select><button class="link-like" style="margin-top:9px" data-audit="'+esc(t.audit_id)+'">查看巡检证据 →</button></div>').join('')+(list.length?'':'<p class="small" style="padding:12px">暂无任务</p>')+'</div>'}).join('')+'</div>';
 $$('[data-task]').forEach(el=>el.onchange=()=>run(async()=>{await api('/api/tasks/'+el.dataset.task,'PATCH',{status:el.value});await refresh();render();toast('整改任务状态已更新')}));$$('[data-audit]').forEach(b=>b.onclick=()=>openAudit(b.dataset.audit))
}
async function openAdvisor(id){
 await run(async()=>{let a=await api('/api/inspections/'+encodeURIComponent(id)+'/recommendations');
 openDialog('巡店助手 · 规则建议','<p class="small">'+esc(a.warning)+'</p><div class="progress-label"><span>人工复核进度</span><b>'+a.reviewed+' / '+a.total+'</b></div><div class="content-box">'+a.recommendations.map(x=>'<section class="card card-body"><div class="row-between"><b>'+esc(x.title)+'</b><span class="pill '+(x.priority==='高'?'red':'orange')+'">'+esc(x.priority)+'优先级</span></div><p class="small">'+esc(x.action)+'</p><div class="action-line">'+x.slots.map(id=>'<button class="btn" data-review-slot="'+escAttr(id)+'">'+esc(id)+'</button>').join('')+'</div></section>').join('')+(a.recommendations.length?'':'<p>当前巡检全部匹配且已复核，无整改建议。</p>')+'</div>',btn('cancel-modal','关闭'));
 $$('[data-review-slot]').forEach(b=>b.onclick=()=>{selected=b.dataset.reviewSlot;closeDialog();view='work';filter='all';render()})})
}
function renderAnalytics(){
 const page=$('#page');page.innerHTML=pageHead('经营分析','按每店最新已确认巡检计算陈列表现。')+'<div class="card card-body">正在读取确认数据…</div>';
 api('/api/analytics').then(r=>{if(view!=='analytics')return;const k=[['已确认门店',r.confirmed_stores,'最新已确认巡检'],['陈列合规率',r.compliance==null?'—':pct(r.compliance),r.match+' / '+r.total_slots+' 个货位'],['已确认正面空位',r.gaps,'不是库存数量'],['待复查货位',r.unknown,'来自已确认巡检']];
 page.innerHTML=pageHead('经营分析','仅纳入已完成逐格复核的巡检；重复巡检不重复计数。')+'<div class="kpi-grid">'+k.map(([t,n,h])=>'<div class="kpi"><div class="kpi-title">'+t+'</div><div class="kpi-value">'+n+'</div><div class="hint">'+h+'</div></div>').join('')+'</div><div class="card section-space"><div class="card-head"><h2>整改任务进度</h2><span class="pill">'+r.pending_audits+' 次待复核巡检</span></div><div class="card-body"><div class="kpi-grid">'+['待处理','处理中','已完成'].map(x=>'<div><div class="mini-label">'+x+'</div><div class="kpi-value">'+(r.tasks[x]||0)+'</div></div>').join('')+'</div></div></div><section class="card section-space"><div class="card-head"><h2>门店陈列表现</h2></div>'+(r.stores.length?'<div class="table-wrap"><table><thead><tr><th>门店</th><th>合规率</th><th>正面空位</th><th>错位</th><th>待复查</th><th>证据</th></tr></thead><tbody>'+r.stores.map(s=>'<tr><td>'+esc(s.store)+'</td><td>'+pct(s.compliance)+'</td><td>'+s.gaps+'</td><td>'+s.misplaced+'</td><td>'+s.unknown+'</td><td><button class="link-like" data-analytics-audit="'+escAttr(s.audit_id)+'">查看巡检</button></td></tr>').join('')+'</tbody></table></div>':empty('暂无已确认巡检','完成一条巡检的逐格复核后，才会纳入经营分析。'))+'</section><div class="note-panel section-space">'+esc(r.warning)+'</div>';
 $$('[data-analytics-audit]').forEach(b=>b.onclick=()=>openAudit(b.dataset.analyticsAudit))}).catch(e=>{if(view==='analytics')page.innerHTML=pageHead('经营分析',e.message)})
}
function renderCatalog(){
 let items=data.catalog.filter(p=>[p.name,p.sku,p.brand].some(v=>v.toLowerCase().includes(search.toLowerCase())));
 $('#page').innerHTML=pageHead('商品目录','维护商品 SKU、包装特征与品牌信息，作为视觉观察和陈列规则的依据。',btn('add-product','＋ 新增商品','primary'))+'<div class="card card-body row-between" style="margin-bottom:14px"><div><b>'+items.length+' 个商品 SKU</b><div class="small">虚构示例商品可用于演示；新增真实 SKU 时应明确包装规格。</div></div><input id="catalog-search" class="input search" placeholder="搜索 SKU、商品、品牌" value="'+escAttr(search)+'"></div><div class="catalog-grid">'+items.map(p=>'<div class="card product-card">'+(p.reference?'<img class="product-reference" src="'+escAttr(photoSrc(p.reference))+'" alt="SKU 参考图">':'<div class="product-swatch" style="background:'+safeColor(p.color)+'">'+esc(p.brand.toUpperCase().slice(0,12))+'</div>')+'<div class="product-details"><h3>'+esc(p.name)+'</h3><p class="small">'+esc(p.sku)+'</p><p class="small">'+esc(p.brand)+' · '+(p.references?.length||(p.reference?1:0))+' 张参考图'+(p.price!==null?' · ¥'+Number(p.price).toFixed(2):'')+'</p><button class="link-like" style="margin-top:6px" data-edit-product="'+esc(p.sku)+'">编辑商品</button></div></div>').join('')+'</div>'+(items.length?'':empty('没有匹配商品','尝试其他搜索条件。'));
 bind('add-product',()=>openProduct());$$('[data-edit-product]').forEach(b=>b.onclick=()=>openProduct(data.catalog.find(p=>p.sku===b.dataset.editProduct)));$('#catalog-search').oninput=e=>{const pos=e.target.selectionStart;search=e.target.value;renderCatalog();$('#catalog-search').focus();$('#catalog-search').setSelectionRange(pos,pos)}
}
function renderStores(){
 $('#page').innerHTML=pageHead('门店与标准陈列','按门店定义货架层数、货位以及标准 SKU，历史巡检保留当时方案快照。',btn('add-store','＋ 新增门店','primary'))+'<div class="store-list">'+data.stores.map(s=>{let plan=data.plans.find(p=>p.store_id===s.id);return '<div class="card store-card"><div class="row-between"><h2>'+esc(s.name)+'</h2><span class="pill">'+esc(s.type)+'</span></div><p class="small">'+esc(s.location)+'</p>'+(plan?'<h3>'+esc(plan.name)+'</h3><p class="small">'+plan.rows.length+' 层 × '+plan.rows[0].length+' 位</p><div class="plan-grid" style="grid-template-columns:repeat('+plan.rows[0].length+',minmax(0,1fr))">'+plan.rows.flat().map(sku=>{let p=getProduct(sku,data.catalog);return '<div class="plan-cell" title="'+escAttr(sku)+'" style="background:'+safeColor(p?.color)+'"><span>'+esc(p?.brand?.slice(0,10)||sku)+'</span></div>'}).join('')+'</div>':'<p class="muted">尚未配置陈列方案。</p>')+'<button class="btn" data-plan="'+esc(s.id)+'">'+(plan?'编辑陈列方案':'＋ 创建陈列方案')+'</button></div>'}).join('')+'</div>';
 bind('add-store',openStore);$$('[data-plan]').forEach(b=>b.onclick=()=>openPlan(b.dataset.plan))
}
function renderEvaluation(){
 const page=$('#page');
 if(!evaluation){page.innerHTML=pageHead('视觉评测','读取可复现的实测报告…');api('/api/evaluation').then(x=>{evaluation=x;if(view==='evaluation')renderEvaluation()}).catch(e=>{page.innerHTML=pageHead('视觉评测',e.message)});return}
 const r=evaluation,fmt=x=>x==null?'—':x+'%', label=x=>x.method==='hybrid'?'HSV + OCR':'仅 HSV', gen=r.aggregate.filter(x=>x.group==='generated'), all=r.aggregate;
 let table='<div class="table-wrap"><table><thead><tr><th>数据组 / 方法</th><th>货位</th><th>SKU 查准</th><th>SKU 召回</th><th>品牌召回</th><th>空位查准</th><th>空位召回</th><th>中位耗时</th></tr></thead><tbody>'+all.map(x=>'<tr><td>'+ (x.group==='generated'?'生成照片':'受控渲染')+' / '+label(x)+'</td><td>'+x.slots+'</td><td>'+fmt(x.sku_precision)+'</td><td>'+fmt(x.sku_recall)+'</td><td>'+fmt(x.brand_recall)+'</td><td>'+fmt(x.gap_precision)+'</td><td>'+fmt(x.gap_recall)+'</td><td>'+x.median_ms+' ms</td></tr>').join('')+'</tbody></table></div>';
 let imageRows=r.per_image.map(x=>'<tr><td>'+esc(x.name)+'</td><td>'+label(x)+'</td><td>'+x.exact+' / '+x.known+'</td><td>'+x.gap_correct+' / '+x.empty+'</td><td>'+x.ocr_cells+'</td><td>'+x.elapsed_ms+' ms</td></tr>').join('');
 let failed=r.failures.map(x=>'<tr><td>'+esc(x.case)+' · '+x.row+'-'+x.col+'</td><td>'+esc(x.truth_sku||x.truth_status)+'</td><td>'+esc(x.observed||x.observation)+'</td><td>'+esc(x.brand_hint||'—')+'</td><td>'+esc(x.reason)+'</td><td>'+esc(x.ocr_text||'—')+'</td></tr>').join('');
 const ref=r.reference;
 const refPanel=ref?'<section class="card section-space"><div class="card-head"><h2>V1.4 · SKU 参考图库与复核建议</h2><span class="pill orange">模拟开发样本</span></div><div class="card-body"><p class="small">'+esc(ref.dataset)+'</p><p class="description">'+esc(ref.warning)+'</p><div class="kpi-grid"><div><div class="mini-label">同品牌图库 Top-1</div><div class="kpi-value">'+ref.rank_variant.correct+' / '+ref.rank_variant.total+'</div></div><div><div class="mini-label">未知 SKU 正确复核建议</div><div class="kpi-value">'+ref.suggestions.correct+' / '+ref.suggestions.unknown_known_variant+'</div></div><div><div class="mini-label">建议精度</div><div class="kpi-value">'+ref.suggestions.correct+' / '+ref.suggestions.count+'</div></div></div></div><div class="table-wrap"><table><thead><tr><th>方法</th><th>一致货位</th><th>SKU 查准</th><th>拒识</th><th>错误空位</th></tr></thead><tbody>'+ref.aggregate.map(x=>'<tr><td>'+esc(ref.methods[x.method])+'</td><td>'+x.correct+' / '+x.slots+'</td><td>'+fmt(x.sku_precision)+'</td><td>'+x.unknown+'</td><td>'+x.false_empty+'</td></tr>').join('')+'</tbody></table></div><div class="card-body"><p class="description">图库排序为已知 NOVA 规格的限定子集测试；候选建议不计入自动识别正确率。</p><div class="action-line">'+btn('ref-photo','查看多规格照片')+btn('ref-controlled','查看受控样例')+'</div></div></section>':'';
 const crop=r.crop;
 const cropPanel=crop?'<section class="card section-space"><div class="card-head"><h2>V1.3 · 货位裁切与拒识门</h2><span class="pill orange">24 个模拟货位</span></div><div class="card-body"><p class="small">'+esc(crop.dataset)+'</p><p class="description">'+esc(crop.warning)+'</p></div><div class="table-wrap"><table><thead><tr><th>场景</th><th>方法</th><th>一致货位</th><th>SKU 查准</th><th>误报空位</th><th>空位召回</th><th>拒识</th></tr></thead><tbody>'+[...crop.cases,{name:'两组汇总（仅模拟）',rows:crop.aggregate}].map(c=>c.rows.map(x=>'<tr><td>'+esc(c.name)+'</td><td>'+esc(crop.methods[x.method])+'</td><td>'+x.correct+' / '+x.slots+' · '+fmt(x.agreement)+'</td><td>'+fmt(x.sku_precision)+'</td><td>'+x.false_empty+'</td><td>'+fmt(x.empty_recall)+'</td><td>'+x.unknown+'</td></tr>').join('')).join('')+'</tbody></table></div><div class="card-body"><p class="description">拒识门仅能撤回候选，不将未知商品推断为特定 SKU。空位召回可能下降；全部结果仍须逐格复核。</p><div class="action-line">'+btn('crop-eval-clearcase','查看多规格回放')+btn('crop-eval-controlled','查看深色商品回放')+'</div></div></section>':'';
 const d=r.dify;
 let difyPanel=d?'<section class="card section-space"><div class="card-head"><h2>Dify 实际调用 · 配对复测</h2><span class="pill orange">模拟样本</span></div><div class="card-body"><p class="small">'+esc(d.dataset)+'</p><p class="description">'+esc(d.warning)+'</p></div><div class="table-wrap"><table><thead><tr><th>提示词</th><th>货位一致</th><th>SKU 查准</th><th>SKU 召回</th><th>原始目录外编码</th><th>误报空位</th><th>中位耗时</th></tr></thead><tbody>'+d.aggregate.map(x=>'<tr><td>'+(x.version==='strict'?'强化约束':'原始提示')+'</td><td>'+x.correct+' / '+x.slots+' · '+fmt(x.agreement)+'</td><td>'+fmt(x.sku_precision)+'</td><td>'+fmt(x.sku_recall)+'</td><td>'+x.raw_outside_catalog+'</td><td>'+ (x.gap_predicted-x.gap_correct)+'</td><td>'+x.median_s+' s</td></tr>').join('')+'</tbody></table></div><div class="card-body"><p class="description">当前不得自动创建整改任务。所有货位必须逐格复核。'+esc(d.run_scope)+'</p><div class="action-line">'+btn('dify-eval-warm','查看暖光实测回放')+btn('dify-eval-cool','查看冷光实测回放')+'</div></div></section>':'';
 const stress=r.stress_eval,budget=r.budget_eval,percent=x=>x==null?'—':(x*100).toFixed(1)+'%';
 const stressPanel=stress?'<section class="card section-space"><div class="card-head"><h2>V2.4 分组留出合成评测</h2><span class="pill orange">非真实门店</span></div><div class="card-body"><p class="description">18 张原创参考图；校准 '+stress.splits.calibration.groups+' 组，留出 '+stress.splits.holdout.groups+' 组。固定拒识阈值，按种子组隔离；相同程序渲染域。</p></div><div class="table-wrap"><table><thead><tr><th>分组 / 方法</th><th>货位</th><th>候选精确率</th><th>召回率</th><th>拒识率</th><th>未知误接受</th><th>P50 / P95</th></tr></thead><tbody>'+Object.entries(stress.splits).flatMap(([key,v])=>['top1','guarded'].map(method=>{const m=v[method];return '<tr><td>'+esc((key==='holdout'?'留出':'校准')+' / '+(method==='top1'?'最近邻':'拒识门'))+'</td><td>'+m.slots+'</td><td>'+percent(m.precision)+'</td><td>'+percent(m.recall)+'</td><td>'+percent(m.rejection)+'</td><td>'+percent(m.unknown_false_accept)+'</td><td>'+m.p50_ms+' / '+m.p95_ms+' ms</td></tr>'})).join('')+'</tbody></table></div><div class="card-body"><small>0 外部调用，0 自动确认。真实独立门店留出集尚未取得。</small></div></section>':'';
 const budgetPanel=budget?'<section class="card section-space"><div class="card-head"><h2>V2.3 同图实际调用预算</h2><span class="pill orange">同图开发回归</span></div><div class="card-body"><div class="kpi-grid"><div class="kpi"><div class="kpi-title">原模型 Token</div><div class="kpi-value">'+budget.baseline_v22.total_tokens+'</div></div><div class="kpi"><div class="kpi-title">预算模式 Token</div><div class="kpi-value">'+budget.v23_compact_published_dual_scope.total_tokens+'</div></div><div class="kpi"><div class="kpi-title">单次下降</div><div class="kpi-value">'+budget.final_per_image_token_reduction_pct+'%</div></div></div><p class="small">真实模型 3/8；模型加本地图建议 7/8（同照片相邻参考图，不是独立 SKU 准确率）；费用金额未取得。</p></div></section>':'';
 page.innerHTML=pageHead('视觉评测','以可解释的指标检验识别结果，而非仅展示成功样例。')+stressPanel+budgetPanel+
 '<div class="card card-body"><b>数据与边界</b><p class="description">'+esc(r.dataset)+'</p><p class="small">'+esc(r.method_note)+'</p></div>'+
 refPanel+cropPanel+difyPanel+'<section class="card section-space"><div class="card-head"><h2>方法对比 · 探索性小样本</h2></div>'+table+'<div class="card-body"><p class="description">OCR 增加识别证据，但未必增加覆盖。暖光、同品牌多包装规格和空位均需要现场复核；此处不能外推到真实门店。</p></div></section>'+
 '<section class="card section-space"><div class="card-head"><h2>逐图评测</h2></div><div class="table-wrap"><table><thead><tr><th>样本</th><th>方法</th><th>SKU 正确 / 已知</th><th>空位正确 / 真实</th><th>OCR 成功格数</th><th>单次耗时</th></tr></thead><tbody>'+imageRows+'</tbody></table></div></section>'+
 '<section class="card section-space"><div class="card-head"><h2>混合方法失败与拒识样本（'+r.failures.length+'）</h2></div><div class="table-wrap"><table><thead><tr><th>货位</th><th>人工标签</th><th>算法输出</th><th>品牌线索</th><th>原因</th><th>OCR 文本</th></tr></thead><tbody>'+failed+'</tbody></table></div></section>';
 bind('ref-photo',()=>startSample('reference-photo'));bind('ref-controlled',()=>startSample('reference-controlled'));
 bind('crop-eval-clearcase',()=>startSample('crop-clearcase'));bind('crop-eval-controlled',()=>startSample('crop-controlled'));
 bind('dify-eval-warm',()=>startSample('dify-warm'));bind('dify-eval-cool',()=>startSample('dify-cool'));
}
function renderSettings(){
 const isEnterpriseAdmin=enterpriseSession?.role==='admin';
 $('#page').innerHTML=pageHead('模型与工作方式','运行模式明确区分样本回放、本地视觉计算与外部模型调用。')+
 '<section class="card"><div class="card-head"><h2>视觉识别服务</h2><span class="pill '+(data.config.configured?'green':'orange')+'">'+esc(data.config.api_status)+'</span></div><div class="card-body model-block"><div class="steps"><div class="step-card"><b>模拟货架回放</b><p>生成图像与人工标注，完整展示巡检复核流程，不运行模型。</p></div><div class="step-card"><b>受控 HSV 基线</b><p>'+(OFF?'离线回放后端实测的色相检测结果。':'后端对原创合成货架运行 CPU 色相规则。')+'不适用于通用实拍。</p></div><div class="step-card"><b>本地 HSV + OCR</b><p>'+(OFF?'离线仅回放后端实测数据。':'Tesseract '+(data.config.ocr_available?'可用':'未安装；降级为颜色基线')+'。')+'按规则网格提取品牌和识别证据，不向外部 API 发送照片。</p></div><div class="step-card"><b>上传真实照片</b><p>配置支持视觉输入的兼容 API 后，可发送照片并接收逐货位候选；未配置时可使用本地 HSV / OCR 或人工录入。</p></div></div><p class="small">Dify：'+(data.config.dify_configured?'已配置（需实际测试）':'未配置')+'。兼容 API 模型：'+esc(data.config.model||'未配置')+'。API 密钥只从后端环境变量读取，不写入浏览器或项目源代码。</p><pre class="code-block">STORELENS_VISION_URL=https://api.openai.com/v1/chat/completions\nSTORELENS_VISION_MODEL=你的视觉模型名称\nSTORELENS_VISION_KEY=你的密钥\n\nSTORELENS_UNIFIED_DIFY_BASE=https://api.dify.ai/v1\nSTORELENS_UNIFIED_DIFY_KEY=你的统一工作流 API Key</pre><p class="description">第三方视觉服务可能计费并处理上传的照片。请确认自己具有图片使用权限，避免包含清晰人脸或企业敏感信息。具体模型和端点需以你的服务商文档为准。</p></div></section>'+
 '<section class="card section-space"><div class="card-head"><h2>应用边界</h2></div><div class="card-body"><p class="small">V3.0 支持可选的本地企业账户与租户隔离；仍为 MVP：照片、巡检、商品目录、门店方案及任务持久化。没有生产级登录、组织权限、价格 OCR、库存系统接入或批量自动检测；未进行真实门店外部验证。部署公网前需要增加身份验证、数据隔离、加密和运维措施。</p>'+(OFF?'<div class="spaced">'+btn('reset-demo','重置离线演示数据','danger')+'</div>':'')+'</div></section>';
 bind('reset-demo',()=>{if(confirm('清空本浏览器的离线体验数据，恢复内置样例？')){offlineDB=clone(window.STORELENS_OFFLINE.db);saveLocal();init()}})
}
function openDialog(title,body,foot='',wide=false){$('#modal').hidden=false;$('#modal').innerHTML='<div class="dialog '+(wide?'wide':'')+'" role="dialog" aria-modal="true" aria-label="'+escAttr(title)+'"><div class="dialog-head"><h2>'+esc(title)+'</h2><button class="close" type="button" aria-label="关闭" id="modal-close">×</button></div><div class="dialog-body">'+body+'</div>'+(foot?'<div class="dialog-foot">'+foot+'</div>':'')+'</div>';bind('modal-close',closeDialog);bind('cancel-modal',closeDialog);document.body.style.overflow='hidden'}
function closeDialog(){if(busy&&$('#submit-upload')?.disabled)return;$('#modal').hidden=true;$('#modal').innerHTML='';document.body.style.overflow=''}
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!$('#modal').hidden)closeDialog()})
function openSamples(){
 openDialog('载入内置巡检样例','<div class="content-box">'+[['photo','V1.4 · 同品牌规格照片'],['controlled','V1.4 · 受控多规格样本']].map(([id,name])=>'<div class="card card-body"><div class="row-between"><div><h3>'+name+'</h3><p class="small">Dify 实测 + 参考图库 + OCR 复核候选</p></div>'+btn('reference-'+id,'载入','primary')+'</div></div>').join('')+'<div class="card card-body"><div class="row-between"><div><h3>模拟门店货架</h3><p class="small">生成式图片 · 24 个货位 · 人工标注回放（非真实模型推理）</p></div>'+btn('demo-photo','载入','primary')+'</div></div><div class="card card-body"><div class="row-between"><div><h3>原创受控货架 · HSV 基线</h3><p class="small">'+(OFF?'展示后端已运行基线的离线结果。':'真实执行 CPU 色相基线，仅针对受控合成样本。')+'</p></div>'+btn('demo-cv','载入','primary')+'</div></div>'+[['warm','暖光 · 单规格'],['cool','冷光 · 单规格'],['multi','多包装规格']].map(([id,name])=>'<div class="card card-body"><div class="row-between"><div><h3>'+name+'</h3><p class="small">模拟货架 · '+(OFF?'本地视觉实测回放':'本地视觉实时计算')+'</p></div>'+btn('vision-'+id,'载入','primary')+'</div></div>').join('')+[['warm','Dify 暖光实测'],['cool','Dify 冷光实测']].map(([id,name])=>'<div class="card card-body"><div class="row-between"><div><h3>'+name+'</h3><p class="small">控制台真实模型输出回放 · 原创模拟照片 · 逐格人工复核</p></div>'+btn('dify-'+id,'载入','primary')+'</div></div>').join('')+[['clearcase','裁切实测 · 同品牌多规格'],['controlled','裁切实测 · 深色商品']].map(([id,name])=>'<div class="card card-body"><div class="row-between"><div><h3>'+name+'</h3><p class="small">真实 Dify 调用 + 本地拒识结果回放 · 非真实门店</p></div>'+btn('crop-'+id,'载入','primary')+'</div></div>').join('')+'</div>',btn('cancel-modal','关闭'));
 bind('demo-photo',()=>startSample('photo'));bind('demo-cv',()=>startSample('calibration'));['warm','cool','multi'].forEach(id=>bind('vision-'+id,()=>startSample('vision-'+id)));['warm','cool'].forEach(id=>bind('dify-'+id,()=>startSample('dify-'+id)));['clearcase','controlled'].forEach(id=>bind('crop-'+id,()=>startSample('crop-'+id)));['photo','controlled'].forEach(id=>bind('reference-'+id,()=>startSample('reference-'+id)));
}
function startSample(kind){run(async()=>{audit=await api('/api/inspections/demo/'+kind,'POST');await refresh();chooseFirst();view='work';filter='exceptions';closeDialog();render();toast('样例巡检已创建')})}
function openUpload(storeId){
 let stores=data.stores.filter(s=>data.plans.some(p=>p.store_id===s.id)&&(typeof storeId!=='string'||s.id===storeId));
 if(!stores.length){toast('请先创建门店和标准陈列方案',true);view='stores';render();return;}
 openDialog('新建货架巡检','<form id="upload-form"><div class="form-field"><label for="upload-store">门店 / 标准陈列方案</label><select id="upload-store" class="input" name="store_id">'+stores.map(s=>'<option value="'+escAttr(s.id)+'">'+esc(s.name)+' · '+esc(data.plans.find(p=>p.store_id===s.id).name)+'</option>').join('')+'</select></div><label class="upload-zone" for="upload-file"><b>＋ 选择货架照片</b><p class="small">正面、完整货架，JPG / PNG / WebP，最大 8 MB</p><input id="upload-file" type="file" accept="image/jpeg,image/png,image/webp" name="file" required><img id="upload-preview" class="upload-preview" hidden alt="上传预览"><div id="file-name" class="small"></div></label><div class="form-field"><label for="upload-mode">识别方式</label><select class="input" id="upload-mode" name="mode"><option value="manual">人工录入（不调用 AI）</option><option value="local" '+(OFF?'disabled':'')+'>本地 HSV + OCR（无需外部 API）</option><option value="local_reference" '+(OFF?'disabled':'')+'>本地图库候选（0 次外部调用）</option><option value="dify" '+(OFF||!data.config.dify_configured?'disabled':'')+'>Dify 整图（需要授权）</option><option value="dify_budget" '+(OFF||data.config.dify_integration?.binding!=='unified'||!data.config.dify_integration?.vision_configured?'disabled':'')+'>Dify 预算模式（一次请求，最多 24 格）</option><option value="dify_crop" '+(OFF||!data.config.dify_configured?'disabled':'')+'>Dify 货位裁切 + OCR 拒识（需要授权）</option><option value="dify_reference" '+(OFF||!data.config.dify_configured?'disabled':'')+'>Dify + SKU 参考图库（需要授权）</option><option value="vision" '+(OFF||!data.config.configured?'disabled':'')+'>视觉模型 API（需要授权）</option></select><p class="hint-line">'+(OFF?'离线体验仅支持人工录入，本地识别和外部 API 需运行完整后端。':data.config.configured?'视觉模式会将照片和商品目录、最多 8 张参考图发送给已配置的服务。':'未配置外部模型；可使用本地视觉基线（不上传第三方）或人工录入。')+'</p></div><label id="consent-wrap" class="checkline" hidden><input id="consent" type="checkbox" name="consent" value="true">我确认拥有照片、目录和商品参考图的使用权，并允许发送到已配置的视觉服务（Dify 裁切模式发送编号拼图，SKU 参考图仅在本地比对）。</label><details class="advanced"><summary>网格边界设置（可选）</summary><p class="small">归一化坐标 0–1，建议完整正面照片，默认保留边缘。当前版本采用规则网格，不自动识别倾斜货架。</p><div class="layout-inputs">'+[['left','左','.035'],['top','上','.04'],['right','右','.965'],['bottom','下','.96']].map(([name,label,value])=>'<div class="form-field"><label>'+label+'</label><input type="number" min="0" max="1" step=".005" class="input" name="'+name+'" value="'+value+'"></div>').join('')+'</div>'+btn('suggest-layout','建议网格边界','',OFF)+'<p id="layout-suggestion" class="hint-line">'+(OFF?'离线版不计算网格建议。':'仅寻找规则分隔线，需人工核对。')+'</p></details><p class="description">上传后先确认每个货位，所有货位完成复核才能创建整改任务。</p></form>',btn('cancel-modal','取消')+btn('submit-upload','开始巡检','primary'));
 $('#upload-file').onchange=e=>{let f=e.target.files[0];if(!f)return;$('#file-name').textContent=f.name;if(!['image/jpeg','image/png','image/webp'].includes(f.type)||f.size>8*1024*1024){toast('请选择小于 8 MB 的 JPG/PNG/WebP',true);e.target.value='';return}let im=$('#upload-preview');if(im.src&&im.src.startsWith('blob:'))URL.revokeObjectURL(im.src);im.src=URL.createObjectURL(f);im.hidden=false};
 bind('suggest-layout',()=>{let f=$('#upload-form');if(!$('#upload-file').files?.length){toast('请先选择照片',true);return}run(async()=>{const result=await api('/api/layout/suggest','POST',new FormData(f));for(const [k,v] of Object.entries(result.layout))f.elements.namedItem(k).value=v;$('#layout-suggestion').textContent=result.warning+' 横向：'+result.axes.x.status+'；纵向：'+result.axes.y.status;toast('建议边界已填入，请核对后开始巡检')})});
 $('#upload-mode').onchange=e=>{$('#consent-wrap').hidden=!['vision','dify','dify_crop','dify_reference','dify_budget'].includes(e.target.value)};
 bind('submit-upload',()=>{let f=$('#upload-form');if(!f.reportValidity())return;let form=new FormData(f);if(['vision','dify','dify_crop','dify_reference','dify_budget'].includes(form.get('mode'))&&!$('#consent').checked){toast('请先确认视觉模型照片授权',true);return}let submit=$('#submit-upload');submit.disabled=true;submit.textContent='正在处理照片…';run(async()=>{audit=await api('/api/inspections/upload','POST',form);await refresh();view='work';chooseFirst();filter='all';submit.disabled=false;closeDialog();render();toast('新巡检已创建，请进行人工复核')})})
}
function openProduct(p){
 p=p||{sku:'',name:'',brand:'',color:'#25877f',price:null,description:''};
 openDialog(p.sku?'编辑商品 SKU':'新增商品 SKU','<form id="product-form"><div class="two-col"><div class="form-field"><label>SKU 编码</label><input class="input" name="sku" required maxlength="50" pattern="[A-Za-z0-9_\\-]+" value="'+escAttr(p.sku)+'" '+(p.sku?'readonly':'')+' placeholder="MINTA-330"></div><div class="form-field"><label>品牌</label><input class="input" name="brand" required maxlength="60" value="'+escAttr(p.brand)+'"></div></div><div class="form-field"><label>商品名称 / 规格</label><input class="input" name="name" required maxlength="100" value="'+escAttr(p.name)+'" placeholder="品牌 + 包装 + 净含量"></div><div class="two-col"><div class="form-field"><label>包装主色</label><input class="input" name="color" type="color" value="'+safeColor(p.color)+'"></div><div class="form-field"><label>参考价格（选填）</label><input name="price" type="number" min="0" step=".01" class="input" value="'+escAttr(p.price??'')+'"></div></div><div class="form-field"><label>视觉特征说明</label><textarea class="input" name="description" maxlength="250" rows="3" placeholder="如：330ml 易拉罐，绿色包装，白色商标">'+esc(p.description)+'</textarea></div><div class="form-field"><label>包装规格文字标记（逗号分隔）</label><input class="input" name="variant_terms" value="'+escAttr((p.variant_terms||[]).join(", ")) +'" placeholder="CLASSIC, 330 ML"><p class="hint-line">仅填写包装上真实可见、可区分规格的英文或数字词。</p></div><div class="form-field"><label>商品参考图库（最多四张）</label><div class="reference-gallery">'+(p.references||(p.reference?[p.reference]:[])).map(url=>'<img class="ref-preview" src="'+escAttr(photoSrc(url))+'" alt="当前参考图">').join('')+'</div>'+'<input class="input" type="file" id="ref-file" accept="image/jpeg,image/png,image/webp"><label class="checkline"><input id="ref-append" type="checkbox" checked>追加至图库；取消勾选将替换图库</label><p class="hint-line">Dify 模式仅本地匹配参考图，通用视觉 API 按授权发送参考图。</p></div></form>',btn('cancel-modal','取消')+btn('save-product','保存商品','primary'));
 bind('save-product',()=>{let f=$('#product-form');if(!f.reportValidity())return;let p=Object.fromEntries(new FormData(f));p.price=p.price===''?null:Number(p.price);p.variant_terms=(p.variant_terms||'').split(/[,，]/).map(x=>x.trim()).filter(Boolean);run(async()=>{await api('/api/catalog','POST',p);let f=$('#ref-file')?.files?.[0];if(f){let payload=new FormData();payload.append('file',f);payload.append('append',String($('#ref-append').checked));await api('/api/catalog/'+encodeURIComponent(p.sku)+'/reference','POST',payload)}await refresh();closeDialog();render();toast('商品信息已保存')})})
}
function openStore(){
 openDialog('新增门店','<form id="store-form"><div class="form-field"><label>门店名称</label><input class="input" name="name" maxlength="100" required></div><div class="form-field"><label>城市 / 地址</label><input class="input" name="location" maxlength="100"></div><div class="form-field"><label>门店类型</label><select class="input" name="type"><option>便利店</option><option>超市</option><option>商场</option><option>其他</option></select></div></form>',btn('cancel-modal','取消')+btn('save-store','保存门店','primary'));
 bind('save-store',()=>{const f=$('#store-form');if(!f.reportValidity())return;run(async()=>{let s=await api('/api/stores','POST',Object.fromEntries(new FormData(f)));await refresh();closeDialog();render();toast('门店已创建，请配置标准陈列');openPlan(s.id)})})
}
function openPlan(id){
 let s=data.stores.find(s=>s.id===id),p=data.plans.find(p=>p.store_id===id);
 if(!s||!data.catalog.length){toast('请先添加商品目录',true);return}
 let rows=clone(p?.rows||[[data.catalog[0].sku,data.catalog[0].sku],[data.catalog[0].sku,data.catalog[0].sku]]);
 openDialog('标准陈列方案 · '+s.name,'<form id="plan-form"><div class="form-field"><label>方案名称</label><input class="input" id="plan-name" value="'+escAttr(p?.name||'标准陈列方案')+'" maxlength="100" required></div><div class="two-col"><div class="form-field"><label>层数（1–6）</label><input id="plan-rows" type="number" class="input" min="1" max="6" value="'+rows.length+'"></div><div class="form-field"><label>每层货位（1–12）</label><input id="plan-cols" type="number" class="input" min="1" max="12" value="'+rows[0].length+'"></div></div><div id="plan-editor"></div><p class="description">每个格子代表一个正面商品货位。更改仅影响新的巡检，不修改历史方案。</p></form>',btn('cancel-modal','取消')+btn('save-plan','保存标准陈列','primary'),true);
 function draw(){let R=rows.length,C=rows[0].length;$('#plan-editor').innerHTML='<div class="plan-editor" style="grid-template-columns:repeat('+C+',minmax(102px,1fr))">'+rows.flatMap((r,i)=>r.map((sku,j)=>'<select class="input" title="货位 '+(i+1)+'-'+(j+1)+'" data-cell="'+i+'-'+j+'">'+data.catalog.map(p=>'<option value="'+escAttr(p.sku)+'" '+(p.sku===sku?'selected':'')+'>'+esc(p.sku)+'</option>').join('')+'</select>')).join('')+'</div>';$$('[data-cell]').forEach(el=>el.onchange=()=>{let [i,j]=el.dataset.cell.split('-').map(Number);rows[i][j]=el.value})}
 draw();function resize(){let R=Math.min(6,Math.max(1,Math.floor(Number($('#plan-rows').value)||1))),C=Math.min(12,Math.max(1,Math.floor(Number($('#plan-cols').value)||1)));$('#plan-rows').value=R;$('#plan-cols').value=C;rows=Array.from({length:R},(_,i)=>Array.from({length:C},(_,j)=>rows[i]?.[j]||data.catalog[0].sku));draw()}
 $('#plan-rows').onchange=resize;$('#plan-cols').onchange=resize;
 bind('save-plan',()=>{if(!$('#plan-form').reportValidity())return;run(async()=>{await api('/api/plans/'+id,'PUT',{name:$('#plan-name').value,rows});await refresh();closeDialog();render();toast('标准陈列方案已保存')})})
}
let agentReplay=null,agentAnswer=null,agentQuery='',agentScope='demo',agentMode=OFF?'replay':'rule',agentConsent=false,kbData=null,kbResults=null,kbQuery='';
const modeNames={dify_console_replay:'Dify 控制台实测回放',dify:'Dify 实时规划 + 证据选择',rule:'本地规则（非模型）'};
function renderAgent(){
 const page=$('#page');
 if(!agentReplay){page.innerHTML=pageHead('经营助手','正在读取测试与证据…');api('/api/agent/replays').then(x=>{agentReplay=x;if(view==='agent')renderAgent()}).catch(e=>{if(view==='agent')page.innerHTML=pageHead('经营助手',e.message)});return}
 const r=agentReplay.report, a=agentAnswer, modes=OFF?'<option value="replay">Dify 实测回放</option>':'<option value="rule">本地规则 · 实时数据</option><option value="dify" '+(!data.config.agent_configured?'disabled':'')+'>Dify 实时 Agent</option><option value="replay">Dify 实测回放</option>';
 page.innerHTML=pageHead('AI 零售经营助手','查询陈列风险、整改任务、商品和制度；只读执行，所有回答保留证据来源。')+
 '<div class="agent-kpis"><div class="card agent-stat"><span>原始模型规划</span><strong>'+r.raw_plan_pass+' / '+r.case_count+'</strong><small>销售口径误路由 1 次</small></div><div class="card agent-stat"><span>系统验收案例</span><strong>'+r.system_pass+' / '+r.case_count+'</strong><small>含权限与数据边界</small></div><div class="card agent-stat"><span>制度检索 Top-3</span><strong>'+r.top3+' / '+r.positive_queries+'</strong><small>小样本开发测试</small></div></div>'+
 '<div class="agent-layout"><section class="card"><div class="card-head"><h2>经营问答</h2><span class="pill green">只读</span></div><div class="card-body"><form id="agent-form"><div class="two-col"><div class="form-field"><label for="agent-scope">数据范围</label><select id="agent-scope" class="input"><option value="demo">模拟经营数据 · 2026-12-30</option>'+(!OFF?'<option value="live">本地数据库 · 含已载入样例</option>':'')+'</select></div><div class="form-field"><label for="agent-mode">运行方式</label><select id="agent-mode" class="input">'+modes+'</select></div></div><label for="agent-q">提出业务问题</label><textarea id="agent-q" class="input agent-input" rows="3" maxlength="500" placeholder="例如：本周哪些门店陈列问题最严重？" required>'+esc(agentQuery)+'</textarea><div id="agent-consent-wrap" '+(agentMode==='dify'?'':'hidden')+' class="agent-consent"><label><input type="checkbox" id="agent-consent" '+(agentConsent?'checked':'')+'> 我授权将本次问题及有限业务证据发送给 Dify</label></div><div class="action-line agent-submit"><small>'+(OFF?'离线仅回放已保存的六个问题。':data.config.agent_configured?'实时模式可使用独立 Dify 工作流。':'Dify API 未配置；本地规则可实时查询。')+'</small><button type="submit" class="btn primary" id="agent-ask">查询</button></div></form>'+
 (a?'<div class="agent-result"><div class="agent-response-head"><span class="pill '+(a.status==='answer'?'green':'orange')+'">'+esc(a.status==='answer'?'有依据回答':a.status==='refuse'?'权限拒绝':a.status==='unsupported'?'数据不可用':a.status)+'</span><span class="small">'+esc(modeNames[a.mode]||a.mode)+' · '+esc(a.scope==='demo'?'原创模拟数据':'本地记录（可能含模拟）')+'</span></div><h3>'+esc(a.question)+'</h3><div class="agent-answer-text">'+esc(a.answer)+'</div><p class="small">'+esc(a.provenance||a.warning||'助手不执行业务变更。')+'</p></div>':'<div class="agent-placeholder"><h3>选择一条测试问题开始</h3><p>先用模拟数据验收工具编排与制度检索，再连接本地已确认巡检。</p></div>')+'</div></section>'+
 '<aside class="card"><div class="card-head"><h2>实测案例</h2><span class="pill">6 条</span></div><div class="card-body agent-examples">'+agentReplay.cases.map((x,i)=>'<button type="button" class="agent-example" data-example="'+i+'"><span>'+esc(x.question)+'</span><small>'+esc(x.status==='answer'?'证据回放':x.status==='refuse'?'权限测试':'数据边界测试')+'</small></button>').join('')+'</div></aside></div>'+
 (a?'<section class="card section-space"><div class="card-head"><h2>工具执行轨迹</h2><span class="small">'+(a.model_meta||[]).length+' 条模型／规划记录</span></div><div class="card-body trace-list">'+a.trace.map(t=>'<div class="trace-item"><span class="pill '+(t.status==='ok'?'green':'orange')+'">'+esc(t.status)+'</span><b>'+esc(t.tool)+'</b><span>'+esc(t.count)+' 条证据</span><small>'+esc(t.note||'确定性查询完成')+'</small></div>').join('')+(a.raw_model_plan?'<details><summary>查看原始模型决策（系统独立拦截）</summary><pre class="code-block">'+esc(JSON.stringify(a.raw_model_plan,null,2))+'</pre></details>':'')+'</div></section>'+
 '<section class="card section-space"><div class="card-head"><h2>可核查证据</h2><span class="pill">'+a.evidence.length+' 条</span></div><div class="card-body evidence-grid">'+(a.evidence.length?a.evidence.map(e=>'<article class="evidence-card"><div><span class="pill blue">'+esc(e.id)+'</span> <b>'+esc(e.title)+'</b></div><p>'+esc(e.text)+'</p><small>'+esc(e.source.kind)+' · '+esc(e.source.title||e.source.audit_id||e.source.task_id||e.source.sku||'统计范围')+(e.source.version?' · V'+esc(e.source.version)+' · '+esc(e.source.chunk_id):'')+'</small><details><summary>来源详情</summary><pre class="code-block">'+esc(JSON.stringify(e.source,null,2))+'</pre></details></article>').join(''):'<p class="small">未提供证据，不编造回答。</p>')+'</div></section>':'');
 $('#agent-scope').value=agentScope;$('#agent-mode').value=agentMode;
 $('#agent-mode').onchange=()=>{agentMode=$('#agent-mode').value;$('#agent-consent-wrap').hidden=agentMode!=='dify';if(agentMode==='replay')$('#agent-scope').value='demo'};
 $('#agent-scope').onchange=()=>{agentScope=$('#agent-scope').value};
 async function ask(){
  if(busy)return;agentQuery=$('#agent-q').value.trim();agentScope=$('#agent-scope').value;agentMode=$('#agent-mode').value;agentConsent=!!$('#agent-consent')?.checked;
  if(!agentQuery)return;const b=$('#agent-ask');b.disabled=true;b.textContent='正在获取证据…';
  await run(async()=>{if(agentMode==='replay'){const found=agentReplay.cases.find(c=>c.question===agentQuery);if(!found)throw Error('请选择六条已保存的测试问题，任意问题请使用本地规则或实时模型。');agentAnswer=clone(found)}else agentAnswer=await api('/api/agent/chat','POST',{question:agentQuery,scope:agentScope,mode:agentMode,consent:agentConsent});if(view==='agent')renderAgent()});if(view==='agent'&&$('#agent-ask')){$('#agent-ask').disabled=false;$('#agent-ask').textContent='查询'}
 }
 $('#agent-form').onsubmit=e=>{e.preventDefault();ask()};
 $$('[data-example]').forEach(el=>el.onclick=()=>{agentMode='replay';agentScope='demo';agentQuery=agentReplay.cases[+el.dataset.example].question;agentAnswer=clone(agentReplay.cases[+el.dataset.example]);renderAgent()});
}
function renderKnowledge(){
 const page=$('#page');if(!kbData){page.innerHTML=pageHead('经营知识库','正在读取知识资料…');api('/api/knowledge').then(x=>{kbData=x;if(view==='knowledge')renderKnowledge()}).catch(e=>{if(view==='knowledge')page.innerHTML=pageHead('经营知识库',e.message)});return}
 page.innerHTML=pageHead('经营知识库','制度切片、中文关键词检索与稳定引用；本地词法 RAG，无向量模型。',OFF?'':btn('add-kb','＋ 添加制度文本','primary'))+
 '<div class="agent-kpis"><div class="card agent-stat"><span>制度文件</span><strong>'+kbData.documents.length+'</strong><small>含原创模拟制度</small></div><div class="card agent-stat"><span>检索片段</span><strong>'+kbData.chunks+'</strong><small>按章切片、稳定编号</small></div><div class="card agent-stat"><span>索引方式</span><strong class="smaller">词法检索</strong><small>BM25 风格 + 标题加权</small></div></div>'+
 '<section class="card"><div class="card-head"><h2>制度资料</h2></div><div class="card-body kb-list">'+kbData.documents.map(d=>'<details class="kb-doc"><summary><b>'+esc(d.title)+'</b><span class="pill">'+esc(d.kind)+' · V'+esc(d.version)+'</span></summary><pre class="kb-text">'+esc(d.text)+'</pre></details>').join('')+'</div></section>'+
 '<section class="card section-space"><div class="card-head"><h2>检索测试</h2></div><div class="card-body">'+(OFF?'<p class="small">离线版仅查看制度及经营助手的真实检索证据回放。任意检索请运行后端。</p>':'<form id="kb-search" class="action-line"><input id="kb-query" class="input" maxlength="500" placeholder="例如：疑似空位如何处理" value="'+esc(kbQuery)+'" required><button class="btn primary" type="submit">检索</button></form>')+
 (kbResults?'<div class="evidence-grid section-space">'+(kbResults.length?kbResults.map(x=>'<article class="evidence-card"><b>'+esc(x.section)+'</b><p>'+esc(x.text)+'</p><small>'+esc(x.title)+' · V'+esc(x.version)+' · '+esc(x.chunk_id)+' · 相关性 '+esc(x.score)+'</small></article>').join(''):'<p class="small">无足够相关证据。</p>')+'</div>':'')+'</div></section>';
 bind('add-kb',()=>{openDialog('添加制度资料','<form id="kb-form"><div class="form-field"><label>标题</label><input class="input" name="title" maxlength="100" required></div><div class="form-field"><label>版本</label><input class="input" name="version" value="1.0" maxlength="30" required></div><div class="form-field"><label>制度正文（Markdown 标题分段更佳）</label><textarea class="input" name="text" rows="9" minlength="20" maxlength="30000" required></textarea></div><p class="description">仅保存于本地数据库。不要输入秘钥和未经授权的客户信息。</p></form>',btn('cancel-modal','取消')+btn('save-kb','保存资料','primary'));bind('save-kb',()=>{let f=$('#kb-form');if(!f.reportValidity())return;run(async()=>{await api('/api/knowledge','POST',Object.fromEntries(new FormData(f)));kbData=await api('/api/knowledge');closeDialog();renderKnowledge();toast('制度已添加')})})});
 if(!OFF)$('#kb-search').onsubmit=e=>{e.preventDefault();kbQuery=$('#kb-query').value;run(async()=>{kbResults=(await api('/api/knowledge/search?query='+encodeURIComponent(kbQuery))).results;if(view==='knowledge')renderKnowledge()})};
}
const pilotDefaults={monthly_inspections:600,manual_minutes:12,assisted_minutes:7,hourly_cost:45,api_cost:.25,monthly_fee:399,setup_cost:1500,amort_months:6};
function pilotCalc(x){
 if(Object.keys(x).length!==Object.keys(pilotDefaults).length||Object.keys(pilotDefaults).some(k=>typeof x[k]!=='number'||!Number.isFinite(x[k])||x[k]<0||x[k]>1e8)||x.amort_months<=0)throw Error('请输入有限非负数，摊销月数须大于 0');
 const hours=x.monthly_inspections*(x.manual_minutes-x.assisted_minutes)/60,saving=hours*x.hourly_cost,api=x.monthly_inspections*x.api_cost,net=saving-api-x.monthly_fee,amort=x.setup_cost/x.amort_months,round=n=>Math.round(n*100)/100;
 return {hours_saved:round(hours),labor_saving:round(saving),api_monthly:round(api),net_before_setup:round(net),setup_amortization:round(amort),net_monthly:round(net-amort),payback_months:net>0?round(x.setup_cost/net):null,warning:'情景假设；新流程时间必须含人工复核，不是实际客户 ROI。'};
}
function renderPilot(){
 const labels={monthly_inspections:'每月巡检次数',manual_minutes:'原人工用时（分钟/次）',assisted_minutes:'新流程含复核用时（分钟/次）',hourly_cost:'人工小时成本（元）',api_cost:'每次 API 成本（元）',monthly_fee:'月服务费（元）',setup_cost:'一次性实施成本（元）',amort_months:'实施成本摊销（月）'};
 $('#page').innerHTML=pageHead('商业试点与价值测算','从真实业务基线出发设计验收，以下数值均为可编辑假设，不是已实现收益。')+
 '<div class="agent-layout"><section class="card"><div class="card-head"><h2>试点成本假设</h2></div><div class="card-body"><form id="pilot-form"><div class="two-col">'+Object.entries(pilotDefaults).map(([k,v])=>'<div class="form-field"><label for="pilot-'+k+'">'+labels[k]+'</label><input class="input" type="number" id="pilot-'+k+'" name="'+k+'" value="'+v+'" min="'+(k==='amort_months'?'.01':'0')+'" max="100000000" step="any" required></div>').join('')+'</div><button class="btn primary" type="submit">重新测算</button></form></div></section><section class="card"><div class="card-head"><h2>月度增量价值</h2><span class="pill orange">情景推演</span></div><div class="card-body" id="pilot-results"></div></section></div>'+
 '<section class="card section-space"><div class="card-head"><h2>客户试点验收路径</h2></div><div class="card-body"><div class="steps"><div class="step-card"><b>01 · 业务基线</b><p>访谈区域经理与巡店员，记录人工巡检时间、漏检与闭环指标。</p></div><div class="step-card"><b>02 · 并行盲测</b><p>同一批授权照片，先独立人工标注，再对照模型、拒识和复核结果。</p></div><div class="step-card"><b>03 · 联合验收</b><p>预先确定错误空位、SKU 查准率、复核耗时和闭环率目标；记录失败样本。</p></div><div class="step-card"><b>04 · 付费试点</b><p>按实际使用量与全成本确定报价，确认客户付费意愿后再扩店。</p></div></div></div></section>';
 function show(r){$('#pilot-results').innerHTML='<div class="pilot-highlight"><small>月净节约（含实施摊销）</small><strong style="color:'+(r.net_monthly>=0?'var(--accent)':'var(--danger)')+'">¥ '+r.net_monthly.toLocaleString('zh-CN',{maximumFractionDigits:2})+'</strong></div><div class="pilot-lines">'+[['净节约工时',r.hours_saved+' 小时'],['人工成本节约','¥ '+r.labor_saving],['API 月支出','¥ '+r.api_monthly],['实施摊销','¥ '+r.setup_amortization],['预计回收期',r.payback_months===null?'无正净收益，不计算':r.payback_months+' 月']].map(([k,v])=>'<div><span>'+k+'</span><b>'+v+'</b></div>').join('')+'</div><p class="small">'+esc(r.warning)+'</p>'}
 show(pilotCalc(pilotDefaults));$('#pilot-form').onsubmit=e=>{e.preventDefault();try{show(pilotCalc(Object.fromEntries([...new FormData($('#pilot-form'))].map(([k,v])=>[k,Number(v)]))))}catch(err){toast(err.message,true)}};
}

// V1.6 offline SFA parity: no location gathering, role selector is simulation, not authentication.
const SFA_LABEL={planned:'待拜访',in_progress:'执行中',submitted:'待主管验收',returned:'退回补充',approved:'已验收',cancelled:'已取消'};
const SFA_PROMO={checked:'已现场查看',none:'未发现活动',pending:'待核查'};
const SFA_EVENTS={create:'创建计划',checkin:'手工签到',submit:'离店提交',approve:'主管验收',return:'主管退回',cancel:'取消计划'};
const sfaChinaDate=(d=new Date())=>new Date(+d+28800000).toISOString().slice(0,10);
const sfaTime=x=>new Date(x).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false});
function sfaValidDay(s){if(typeof s!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(s)||Number.isNaN(Date.parse(s+'T00:00:00+08:00'))||sfaChinaDate(new Date(s+'T00:00:00+08:00'))!==s)throw Error('无效拜访日期');return s}
function sfaActor(people,id,role){const p=people.find(x=>x.id===id&&x.role===role);if(!p)throw Error('操作身份不匹配');return p}
function sfaText(x,max,min=0){if(typeof x!=='string'||x.trim().length<min||x.trim().length>max)throw Error('文本长度须为 '+min+'–'+max+' 字符');return x.trim()}
function sfaEvent(v,action,actor,at,details){v.revision++;v.history.push({action,actor_id:actor.id,actor_name:actor.name,at:at.toISOString(),details});return v}
function sfaScheduled(v){return new Date(v.date+'T'+v.planned_time+':00+08:00')}
function sfaCreate(p,stores,visits,people,at=new Date(),id='visit-'+randomId()){
 const rep=sfaActor(people,p.rep_id,'rep'),mgr=sfaActor(people,p.actor_id,'manager');
 if(rep.region!==mgr.region)throw Error('只能为本片区销售人员安排计划');
 let date=sfaValidDay(p.date);if(date<sfaChinaDate(at)||date>sfaChinaDate(new Date(+at+90*86400000)))throw Error('只允许创建今天至未来 90 天的拜访');
 if(typeof p.planned_time!=='string'||!/^([01]\d|2[0-3]):[0-5]\d$/.test(p.planned_time))throw Error('预计到店时间无效');
 const store=stores.find(s=>s.id===p.store_id);if(!store)throw Error('门店不存在');
 if(visits.some(v=>v.date===date&&v.store_id===store.id&&v.status!=='cancelled'))throw Error('同一门店同日已有未取消拜访');
 if(visits.some(v=>v.date===date&&v.rep_id===rep.id&&v.planned_time===p.planned_time&&v.status!=='cancelled'))throw Error('该销售同一时间已有安排');
 let v={id,store_id:store.id,store_name:store.name,rep_id:rep.id,rep_name:rep.name,region:rep.region,date,planned_time:p.planned_time,objective:sfaText(p.objective??'',200,2),status:'planned',revision:0,created_at:at.toISOString(),checkin_at:null,checkout_at:null,submitted_at:null,reviewed_at:null,audit_id:null,execution:null,history:[],origin:'local'};
 return sfaEvent(v,'create',mgr,at,{objective:v.objective});
}
function sfaLinkedIds(v){return [...new Set([v.audit_id,...v.history.filter(e=>e.action==='submit').map(e=>e.details?.audit_id)].filter(Boolean))]}
function sfaUsed(aid,visits,id){return visits.some(v=>v.id!==id&&(v.audit_id===aid||v.history.some(e=>e.details?.audit_id===aid)))}
function sfaEligible(a,v,visits){return !!(v.checkin_at&&a.id&&a.store.id===v.store_id&&a.status==='已确认'&&a.metrics.reviewed===a.metrics.total&&a.metrics.total>0&&a.finalized_at&&Date.parse(a.created_at)>=Date.parse(v.checkin_at)&&Date.parse(a.finalized_at)>=Date.parse(a.created_at)&&!sfaUsed(a.id,visits,v.id))}
function sfaTransition(old,p,visits,audits,people,at=new Date()){
 let v=clone(old),act=p.action;
 if(!Number.isInteger(p.revision)||p.revision!==v.revision)throw Error('记录已变化，请刷新后重试');
 if(!['checkin','submit','approve','return','cancel'].includes(act))throw Error('不支持的拜访操作');
 let role=['checkin','submit'].includes(act)?'rep':'manager',actor=sfaActor(people,p.actor_id,role);
 if((role==='rep'&&actor.id!==v.rep_id)||actor.region!==v.region)throw Error('操作身份不属于该拜访');
 if(+at<Date.parse(v.history.at(-1).at))throw Error('操作时间早于上次事件');
 if(act==='checkin'){
  if(v.status!=='planned')throw Error('只有待拜访可签到');
  if(sfaChinaDate(at)!==v.date)throw Error('只能在计划日期签到（北京时间）');
  if(p.attested!==true)throw Error('请确认手工到店声明；系统不采集定位');
  if(visits.some(x=>x.id!==v.id&&x.rep_id===v.rep_id&&x.status==='in_progress'))throw Error('该销售已有执行中拜访，请先提交');
  v.status='in_progress';v.checkin_at=at.toISOString();return sfaEvent(v,act,actor,at,{method:'manual_self_report',location_verified:false});
 }
 if(act==='submit'){
  if(!['in_progress','returned'].includes(v.status))throw Error('只有执行中或退回补充的拜访可以提交');
  const a=audits.find(a=>a.id===p.audit_id);if(!a||!sfaEligible(a,v,visits)||Date.parse(a.finalized_at)>+at)throw Error('请选择本次签到后创建且已逐格确认的同门店巡检；不得复用其他拜访的证据');
  if(p.communicated!==true)throw Error('请确认已记录门店沟通');
  if(!Object.hasOwn(SFA_PROMO,p.promotion))throw Error('请选择促销现场观察状态');
  const note=sfaText(p.note??'',500,5),followup=sfaText(p.followup??'',500),m=a.metrics;
  if((m.confirmed_gaps+m.misplaced+m.unknown>0||p.promotion==='pending')&&followup.length<5)throw Error('存在陈列异常或待核查活动，请填写至少 5 字的后续处理安排');
  Object.assign(v,{status:'submitted',audit_id:a.id,checkout_at:v.checkout_at||at.toISOString(),submitted_at:at.toISOString(),reviewed_at:null,execution:{communicated:true,promotion:p.promotion,note,followup,audit_source:a.source,audit_metrics:Object.fromEntries(['total','match','confirmed_gaps','misplaced','unknown','compliance'].map(k=>[k,m[k]]))}});
  return sfaEvent(v,act,actor,at,{audit_id:a.id,execution:clone(v.execution),first_checkout_at:v.checkout_at});
 }
 if(['approve','return'].includes(act)){
  if(v.status!=='submitted')throw Error('只有待主管验收的拜访可以审核');
  const reason=sfaText(p.reason??'',500,act==='return'?5:0),a=audits.find(a=>a.id===v.audit_id);
  if(!a||!sfaEligible(a,v,visits))throw Error('关联巡检证据不可用');
  v.status=act==='approve'?'approved':'returned';v.reviewed_at=at.toISOString();return sfaEvent(v,act,actor,at,{reason,audit_id:a.id});
 }
 if(v.status!=='planned')throw Error('只有待拜访计划可以取消');
 const reason=sfaText(p.reason??'',500,5);v.status='cancelled';return sfaEvent(v,act,actor,at,{reason});
}
function sfaSummary(visits,tasks,at){
 const active=visits.filter(v=>v.status!=='cancelled'),checked=active.filter(v=>v.checkin_at),out=checked.filter(v=>v.checkout_at),approved=active.filter(v=>v.status==='approved').length,ontime=checked.filter(v=>Date.parse(v.checkin_at)<=+sfaScheduled(v)+900000).length;
 const ids=new Set(active.flatMap(sfaLinkedIds)),linked=[...new Map(tasks.filter(t=>ids.has(t.audit_id)).map(t=>[t.id,t])).values()],pct=(a,b)=>b?Math.round(a/b*1000)/10:null,ct=s=>active.filter(v=>v.status===s).length;
 return {planned:active.length,cancelled:visits.length-active.length,checked_in:checked.length,submitted_ever:out.length,approved,overdue:active.filter(v=>v.status==='planned'&&+at>+sfaScheduled(v)+900000).length,awaiting_review:ct('submitted'),returned:ct('returned'),in_progress:ct('in_progress'),coverage_stores:new Set(checked.map(v=>v.store_id)).size,planned_stores:new Set(active.map(v=>v.store_id)).size,visit_rate:pct(checked.length,active.length),acceptance_rate:pct(approved,active.length),on_time:ontime,on_time_rate:pct(ontime,checked.length),avg_minutes:out.length?Math.round(out.reduce((s,v)=>s+(Date.parse(v.checkout_at)-Date.parse(v.checkin_at))/60000,0)/out.length*10)/10:null,duration_count:out.length,linked_tasks:linked.length,open_tasks:linked.filter(t=>t.status!=='已完成').length};
}
function sfaRecommend(visits,audits,tasks,stores,date,at){
 const scheduled=new Set(visits.filter(v=>v.date===date&&v.status!=='cancelled').map(v=>v.store_id));
 return stores.filter(s=>!scheduled.has(s.id)).map(s=>{
  const pool=audits.filter(a=>a.store.id===s.id&&Date.parse(a.created_at)<=+at),last=pool.filter(a=>a.status==='已确认'&&Date.parse(a.finalized_at)<=+at).sort((a,b)=>Date.parse(b.finalized_at)-Date.parse(a.finalized_at))[0],ids=new Set(pool.map(a=>a.id)),op=tasks.filter(t=>t.status!=='已完成'&&ids.has(t.audit_id)),m=last?.metrics||{},high=op.filter(t=>t.priority==='高').length,gaps=m.confirmed_gaps||0,misplaced=m.misplaced||0,unknown=m.unknown||0;
  return {store_id:s.id,store_name:s.name,score:3*high+op.length+2*gaps+misplaced+unknown+(last?0:2),open_tasks:op.length,high_tasks:high,gaps,misplaced,unknown,latest_confirmed_audit_id:last?.id||null,latest_confirmed_at:last?.finalized_at||null,task_ids:op.map(t=>t.id),reason:last?'依据最新已确认陈列异常和当前未完成任务（不代表销售或库存）':'无已确认巡检，需现场建立基线'};
 }).sort((a,b)=>b.score-a.score||(a.store_name<b.store_name?-1:a.store_name>b.store_name?1:0)).slice(0,20);
}
function sfaProject(visits,audits,tasks,stores,date,at,people){
 const records=visits.filter(v=>v.date===date).sort((a,b)=>a.planned_time.localeCompare(b.planned_time)||a.id.localeCompare(b.id));
 const rows=records.map(v=>{let a=audits.find(a=>a.id===v.audit_id);return {...clone(v),evidence:a?{id:a.id,source:a.source,metrics:a.metrics,status:a.status,confirmed_at:a.finalized_at,tasks:tasks.filter(t=>t.audit_id===a.id)}:null,historical_tasks:tasks.filter(t=>sfaLinkedIds(v).includes(t.audit_id)&&t.audit_id!==v.audit_id),eligible_audits:['in_progress','returned'].includes(v.status)?audits.filter(a=>sfaEligible(a,v,visits)&&Date.parse(a.finalized_at)<=+at).map(a=>({id:a.id,source:a.source,created_at:a.created_at,compliance:a.metrics.compliance})):[]}});
 return {scope:'local',date,as_of:at.toISOString(),people,stores,visits:rows,summary:sfaSummary(records,tasks,at),recommendations:sfaRecommend(visits,audits,tasks,stores,date,at),by_rep:people.filter(p=>p.role==='rep').map(p=>({rep_id:p.id,name:p.name,region:p.region,...sfaSummary(records.filter(v=>v.rep_id===p.id),tasks,at)})),warning:'签到为操作身份的手工声明，不采集 GPS 或验证物理到店；验收为主管工作流模拟，未实现企业认证。整改任务未完成可继续跟踪，拜访验收不等于整改闭环。'};
}
function offlineSfa(path,method,obj,d){
 const people=window.STORELENS_OFFLINE.sfa.people,stores=d.stores.filter(s=>d.plans.some(p=>p.store_id===s.id)),visits=d.visits||(d.visits=[]),at=new Date();
 if(path.split('?')[0]==='/api/sfa'&&method==='GET'){
  const match=path.match(/[?&]scope=([^&]+)/),scope=match?decodeURIComponent(match[1]):'demo',m=path.match(/[?&]date=([^&]+)/);
  if(scope==='demo'){if(m&&decodeURIComponent(m[1])!=='2026-12-30')throw Error('模拟验收场景固定为 2026-12-30');return clone(window.STORELENS_OFFLINE.sfa)}
  if(scope!=='local')throw Error('无效数据范围');
  return clone(sfaProject(visits,d.full,d.tasks,stores,sfaValidDay(m?decodeURIComponent(m[1]):sfaChinaDate(at)),at,people));
 }
 if(method==='POST'&&path==='/api/sfa/visits'){let v=sfaCreate(obj,stores,visits,people,at);visits.push(v);saveLocal();return clone(v)}
 const m=path.match(/^\/api\/sfa\/visits\/([^/]+)\/actions$/);
 if(method==='POST'&&m){const i=visits.findIndex(v=>v.id===decodeURIComponent(m[1]));if(i<0)throw Error('记录不存在');let v=sfaTransition(visits[i],obj,visits,d.full,people,at);visits[i]=v;saveLocal();return clone(v)}
 throw Error('无效 SFA 接口');
}
// SFA console
let sfaData=null,sfaScope='demo',sfaDate='2026-12-30',sfaIdentity='mgr-west',sfaStatusFilter='all',sfaRepFilter='all',sfaActiveVisit=null;
const sfaPill=s=>'<span class="pill '+(s==='approved'?'green':s==='returned'?'red':s==='submitted'?'blue':s==='in_progress'?'orange':'')+'">'+esc(SFA_LABEL[s]||s)+'</span>';
const sfaPct=x=>x===null?'—':Number(x).toFixed(1)+'%';
const sfaCurrentPerson=()=>sfaData?.people.find(p=>p.id===sfaIdentity);
function sfaReload(){sfaData=null;renderSfa()}
function renderSfa(){
 const page=$('#page');if(!sfaData){const scope=sfaScope,date=sfaDate;page.innerHTML=pageHead('销售拜访管理','读取拜访日程与证据…');api('/api/sfa?scope='+scope+'&date='+encodeURIComponent(date)).then(x=>{if(view==='sfa'&&sfaScope===scope&&sfaDate===date){sfaData=x;renderSfa()}}).catch(e=>{if(view==='sfa')page.innerHTML=pageHead('销售拜访管理',e.message,btn('sfa-retry','重试')) ;bind('sfa-retry',sfaReload)});return}
 const d=sfaData,m=d.summary,local=d.scope==='local',person=sfaCurrentPerson(),canPlan=local&&person?.role==='manager',rows=d.visits.filter(v=>(sfaStatusFilter==='all'||v.status===sfaStatusFilter)&&(sfaRepFilter==='all'||v.rep_id===sfaRepFilter));
 const card=(label,value,sub,alert=false)=>'<div class="card agent-stat sfa-stat"><span>'+esc(label)+'</span><strong '+(alert?'style="color:var(--warn)"':'')+'>'+esc(value)+'</strong><small>'+esc(sub)+'</small></div>';
 page.innerHTML=pageHead('销售拜访管理','SFA · 从计划排访、到店执行到主管验收的终端业务闭环。',btn('sfa-export','导出日清单')+(canPlan?btn('sfa-create','＋ 新建拜访','primary'):''))
 +'<div class="sfa-scope card"><div class="sfa-switch"><button class="btn '+(!local?'primary':'')+'" id="sfa-demo">模拟经营场景</button><button class="btn '+(local?'primary':'')+'" id="sfa-local">本地实操</button></div><div class="sfa-scope-info"><span class="pill '+(local?'green':'orange')+'">'+(local?'操作本地数据':'固定模拟数据 · 只读')+'</span><small>'+(local?'可使用内置虚构身份操作实际本地记录（含已载入样例）':'2026-12-30 13:00 · 7 条原创虚构拜访')+'</small></div></div>'
 +'<div class="sfa-kpis">'+card('计划拜访',m.planned,'不含 '+m.cancelled+' 条取消')+card('签到覆盖率',sfaPct(m.visit_rate),m.checked_in+' / '+m.planned+' 个计划（手工签到）')+card('计划验收率',sfaPct(m.acceptance_rate),m.approved+' / '+m.planned+' 个计划')+card('关联待整改',m.open_tasks,m.linked_tasks+' 条关联任务 · 不随验收清零',m.open_tasks>0)+'</div>'
 +'<div class="sfa-brief card"><div><small>待主管验收</small><b>'+m.awaiting_review+'</b></div><div><small>退回补充</small><b>'+m.returned+'</b></div><div><small>超时未签到</small><b>'+m.overdue+'</b></div><div><small>签到准时率</small><b>'+sfaPct(m.on_time_rate)+'</b></div><div><small>平均到店执行</small><b>'+(m.avg_minutes===null?'—':m.avg_minutes+' 分钟')+'</b></div></div>'
 +'<section class="card section-space"><div class="card-head"><h2>拜访日程</h2><span class="small">北京时间 · 按计划日筛选，状态截至当前</span></div><div class="card-body sfa-filters"><div class="form-field"><label for="sfa-date">计划日期</label><input class="input" id="sfa-date" type="date" value="'+escAttr(d.date)+'" '+(!local?'disabled':'')+'></div><div class="form-field"><label for="sfa-rep">销售人员</label><select class="input" id="sfa-rep"><option value="all">全部人员</option>'+d.people.filter(p=>p.role==='rep').map(p=>'<option value="'+esc(p.id)+'">'+esc(p.name)+' · '+esc(p.region)+'</option>').join('')+'</select></div><div class="form-field"><label for="sfa-filter">状态</label><select class="input" id="sfa-filter"><option value="all">全部状态</option>'+Object.entries(SFA_LABEL).map(([k,v])=>'<option value="'+k+'">'+v+'</option>').join('')+'</select></div>'+(local?'<div class="form-field"><label for="sfa-identity">操作身份（模拟）</label><select class="input" id="sfa-identity">'+d.people.map(p=>'<option value="'+p.id+'">'+esc(p.name)+' · '+(p.role==='manager'?'主管':'销售')+'</option>').join('')+'</select></div>':'')+'</div>'
 +(rows.length?'<div class="table-wrap"><table class="list-table sfa-table"><thead><tr><th>时间 / 门店</th><th>销售人员</th><th>拜访目标</th><th>状态</th><th>关联证据</th><th>操作</th></tr></thead><tbody>'+rows.map(v=>{const overdue=v.status==='planned'&&Date.parse(d.as_of)>+sfaScheduled(v)+900000;return '<tr><td><div class="sfa-route-time">'+esc(v.planned_time)+(overdue?'<span class="pill orange">超时</span>':'')+'</div><b>'+esc(v.store_name)+'</b></td><td>'+esc(v.rep_name)+'<br><small>'+esc(v.region)+'</small></td><td class="visit-objective">'+esc(v.objective)+'</td><td>'+sfaPill(v.status)+'</td><td>'+(v.evidence?'<span class="sfa-evidence-num">'+pct(v.evidence.metrics.compliance)+'</span><br><small>'+[...v.evidence.tasks,...(v.historical_tasks||[])].filter(t=>t.status!=='已完成').length+' 条待办</small>':v.checkin_at?'<small>签到 '+esc(sfaTime(v.checkin_at))+'</small>':'<small>尚未执行</small>')+'</td><td><button class="btn" data-visit="'+escAttr(v.id)+'">详情'+(local?' / 执行':'')+'</button></td></tr>'}).join('')+'</tbody></table></div>':'<div class="card-body">'+empty('当前范围无拜访','切换筛选，或在本地实操中由模拟主管创建计划。')+'</div>')+'</section>'
 +'<div class="sfa-bottom section-space"><section class="card"><div class="card-head"><h2>销售执行分析</h2><span class="small">不作个人绩效考核</span></div><div class="card-body">'+d.by_rep.map(r=>'<div class="sfa-person"><div><b>'+esc(r.name)+'</b><small> '+esc(r.region)+'</small></div><div class="sfa-person-line"><span>签到 '+r.checked_in+'/'+r.planned+'</span><span>验收 '+r.approved+'/'+r.planned+'</span></div><div class="sfa-meter"><div style="width:'+(r.visit_rate||0)+'%"></div></div><div class="sfa-person-line"><small>准时率 '+sfaPct(r.on_time_rate)+'</small><small>待整改 '+r.open_tasks+'</small></div></div>').join('')+'<p class="small">准时：不晚于计划到店时间 15 分钟；按已签到数为分母。平均时间为签到到首次离店提交，排除未提交。</p></div></section>'
 +'<section class="card"><div class="card-head"><h2>排访建议</h2><span class="pill">只读规则</span></div><div class="card-body">'+(d.recommendations.length?d.recommendations.slice(0,5).map(r=>'<div class="sfa-recommend"><div><b>'+esc(r.store_name)+'</b><p class="small">'+esc(r.reason)+'</p><small>高优未完成 '+r.high_tasks+' · 正面空位 '+r.gaps+' · 错位/未知 '+(r.misplaced+r.unknown)+'</small></div><div><strong>'+r.score+' 分</strong>'+(canPlan?'<button class="btn" data-plan-store="'+escAttr(r.store_id)+'">安排</button>':'')+'</div></div>').join(''):'<p class="small">全部门店已安排计划。</p>')+'<p class="small">规则得分 = 3×高优未完成 + 未完成任务 + 2×确认空位 + 错位 + 未知；无确认巡检加2。仅辅助排访，不自动派单。</p></div></section></div>'
 +'<p class="description section-space">'+esc(d.warning)+'</p>';
 bind('sfa-demo',()=>{sfaScope='demo';sfaDate='2026-12-30';sfaStatusFilter='all';sfaRepFilter='all';sfaReload()});bind('sfa-local',()=>{sfaScope='local';sfaDate=sfaChinaDate();sfaStatusFilter='all';sfaRepFilter='all';sfaReload()});
 $('#sfa-rep').value=sfaRepFilter;$('#sfa-filter').value=sfaStatusFilter;$('#sfa-rep').onchange=()=>{sfaRepFilter=$('#sfa-rep').value;renderSfa()};$('#sfa-filter').onchange=()=>{sfaStatusFilter=$('#sfa-filter').value;renderSfa()};
 if(local){$('#sfa-date').onchange=()=>{if($('#sfa-date').value){sfaDate=$('#sfa-date').value;sfaReload()}};$('#sfa-identity').value=sfaIdentity;$('#sfa-identity').onchange=()=>{sfaIdentity=$('#sfa-identity').value;sfaRepFilter=sfaCurrentPerson()?.role==='rep'?sfaIdentity:'all';renderSfa()}}
 bind('sfa-create',()=>openSfaCreate());bind('sfa-export',()=>exportSfa(d));$$('[data-plan-store]').forEach(b=>b.onclick=()=>openSfaCreate(b.dataset.planStore));$$('[data-visit]').forEach(b=>b.onclick=()=>openSfaDetail(b.dataset.visit));
}
function exportSfa(d){
 const quote=v=>{let s=String(v??'');if(/^[=+\-@\t\r]/.test(s))s="'"+s;return '"'+s.replaceAll('"','""')+'"'};
 const rows=[['数据范围','计划日','计划到店','门店','执行人员','片区','拜访目标','状态','手工签到时间','首次离店提交','主管验收时间','巡检编号','巡检来源','关联未完成任务','备注','后续安排'],...d.visits.map(v=>[d.scope==='demo'?'原创模拟':'本地记录（可能含模拟）',v.date,v.planned_time,v.store_name,v.rep_name,v.region,v.objective,SFA_LABEL[v.status],v.checkin_at,v.checkout_at,v.reviewed_at,v.audit_id,v.evidence?.source,v.evidence?[...v.evidence.tasks,...(v.historical_tasks||[])].filter(t=>t.status!=='已完成').length:0,v.execution?.note,v.execution?.followup])];
 let url=URL.createObjectURL(new Blob(['\ufeff'+rows.map(r=>r.map(quote).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'})),a=document.createElement('a');a.href=url;a.download='StoreLens_拜访日清单_'+d.date+'.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function openSfaCreate(preferred){
 const person=sfaCurrentPerson();if(sfaData.scope!=='local'||person?.role!=='manager')return;
 const reps=sfaData.people.filter(p=>p.role==='rep'&&p.region===person.region),stores=sfaData.stores.filter(s=>!sfaData.visits.some(v=>v.store_id===s.id&&v.status!=='cancelled'));
 if(!stores.length){toast('该日期暂无可安排门店，请调整日期或新增门店方案',true);return}
 openDialog('新建拜访计划','<form id="sfa-create-form"><div class="two-col"><div class="form-field"><label>计划日期（北京时间）</label><input name="date" type="date" class="input" min="'+sfaChinaDate()+'" value="'+esc(sfaData.date)+'" required></div><div class="form-field"><label>预计到店</label><input name="planned_time" type="time" class="input" value="10:00" required></div></div><div class="form-field"><label>负责销售</label><select name="rep_id" class="input">'+reps.map(r=>'<option value="'+r.id+'">'+esc(r.name)+'</option>').join('')+'</select></div><div class="form-field"><label>门店</label><select name="store_id" class="input">'+stores.map(s=>'<option value="'+esc(s.id)+'" '+(s.id===preferred?'selected':'')+'>'+esc(s.name)+'</option>').join('')+'</select></div><div class="form-field"><label>拜访目标</label><textarea name="objective" class="input" rows="3" required minlength="2" maxlength="200" placeholder="例如：标准陈列核对及补货问题沟通"></textarea></div><p class="small">同一门店同日仅一个未取消计划；经理身份仅作本地流程模拟。</p></form>',btn('cancel-modal','取消')+btn('sfa-save','安排拜访','primary'));
 bind('sfa-save',()=>{let f=$('#sfa-create-form');if(!f.reportValidity())return;run(async()=>{let v=await api('/api/sfa/visits','POST',{...Object.fromEntries(new FormData(f)),actor_id:sfaIdentity});sfaDate=v.date;closeDialog();sfaReload();toast('拜访计划已创建，切换销售身份执行')})});
}
function openSfaDetail(id){
 const d=sfaData,v=d.visits.find(x=>x.id===id),p=sfaCurrentPerson();if(!v)return;const local=d.scope==='local',owner=local&&p?.role==='rep'&&p.id===v.rep_id,mgr=local&&p?.role==='manager'&&p.region===v.region,e=v.evidence;
 let stage=[['planned','计划'],['in_progress','签到'],['submitted','提交'],['approved','验收']];let active=v.status==='returned'?2:stage.findIndex(([k])=>k===v.status);
 let actions='';
 if(owner&&v.status==='planned')actions+=btn('visit-checkin','手工到店签到','primary');
 if(owner&&['in_progress','returned'].includes(v.status))actions+=btn('visit-audit','新建巡检')+(v.status==='in_progress'&&['demo-sh-01','demo-hz-01'].includes(v.store_id)?btn('visit-sample','用模拟样例巡检'):'')+btn('visit-submit','离店提交','primary',!v.eligible_audits.length);
 if(mgr&&v.status==='submitted')actions+=btn('visit-return','退回补充')+btn('visit-approve','验收通过','primary');
 if(mgr&&v.status==='planned')actions+=btn('visit-cancel','取消计划');
 const events=v.history.map(h=>'<div class="sfa-event"><span class="sfa-event-dot"></span><div><b>'+esc(SFA_EVENTS[h.action])+'</b><small> · '+esc(h.actor_name)+' · '+esc(sfaTime(h.at))+'</small>'+(h.details.reason?'<p>'+esc(h.details.reason)+'</p>':h.action==='submit'?'<p>关联巡检：'+esc(h.details.audit_id)+'</p>':h.action==='checkin'?'<p>手工声明 · 未验证 GPS</p>':'')+'</div></div>').join('');
 openDialog(v.store_name,'<div class="sfa-detail-top">'+sfaPill(v.status)+'<span class="small">'+esc(v.rep_name)+' · '+esc(v.region)+' · '+esc(v.date)+' '+esc(v.planned_time)+'</span></div><div class="sfa-stages">'+stage.map(([k,label],i)=>'<div class="'+(active>=i?'done':'')+'">'+esc(label)+'</div>').join('')+'</div><h3>拜访目标</h3><p class="sfa-note">'+esc(v.objective)+'</p>'
 +(e?'<div class="sfa-evidence-box"><h3>已确认巡检及执行证据</h3><p><b>'+pct(e.metrics.compliance)+'</b> 陈列合规率 · '+e.metrics.reviewed+'/'+e.metrics.total+' 格复核 · '+e.metrics.confirmed_gaps+' 确认空位 · '+e.metrics.misplaced+' 错位 · '+e.metrics.unknown+' 未知</p><small>'+esc(e.source)+' · '+esc(e.id)+'</small><div class="sfa-tasklist">'+e.tasks.map(t=>'<div><span>'+esc(t.title)+' · '+esc(t.slot_id)+'</span><span class="pill '+(t.status==='已完成'?'green':'orange')+'">'+esc(t.status)+'</span></div>').join('')+'</div>'+(local?btn('visit-open-audit','查看巡检记录'):'')+'<p class="small">验收不会自动关闭上述整改任务。</p></div>':'<div class="sfa-evidence-box"><h3>执行证据</h3><p class="small">'+(v.checkin_at?'本次签到后需核对并确认同门店巡检；当前 '+v.eligible_audits.length+' 条可关联。':'尚无巡检证据。')+'</p></div>')
 +(v.historical_tasks?.length?'<div class="sfa-evidence-box"><h3>更换巡检前的关联整改</h3><p class="small">退回补充时更换证据不会取消先前任务。</p><div class="sfa-tasklist">'+v.historical_tasks.map(t=>'<div><span>'+esc(t.title)+' · '+esc(t.slot_id)+' · '+esc(t.audit_id)+'</span><span class="pill">'+esc(t.status)+'</span></div>').join('')+'</div></div>':'')+(v.execution?'<div class="sfa-evidence-box"><h3>门店沟通与跟进</h3><p>活动状态：'+esc(SFA_PROMO[v.execution.promotion])+'（人员自报）</p><p>'+esc(v.execution.note)+'</p><p class="small">后续安排：'+esc(v.execution.followup||'无')+'</p></div>':'')+
 '<h3 class="section-space">拜访操作记录</h3><div class="sfa-events">'+events+'</div><p class="small">'+(local?'当前模拟身份：'+esc(p?.name||'未选'):'只读模拟验收场景；不写入本地数据。')+'</p>',btn('cancel-modal','关闭')+actions,true);
 bind('visit-checkin',()=>openSfaAction(v,'checkin'));bind('visit-submit',()=>openSfaAction(v,'submit'));bind('visit-approve',()=>openSfaAction(v,'approve'));bind('visit-return',()=>openSfaAction(v,'return'));bind('visit-cancel',()=>openSfaAction(v,'cancel'));
 bind('visit-audit',()=>{sfaActiveVisit=v.id;closeDialog();openUpload(v.store_id)});bind('visit-sample',()=>{sfaActiveVisit=v.id;startSample(v.store_id==='demo-sh-01'?'photo':'calibration')});bind('visit-open-audit',()=>{sfaActiveVisit=v.id;closeDialog();openAudit(e.id)});
}
function openSfaAction(v,action){
 const title=SFA_EVENTS[action],ex=v.execution;
 let form='';
 if(action==='checkin')form='<p>门店：'+esc(v.store_name)+'</p><label class="checkline"><input name="attested" type="checkbox" required> 我确认当前到店，进行手工签到（不采集 GPS，无法证明物理位置）。</label>';
 else if(action==='submit')form='<div class="form-field"><label>选择本次已确认巡检</label><select class="input" name="audit_id" required>'+v.eligible_audits.map(a=>'<option value="'+escAttr(a.id)+'" '+(a.id===v.audit_id?'selected':'')+'>'+esc(a.id)+' · '+pct(a.compliance)+' · '+esc(sfaTime(a.created_at))+'</option>').join('')+'</select><small>仅显示签到后创建、同门店、已确认且未被其他拜访使用的巡检。</small></div><label class="checkline"><input name="communicated" type="checkbox" required '+(ex?.communicated?'checked':'')+'> 已记录本次门店沟通</label><div class="form-field"><label>促销现场观察（自报）</label><select name="promotion" class="input" required>'+Object.entries(SFA_PROMO).map(([k,label])=>'<option value="'+k+'" '+(k===ex?.promotion?'selected':'')+'>'+label+'</option>').join('')+'</select></div><div class="form-field"><label>执行与沟通记录（至少5字）</label><textarea name="note" class="input" rows="3" minlength="5" maxlength="500" required>'+esc(ex?.note||'')+'</textarea></div><div class="form-field"><label>后续处理安排（有异常或待核查时必填）</label><textarea name="followup" class="input" rows="3" maxlength="500">'+esc(ex?.followup||'')+'</textarea></div><p class="small">提交只结束当次现场执行，不会关闭整改任务或修改库存。</p>';
 else form='<p>'+esc(action==='approve'?'确认验收记录完整；验收不是物理到店认证，也不会关闭整改任务。':action==='return'?'说明需补充的证据或情况，销售可再次提交。':'仅取消未签到的拜访计划。')+'</p><div class="form-field"><label>'+ (action==='approve'?'验收说明（选填）':'原因（至少5字）')+'</label><textarea name="reason" class="input" rows="3" maxlength="500" '+(action==='approve'?'':'required minlength="5"')+'></textarea></div>';
 openDialog(title+' · '+v.store_name,'<form id="sfa-action-form">'+form+'</form>',btn('cancel-modal','取消')+btn('sfa-confirm-action',title,'primary'));
 bind('sfa-confirm-action',()=>{let f=$('#sfa-action-form');if(!f.reportValidity())return;let obj=Object.fromEntries(new FormData(f));if(action==='checkin')obj.attested=!!obj.attested;if(action==='submit')obj.communicated=!!obj.communicated;run(async()=>{await api('/api/sfa/visits/'+encodeURIComponent(v.id)+'/actions','POST',{...obj,action,actor_id:sfaIdentity,revision:v.revision});closeDialog();sfaReload();toast(title+'成功')})});
}

// V1.7 DMS: matching sequential browser-local engine; identities are only workflow simulations.
const DMS_STATUS={pending:'待确认',confirmed:'已预留',shipped:'已出库',delivered:'已签收',cancelled:'已取消'};
const DMS_MOVE={receipt:'收货入库',adjust:'盘点调整',reserve:'订单预留',release:'取消释放',ship:'订单出库'};
const DMS_EVENT={create:'提出订货',confirm:'确认 / 预留',ship:'发货出库',deliver:'门店签收',cancel:'取消订单'};
const DMS_OPEN=['pending','confirmed','shipped'],DMS_OPS='dms-ops',dmsWarehouse=id=>'warehouse:'+id,dmsReceiver=id=>'store:'+id;
const dmsEmpty=()=>({distributors:[],assignments:[],orders:[],ledger:[]});
const dmsKey=(id,sku)=>JSON.stringify([id,sku]),dmsSeq=rows=>Math.max(0,...rows.map(x=>x.seq))+1,dmsRef=x=>sfaText(x,80,2);
function dmsFind(rows,id,label){let x=rows.find(x=>x.id===id);if(!x)throw Error(label+'不存在');return x}
function dmsNum(v,lo,hi){if(!Number.isSafeInteger(v)||v<lo||v>hi)throw Error('数量/金额必须为 '+lo+'–'+hi+' 的整数');return v}
function dmsCurrent(s){let out=new Map();[...s.assignments].sort((a,b)=>a.seq-b.seq).forEach(x=>out.set(x.store_id,x));return out}
function dmsBalances(s){
 let out=new Map();for(const l of [...s.ledger].sort((a,b)=>a.seq-b.seq)){let k=dmsKey(l.distributor_id,l.sku),b=out.get(k)||{on_hand:0,reserved:0};b.on_hand+=l.delta_on_hand;b.reserved+=l.delta_reserved;if(!(0<=b.reserved&&b.reserved<=b.on_hand&&b.on_hand<=1e9))throw Error('库存流水不满足约束');out.set(k,b)}return out;
}
function dmsBalance(s,did,sku){let b=dmsBalances(s).get(dmsKey(did,sku))||{on_hand:0,reserved:0};return {...b,available:b.on_hand-b.reserved}}
function dmsMovement(s,did,sku,kind,physical,reserved,actor,reference,note,at,idgen,order_id=null){
 let before=dmsBalance(s,did,sku),after={on_hand:before.on_hand+physical,reserved:before.reserved+reserved};after.available=after.on_hand-after.reserved;
 if(!(0<=after.reserved&&after.reserved<=after.on_hand&&after.on_hand<=1e9))throw Error('可用库存不足或调整会侵占已预留库存');
 let l={id:idgen('move'),seq:dmsSeq(s.ledger),distributor_id:did,sku,kind,delta_on_hand:physical,delta_reserved:reserved,before,after,actor_id:actor,reference,note,order_id,at:at.toISOString()};s.ledger.push(l);return l;
}
function dmsLog(o,action,actor,at,note,reference=null){o.revision++;o.history.push({action,actor_id:actor,at:at.toISOString(),note,reference})}
function dmsCommand(previous,op,p,stores,products,at=new Date(),idgen=prefix=>prefix+'-'+randomId()){
 let s=clone(previous),actor=p.actor_id,pm=new Map(products.map(x=>[x.sku,x])),result;
 if(op==='distributor'){
  if(actor!==DMS_OPS)throw Error('仅渠道运营模拟身份可建档');
  let code=sfaText(p.code,24,2).toUpperCase(),name=sfaText(p.name,100,2),region=sfaText(p.region,100,2);
  if(!/^[A-Z0-9_-]+$/.test(code))throw Error('经销商编码仅允许字母数字及 -_');
  if(s.distributors.some(x=>x.code===code))throw Error('经销商编码已存在');
  result={id:idgen('dist'),code,name,region,note:sfaText(p.note??'',500),created_at:at.toISOString(),actor_id:actor,origin:'local'};s.distributors.push(result);
 }else if(op==='assignment'){
  if(actor!==DMS_OPS)throw Error('仅渠道运营模拟身份可维护门店归属');
  let d=dmsFind(s.distributors,p.distributor_id,'经销商'),store=dmsFind(stores,p.store_id,'门店'),old=dmsCurrent(s).get(store.id);
  if(old&&Date.parse(old.assigned_at)>+at)throw Error('归属生效时间不能倒退');
  if(old?.distributor_id===d.id)throw Error('门店已经属于该经销商');
  if(s.orders.some(o=>o.store_id===store.id&&DMS_OPEN.includes(o.status)))throw Error('门店仍有未结束订单，先完成或取消后再变更归属');
  result={id:idgen('assign'),seq:dmsSeq(s.assignments),store_id:store.id,store_name:store.name,distributor_id:d.id,previous_distributor_id:old?.distributor_id||null,reason:sfaText(p.reason,500,5),assigned_at:at.toISOString(),actor_id:actor};s.assignments.push(result);
 }else if(op==='stock'){
  let d=dmsFind(s.distributors,p.distributor_id,'经销商');if(actor!==dmsWarehouse(d.id))throw Error('仅对应经销商仓管模拟身份可登记库存');if(!pm.has(p.sku))throw Error('SKU 不在目录');
  if(!['receipt','adjust'].includes(p.kind))throw Error('未知库存流水类型');
  let qty=dmsNum(p.quantity,p.kind==='receipt'?1:-1000000,1000000),reference=dmsRef(p.reference),note=sfaText(p.note,500,5);if(qty===0)throw Error('调整数量不能为零');
  if(s.ledger.some(l=>l.distributor_id===d.id&&['receipt','adjust'].includes(l.kind)&&l.reference.toLowerCase()===reference.toLowerCase()))throw Error('库存业务单号已登记');
  result=dmsMovement(s,d.id,p.sku,p.kind,qty,0,actor,reference,note,at,idgen);
 }else if(op==='order'){
  let store=dmsFind(stores,p.store_id,'门店');if(actor!==dmsReceiver(store.id))throw Error('仅对应门店收货模拟身份可提出订货申请');
  let a=dmsCurrent(s).get(store.id);if(!a)throw Error('门店需先绑定经销商');
  let d=dmsFind(s.distributors,a.distributor_id,'经销商'),reference=dmsRef(p.reference),due=sfaValidDay(p.due_date);
  if(s.orders.some(o=>o.distributor_id===d.id&&o.reference.toLowerCase()===reference.toLowerCase()))throw Error('订货申请单号已存在');
  if(due<sfaChinaDate(at)||due>sfaChinaDate(new Date(+at+90*86400000)))throw Error('期望送达日须在今天至未来 90 天');
  if(!Array.isArray(p.lines)||p.lines.length<1||p.lines.length>20)throw Error('订单须包含 1–20 行商品');
  let seen=new Set(),lines=p.lines.map(l=>{if(!l||typeof l!=='object'||!pm.has(l.sku)||seen.has(l.sku))throw Error('SKU 不存在或重复');seen.add(l.sku);let quantity=dmsNum(l.quantity,1,1000000),unit_price_cents=dmsNum(l.unit_price_cents,0,10000000);return {sku:l.sku,name:pm.get(l.sku).name,quantity,unit_price_cents,amount_cents:quantity*unit_price_cents}});
  let amount=lines.reduce((a,l)=>a+l.amount_cents,0);if(amount>1e12||s.orders.reduce((a,o)=>a+o.amount_cents,0)+amount>9e15)throw Error('超过本地产品金额安全计算上限');
  result={id:idgen('order'),reference,distributor_id:d.id,distributor_name:d.name,store_id:store.id,store_name:store.name,assignment_id:a.id,due_date:due,lines,quantity:lines.reduce((a,l)=>a+l.quantity,0),amount_cents:amount,status:'pending',revision:0,created_at:at.toISOString(),confirmed_at:null,shipped_at:null,delivered_at:null,history:[],origin:'local'};
  dmsLog(result,'create',actor,at,sfaText(p.note??'',500),reference);s.orders.push(result);
 }else if(op==='action'){
  result=dmsFind(s.orders,p.order_id,'订单');let action=p.action,did=result.distributor_id,sid=result.store_id,st=result.status;
  if(!Number.isInteger(p.revision)||p.revision!==result.revision)throw Error('订单已变化，请刷新');if(!['confirm','ship','deliver','cancel'].includes(action))throw Error('未知订单操作');
  if(Date.parse(result.history.at(-1).at)>+at)throw Error('操作时间早于上次事件');
  if(['confirm','ship'].includes(action)&&actor!==dmsWarehouse(did))throw Error('仅本订单经销商仓管可确认或出库');
  if(action==='deliver'&&actor!==dmsReceiver(sid))throw Error('仅本订单门店收货身份可签收');
  if(action==='cancel'&&![dmsWarehouse(did),dmsReceiver(sid),DMS_OPS].includes(actor))throw Error('身份不匹配');
  let note=sfaText(p.note??'',500,['ship','deliver','cancel'].includes(action)?5:0),reference=['ship','deliver'].includes(action)?dmsRef(p.reference):result.reference;
  if(action==='confirm'){
   if(st!=='pending')throw Error('仅待确认订单可预留');
   if(result.lines.some(l=>dmsBalance(s,did,l.sku).available<l.quantity))throw Error('经销商账面可用库存不足，未预留任何商品');
   for(const l of result.lines)dmsMovement(s,did,l.sku,'reserve',0,l.quantity,actor,reference,note,at,idgen,result.id);
   result.status='confirmed';result.confirmed_at=at.toISOString();
  }else if(action==='ship'){
   if(st!=='confirmed')throw Error('仅已预留订单可出库');
   if(s.orders.some(o=>o.distributor_id===did&&o.id!==result.id&&o.history.some(h=>h.action==='ship'&&h.reference.toLowerCase()===reference.toLowerCase())))throw Error('出库凭证号已使用');
   for(const l of result.lines)dmsMovement(s,did,l.sku,'ship',-l.quantity,-l.quantity,actor,reference,note,at,idgen,result.id);
   result.status='shipped';result.shipped_at=at.toISOString();
  }else if(action==='deliver'){
   if(st!=='shipped')throw Error('仅已出库订单可签收');
   if(s.orders.some(o=>o.store_id===sid&&o.id!==result.id&&o.history.some(h=>h.action==='deliver'&&h.reference.toLowerCase()===reference.toLowerCase())))throw Error('签收凭证号已使用');
   result.status='delivered';result.delivered_at=at.toISOString();
  }else{
   if(!['pending','confirmed'].includes(st))throw Error('出库后不能直接取消，退货流程不在本版范围');
   if(st==='confirmed')for(const l of result.lines)dmsMovement(s,did,l.sku,'release',0,-l.quantity,actor,reference,note,at,idgen,result.id);
   result.status='cancelled';
  }
  dmsLog(result,action,actor,at,note,reference);
 }else throw Error('未知 DMS 操作');
 return [s,clone(result)];
}
function dmsReconcile(s){
 let bm=new Map(),issues=[],seen=new Set(),expected=new Map(),eq=(a,b)=>a.on_hand===b.on_hand&&a.reserved===b.reserved&&a.available===b.available;
 for(const l of [...s.ledger].sort((a,b)=>a.seq-b.seq)){let k=dmsKey(l.distributor_id,l.sku),b=bm.get(k)||{on_hand:0,reserved:0,available:0};if(seen.has(l.seq)||!eq(l.before,b))issues.push(l.id+':流水前值或序号不一致');seen.add(l.seq);b.on_hand+=l.delta_on_hand;b.reserved+=l.delta_reserved;b.available=b.on_hand-b.reserved;if(!eq(l.after,b)||!(0<=b.reserved&&b.reserved<=b.on_hand&&b.on_hand<=1e9))issues.push(l.id+':流水后值不一致');bm.set(k,b)}
 for(const o of s.orders.filter(o=>o.status==='confirmed'))for(const l of o.lines){let k=dmsKey(o.distributor_id,l.sku);expected.set(k,(expected.get(k)||0)+l.quantity)}
 for(const k of new Set([...bm.keys(),...expected.keys()]))if((bm.get(k)?.reserved||0)!==(expected.get(k)||0))issues.push(k+':预留与待出库订单不一致');
 return {ok:!issues.length,movements_checked:s.ledger.length,balance_lines:bm.size,issues};
}
function dmsMetrics(orders,inventory,stores){
 let live=orders.filter(o=>o.status!=='cancelled'),back=live.filter(o=>DMS_OPEN.includes(o.status)),num=s=>orders.filter(o=>o.status===s).length,sum=(xs,k)=>xs.reduce((a,x)=>a+x[k],0);
 return {assigned_stores:stores.length,orders:orders.length,non_cancelled_orders:live.length,pending:num('pending'),confirmed:num('confirmed'),shipped:num('shipped'),delivered:num('delivered'),cancelled:num('cancelled'),open_orders:back.length,overdue_orders:back.filter(o=>o.overdue).length,shortage_orders:back.filter(o=>o.shortages.length).length,order_amount_cents:sum(live,'amount_cents'),delivered_amount_cents:sum(live.filter(o=>o.status==='delivered'),'amount_cents'),delivery_rate:live.length?Math.round(num('delivered')/live.length*1000)/10:null,on_hand:sum(inventory,'on_hand'),reserved:sum(inventory,'reserved'),available:sum(inventory,'available'),low_inventory_lines:inventory.filter(i=>i.available<=20).length,confirmed_stores:stores.filter(x=>x.confirmed_audit).length,open_shelf_tasks:stores.reduce((a,x)=>a+x.open_tasks.length,0),visits:sum(stores,'visits'),approved_visits:sum(stores,'approved_visits')};
}
function dmsProject(s,stores,products,audits,tasks,visits,at=new Date()){
 let as=dmsCurrent(s),bm=dmsBalances(s),pm=new Map(products.map(p=>[p.sku,p])),dm=new Map(s.distributors.map(d=>[d.id,d]));
 let rows=[...stores].sort((a,b)=>a.name.localeCompare(b.name)).map(store=>{
  const a=as.get(store.id),dealer=a?dm.get(a.distributor_id):null,start=a?Date.parse(a.assigned_at):Infinity;
  let eligible=audits.filter(x=>x.store.id===store.id&&x.status==='已确认'&&x.finalized_at&&Date.parse(x.created_at)>=start&&Date.parse(x.created_at)<=+at&&Date.parse(x.finalized_at)<=+at),ids=new Set(eligible.map(a=>a.id)),open_tasks=tasks.filter(t=>ids.has(t.audit_id)&&t.status!=='已完成').map(t=>Object.fromEntries(['id','audit_id','priority','title','status'].map(k=>[k,t[k]]))),av=visits.filter(v=>v.store_id===store.id&&v.status!=='cancelled'&&Date.parse(v.created_at)>=start&&Date.parse(v.created_at)<=+at),latest=eligible.sort((a,b)=>Date.parse(b.finalized_at)-Date.parse(a.finalized_at))[0];
  return {store_id:store.id,store_name:store.name,assignment:a||null,distributor_name:dealer?.name||null,confirmed_audit:latest?{id:latest.id,source:latest.source,metrics:latest.metrics,at:latest.finalized_at}:null,open_tasks,visits:av.length,approved_visits:av.filter(v=>v.status==='approved').length,visit_ids:av.map(v=>v.id)};
 });
 let inventory=[...bm.entries()].map(([k,b])=>{const [id,sku]=JSON.parse(k);return {distributor_id:id,distributor_name:dm.get(id).name,sku,name:pm.get(sku)?.name||sku,...b,available:b.on_hand-b.reserved}}).sort((a,b)=>a.distributor_id.localeCompare(b.distributor_id)||a.sku.localeCompare(b.sku));
 let orders=[...s.orders].sort((a,b)=>Date.parse(b.created_at)-Date.parse(a.created_at)).map(o=>({...clone(o),shortages:o.status==='pending'?o.lines.flatMap(l=>{const k=dmsKey(o.distributor_id,l.sku),b=bm.get(k)||{on_hand:0,reserved:0},available=b.on_hand-b.reserved;return available<l.quantity?[{sku:l.sku,requested:l.quantity,available,missing:l.quantity-available,ledger_exists:bm.has(k)}]:[]}):[],overdue:DMS_OPEN.includes(o.status)&&o.due_date<sfaChinaDate(at)}));
 let assigned=rows.filter(x=>x.assignment),dealers=s.distributors.map(d=>({...d,metrics:dmsMetrics(orders.filter(o=>o.distributor_id===d.id),inventory.filter(i=>i.distributor_id===d.id),assigned.filter(x=>x.assignment.distributor_id===d.id))}));
 return {scope:'local',as_of:at.toISOString(),distributors:dealers,stores:rows,assignments:[...s.assignments].sort((a,b)=>b.seq-a.seq),inventory,orders,ledger:[...s.ledger].sort((a,b)=>b.seq-a.seq),products:products.map(p=>({sku:p.sku,name:p.name})),summary:{distributors:dealers.length,unassigned_stores:rows.length-assigned.length,...dmsMetrics(orders,inventory,assigned)},reconciliation:dmsReconcile(s),warning:'经销商库存由手工业务流水计算，不代表实际物理库存或门店库存；订单金额是申请价×件数，不是收入、GMV或回款。订单签收为人员自报。门店证据仅按当前归属生效后确认的巡检与拜访汇总，订单按历史归属保留。'};
}
function offlineDms(path,method,obj,d){
 let s=d.dms||(d.dms=dmsEmpty());
 if(path.split('?')[0]==='/api/dms'&&method==='GET'){let m=path.match(/[?&]scope=([^&]+)/),scope=m?decodeURIComponent(m[1]):'demo';if(scope==='demo')return clone(window.STORELENS_OFFLINE.dms);if(scope!=='local')throw Error('无效范围');return clone(dmsProject(s,d.stores,d.catalog,d.full,d.tasks,d.visits||[]))}
 if(method!=='POST')throw Error('无效 DMS 接口');let op={'/api/dms/distributors':'distributor','/api/dms/assignments':'assignment','/api/dms/stock':'stock','/api/dms/orders':'order'}[path],m=path.match(/^\/api\/dms\/orders\/([^/]+)\/actions$/);
 if(m){op='action';obj={...obj,order_id:decodeURIComponent(m[1])}}if(!op)throw Error('无效 DMS 接口');
 let [next,result]=dmsCommand(s,op,obj,d.stores,d.catalog);if(!dmsReconcile(next).ok)throw Error('账本对账失败，未提交任何修改');d.dms=next;saveLocal();return clone(result);
}

// DMS product console
let dmsData=null,dmsScope='demo',dmsTab='overview',dmsActor=DMS_OPS,dmsDealer='all',dmsOrderFilter='all',dmsStoreFilter='all';
const dmsAmt=c=>'¥ '+(c/100).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2});
const dmsPill=s=>'<span class="pill '+(s==='delivered'?'green':s==='confirmed'?'blue':s==='shipped'?'orange':s==='cancelled'?'':'')+'">'+esc(DMS_STATUS[s]||s)+'</span>';
const dmsN=x=>Number(x).toLocaleString('zh-CN');
const dmsRate=x=>x===null?'—':Number(x).toFixed(1)+'%';
function dmsActorLabel(id,d=dmsData){if(id===DMS_OPS)return '渠道运营（模拟）';if(id.startsWith('warehouse:'))return '仓管 · '+(d.distributors.find(x=>dmsWarehouse(x.id)===id)?.name||id);if(id.startsWith('store:'))return '收货 · '+(d.stores.find(x=>dmsReceiver(x.store_id)===id)?.store_name||id);return id}
function dmsReload(){dmsData=null;renderDms()}
function dmsGo(tab,deal='all'){dmsTab=tab;dmsDealer=deal;renderDms()}
function dmsVisible(row,idKey='distributor_id'){return dmsDealer==='all'||row[idKey]===dmsDealer}
function renderDms(){
 let page=$('#page');if(!dmsData){let scope=dmsScope;page.innerHTML=pageHead('经销商与渠道管理','正在读取渠道主档、订单与库存流水…');api('/api/dms?scope='+scope).then(d=>{if(view==='dms'&&scope===dmsScope){dmsData=d;renderDms()}}).catch(e=>{if(view==='dms'){$('#page').innerHTML=pageHead('经销商与渠道管理',e.message,btn('dms-retry','重试'));bind('dms-retry',dmsReload)}});return}
 const d=dmsData,m=d.summary,local=d.scope==='local',ops=local&&dmsActor===DMS_OPS,wh=local&&d.distributors.find(x=>dmsWarehouse(x.id)===dmsActor),receiver=local&&d.stores.find(x=>x.assignment&&dmsReceiver(x.store_id)===dmsActor);
 let acts=(ops?btn('dms-add-dist','＋ 新增经销商','primary')+btn('dms-assign','维护门店归属','',!d.distributors.length):'')+(wh?btn('dms-add-stock','＋ 登记库存','primary'):'')+(receiver?btn('dms-add-order','＋ 提出订货','primary'):'');
 let tabs=[['overview','渠道概览'],['orders','订货与履约'],['stock','库存台账'],['stores','终端归属']];
 page.innerHTML=pageHead('经销商与渠道管理','DMS · 渠道归属、订货履约与经销商库存一体化工作台。',acts)
 +'<div class="sfa-scope card"><div class="sfa-switch"><button id="dms-demo" class="btn '+(!local?'primary':'')+'">模拟经营场景</button><button id="dms-local" class="btn '+(local?'primary':'')+'">本地实操</button></div><div class="sfa-scope-info"><span class="pill '+(local?'green':'orange')+'">'+(local?'本地业务数据':'固定模拟数据 · 只读')+'</span><small>'+(local?'手工录入；不代表外部系统实时数据':'2026-12-30 13:00 · 两家虚构经销商')+'</small></div></div>'
 +(local?'<div class="card dms-identity"><div class="form-field"><label for="dms-actor">操作身份（模拟）</label><select class="input" id="dms-actor"><option value="dms-ops">渠道运营（模拟）</option>'+d.distributors.map(x=>'<option value="'+escAttr(dmsWarehouse(x.id))+'">仓管 · '+esc(x.name)+'</option>').join('')+d.stores.filter(x=>x.assignment).map(x=>'<option value="'+escAttr(dmsReceiver(x.store_id))+'">门店收货 · '+esc(x.store_name)+'</option>').join('')+'</select></div><p class="small">渠道运营建档与绑店 → 仓管入库 → 门店提出订货 → 仓管确认及出库 → 门店签收。身份仅用于本地流程模拟，非登录或权限系统。</p></div>':'')
 +'<div class="dms-tabs" role="navigation" aria-label="DMS 功能">'+tabs.map(([k,label])=>'<button class="dms-tab '+(dmsTab===k?'active':'')+'" data-dms-tab="'+k+'">'+label+'</button>').join('')+'</div>'
 +'<div id="dms-content"></div><p class="description section-space">'+esc(d.warning)+'</p>';
 bind('dms-demo',()=>{dmsScope='demo';dmsActor=DMS_OPS;dmsTab='overview';dmsDealer='all';dmsOrderFilter='all';dmsStoreFilter='all';dmsReload()});bind('dms-local',()=>{dmsScope='local';dmsActor=DMS_OPS;dmsTab='overview';dmsDealer='all';dmsOrderFilter='all';dmsStoreFilter='all';dmsReload()});
 if(local){$('#dms-actor').value=dmsActor;$('#dms-actor').onchange=()=>{dmsActor=$('#dms-actor').value;renderDms()}}
 $$('[data-dms-tab]').forEach(x=>x.onclick=()=>{dmsTab=x.dataset.dmsTab;renderDms()});
 bind('dms-add-dist',openDmsDistributor);bind('dms-assign',()=>openDmsAssignment());bind('dms-add-stock',()=>openDmsStock(wh));bind('dms-add-order',()=>openDmsOrder(receiver));
 if(dmsTab==='overview')renderDmsOverview(d);else if(dmsTab==='orders')renderDmsOrders(d);else if(dmsTab==='stock')renderDmsStock(d);else renderDmsStores(d);
}
function renderDmsOverview(d){
 const m=d.summary,stat=(l,v,s,alert=false)=>'<div class="card agent-stat dms-stat"><span>'+esc(l)+'</span><strong '+(alert?'style="color:var(--warn)"':'')+'>'+esc(v)+'</strong><small>'+esc(s)+'</small></div>';
 const risks=d.orders.filter(o=>o.shortages.length||o.overdue);
 $('#dms-content').innerHTML='<div class="dms-kpis">'+stat('渠道覆盖',m.assigned_stores+' 家门店',m.distributors+' 家经销商 · '+m.unassigned_stores+' 家待归属')+stat('履约进行中',m.open_orders+' 单',m.overdue_orders+' 单逾期 · '+m.shortage_orders+' 单账面不足',m.overdue_orders>0)+stat('经销商可用库存',dmsN(m.available)+' 件','账面 '+dmsN(m.on_hand)+' 件 · 已预留 '+dmsN(m.reserved)+' 件')+stat('订单签收率',dmsRate(m.delivery_rate),m.delivered+' / '+m.non_cancelled_orders+' 单（非取消）')+'</div>'
 +'<div class="dms-mini card"><div><small>非取消申请金额（非收入）</small><b>'+dmsAmt(m.order_amount_cents)+'</b></div><div><small>已签收订单申请金额</small><b>'+dmsAmt(m.delivered_amount_cents)+'</b></div><div><small>当前归属后已确认巡检门店</small><b>'+m.confirmed_stores+' 家</b></div><div><small>渠道门店待整改</small><b>'+m.open_shelf_tasks+' 条</b></div></div>'
 +'<div class="dms-overview section-space"><section class="card"><div class="card-head"><h2>经销商经营概览</h2><span class="small">全部历史订单 / 当前门店归属</span></div><div class="card-body dms-dealer-list">'+(d.distributors.length?d.distributors.map(x=>'<article class="dms-dealer"><div class="dms-dealer-title"><div class="dms-dealer-mark">'+esc(x.code.slice(0,2))+'</div><div><h3>'+esc(x.name)+'</h3><small>'+esc(x.code)+' · '+esc(x.region)+'</small></div></div><div class="dms-dealer-stats"><div><small>当前门店</small><b>'+x.metrics.assigned_stores+'</b></div><div><small>待履约</small><b>'+x.metrics.open_orders+'</b></div><div><small>可用库存</small><b>'+x.metrics.available+'</b></div><div><small>待整改</small><b>'+x.metrics.open_shelf_tasks+'</b></div></div><div class="dms-bar-label"><span>订单履约率</span><b>'+dmsRate(x.metrics.delivery_rate)+'</b></div><div class="sfa-meter"><div style="width:'+(x.metrics.delivery_rate||0)+'%"></div></div><div class="action-line"><button class="btn" data-dms-orders="'+escAttr(x.id)+'">查看订单</button><button class="btn" data-dms-stock="'+escAttr(x.id)+'">库存台账</button></div></article>').join(''):empty('尚无经销商','切换“本地实操”，用渠道运营模拟身份建档。'))+'</div></section>'
 +'<section class="card"><div class="card-head"><h2>履约风险</h2><span class="pill">'+risks.length+' 单</span></div><div class="card-body">'+(risks.length?risks.map(o=>'<button class="dms-risk" data-dms-order="'+escAttr(o.id)+'"><div><b>'+esc(o.reference)+'</b><small>'+esc(o.store_name)+' · '+esc(o.distributor_name)+'</small></div><div>'+ (o.overdue?'<span class="pill red">已逾期</span>':'')+(o.shortages.length?'<span class="pill orange">账面不足</span>':'')+'</div><p>'+ (o.shortages.length?o.shortages.map(l=>esc(l.sku)+' 需 '+l.requested+' · 可用 '+l.available+(l.ledger_exists?'':'（暂无流水）')).join('；'):'需跟踪出库与签收')+'</p></button>').join(''):'<p class="small">目前没有已识别的逾期或单笔库存不足订单。</p>')+'<p class="small section-space">缺口为逐单对比当前可用账面库存；多单竞争同一 SKU 时，确认环节仍需重新校验，不是补货预测。</p></div></section></div>'
 +'<section class="card section-space"><div class="card-head"><h2>数据口径与账本对账</h2><span class="pill '+(d.reconciliation.ok?'green':'red')+'">'+(d.reconciliation.ok?'账本对账通过':'异常')+'</span></div><div class="card-body"><div class="steps"><div class="step-card"><b>'+d.reconciliation.movements_checked+' 条流水</b><p>逐条检验前值、后值及非负库存约束。</p></div><div class="step-card"><b>'+d.reconciliation.balance_lines+' 个经销商/SKU</b><p>在库减预留等于可用；待出库已预留订单与流水预留匹配。</p></div><div class="step-card"><b>'+m.visits+' 次销售计划 / '+m.approved_visits+' 次验收</b><p>仅统计当前门店归属生效后的 SFA 记录。</p></div><div class="step-card"><b>照片与库存分离</b><p>货架空位只进入现场整改，不自动生成库存交易。</p></div></div>'+(d.reconciliation.issues.length?'<p class="small">'+esc(d.reconciliation.issues.join('；'))+'</p>':'')+'</div></section>';
 $$('[data-dms-orders]').forEach(x=>x.onclick=()=>dmsGo('orders',x.dataset.dmsOrders));$$('[data-dms-stock]').forEach(x=>x.onclick=()=>dmsGo('stock',x.dataset.dmsStock));$$('[data-dms-order]').forEach(x=>x.onclick=()=>openDmsOrderDetail(x.dataset.dmsOrder));
}
function dmsFilter(d){return '<div class="form-field"><label for="dms-dealer-filter">经销商</label><select class="input" id="dms-dealer-filter"><option value="all">全部经销商</option>'+d.distributors.map(x=>'<option value="'+escAttr(x.id)+'">'+esc(x.name)+'</option>').join('')+'</select></div>'}
function bindDmsFilter(){$('#dms-dealer-filter').value=dmsDealer;$('#dms-dealer-filter').onchange=()=>{dmsDealer=$('#dms-dealer-filter').value;renderDms()}}
function renderDmsOrders(d){
 const rows=d.orders.filter(o=>dmsVisible(o)&&(dmsOrderFilter==='all'||o.status===dmsOrderFilter||(dmsOrderFilter==='risk'&&(o.overdue||o.shortages.length))));
 $('#dms-content').innerHTML='<section class="card"><div class="card-head"><h2>订货申请及履约</h2>'+btn('dms-export-orders','导出清单')+'</div><div class="card-body sfa-filters">'+dmsFilter(d)+'<div class="form-field"><label for="dms-order-filter">状态</label><select class="input" id="dms-order-filter"><option value="all">全部状态</option><option value="risk">履约风险</option>'+Object.entries(DMS_STATUS).map(([k,v])=>'<option value="'+k+'">'+v+'</option>').join('')+'</select></div></div>'
 +(rows.length?'<div class="table-wrap"><table class="dms-table"><thead><tr><th>申请编号 / 门店</th><th>经销商（下单时）</th><th>商品 / 件数</th><th>申请金额</th><th>期望送达</th><th>状态</th><th>操作</th></tr></thead><tbody>'+rows.map(o=>'<tr><td><b>'+esc(o.reference)+'</b><br><small>'+esc(o.store_name)+'</small></td><td>'+esc(o.distributor_name)+'</td><td>'+o.lines.length+' SKU · '+o.quantity+' 件</td><td>'+dmsAmt(o.amount_cents)+'</td><td>'+esc(o.due_date)+(o.overdue?'<br><span class="pill red">逾期</span>':'')+'</td><td>'+dmsPill(o.status)+(o.shortages.length?'<br><small class="dms-alert">'+o.shortages.length+' 行账面不足</small>':'')+'</td><td><button class="btn" data-dms-order="'+escAttr(o.id)+'">详情</button></td></tr>').join('')+'</tbody></table></div>':'<div class="card-body">'+empty('当前无订货申请','本地实操中，已绑定门店的收货模拟身份可提出订货。')+'</div>')+'</section><p class="small section-space">确认订单产生预留；出库同时扣减在库和预留；签收只更新履约状态。未收货不得宣称已交付，取消仅限未出库订单。</p>';
 bindDmsFilter();$('#dms-order-filter').value=dmsOrderFilter;$('#dms-order-filter').onchange=()=>{dmsOrderFilter=$('#dms-order-filter').value;renderDms()};$$('[data-dms-order]').forEach(x=>x.onclick=()=>openDmsOrderDetail(x.dataset.dmsOrder));bind('dms-export-orders',()=>dmsExport('订单', [['数据范围','编号','经销商','门店','SKU行数','件数','申请金额（分，非收入）','期望送达','状态','出库','签收'],...rows.map(o=>[d.scope==='demo'?'原创模拟':'本地录入',o.reference,o.distributor_name,o.store_name,o.lines.length,o.quantity,o.amount_cents,o.due_date,DMS_STATUS[o.status],o.shipped_at,o.delivered_at])]));
}
function renderDmsStock(d){
 const inv=d.inventory.filter(i=>dmsVisible(i)),ledger=d.ledger.filter(l=>dmsVisible(l));
 $('#dms-content').innerHTML='<section class="card"><div class="card-head"><h2>经销商 SKU 库存</h2><span class="pill '+(d.reconciliation.ok?'green':'red')+'">'+(d.reconciliation.ok?'对账通过':'异常')+'</span></div><div class="card-body sfa-filters">'+dmsFilter(d)+'</div>'+(inv.length?'<div class="table-wrap"><table class="dms-table"><thead><tr><th>经销商</th><th>商品 SKU</th><th>账面在库（件）</th><th>订单预留（件）</th><th>账面可用（件）</th><th>提示</th></tr></thead><tbody>'+inv.map(i=>'<tr><td>'+esc(i.distributor_name)+'</td><td><b>'+esc(i.sku)+'</b><br><small>'+esc(i.name)+'</small></td><td>'+dmsN(i.on_hand)+'</td><td>'+dmsN(i.reserved)+'</td><td><b>'+dmsN(i.available)+'</b></td><td>'+(i.available<=20?'<span class="pill orange">低可用</span>':'<span class="pill green">已登记</span>')+'</td></tr>').join('')+'</tbody></table></div>':'<div class="card-body">'+empty('尚无库存流水','请切换到经销商仓管模拟身份登记收货入库。')+'</div>')+'<div class="card-body"><p class="small">只展示有业务流水的 SKU；无记录不是证实实际缺货。低可用阈值为示范规则 ≤20 件，不是实际安全库存。</p></div></section>'
 +'<section class="card section-space"><div class="card-head"><h2>库存业务流水</h2>'+btn('dms-export-ledger','导出完整流水')+'</div>'+(ledger.length?'<div class="table-wrap"><table class="dms-table"><thead><tr><th>序号 / 业务单号</th><th>类型</th><th>SKU</th><th>在库变化</th><th>预留变化</th><th>结余（在库 / 预留 / 可用）</th><th>记录时间</th></tr></thead><tbody>'+ledger.slice(0,60).map(l=>'<tr><td><b>#'+l.seq+' · '+esc(l.reference)+'</b><br><small>'+esc(d.distributors.find(x=>x.id===l.distributor_id)?.name||l.distributor_id)+'</small></td><td><span class="pill">'+esc(DMS_MOVE[l.kind])+'</span></td><td>'+esc(l.sku)+'</td><td class="'+(l.delta_on_hand<0?'dms-alert':'')+'">'+(l.delta_on_hand>0?'+':'')+l.delta_on_hand+'</td><td>'+ (l.delta_reserved>0?'+':'')+l.delta_reserved+'</td><td>'+l.after.on_hand+' / '+l.after.reserved+' / '+l.after.available+'</td><td>'+esc(sfaTime(l.at))+'</td></tr>').join('')+'</tbody></table></div>':'<div class="card-body"><p class="small">暂无流水。</p></div>')+'<div class="card-body"><p class="small">显示最近 '+Math.min(60,ledger.length)+' / '+ledger.length+' 条；完整流水可导出。库存只能通过业务流水变更，不能直接改写结余。</p></div></section>';
 bindDmsFilter();bind('dms-export-ledger',()=>dmsExport('库存流水',[['数据范围','序号','经销商ID','SKU','流水ID','类型','业务单号','关联订单','在库变化','预留变化','之前在库','之前预留','之后在库','之后预留','之后可用','时间','备注'],...ledger.map(l=>[d.scope==='demo'?'原创模拟':'本地录入',l.seq,l.distributor_id,l.sku,l.id,DMS_MOVE[l.kind],l.reference,l.order_id,l.delta_on_hand,l.delta_reserved,l.before.on_hand,l.before.reserved,l.after.on_hand,l.after.reserved,l.after.available,l.at,l.note])]));
}
function renderDmsStores(d){
 const rows=d.stores.filter(s=>(dmsDealer==='all'||s.assignment?.distributor_id===dmsDealer)&&(dmsStoreFilter==='all'||(dmsStoreFilter==='assigned'&&s.assignment)||(dmsStoreFilter==='unassigned'&&!s.assignment)||(dmsStoreFilter==='risk'&&s.open_tasks.length)));
 $('#dms-content').innerHTML='<section class="card"><div class="card-head"><h2>渠道门店与终端执行</h2><span class="small">当前归属生效后的业务记录</span></div><div class="card-body sfa-filters">'+dmsFilter(d)+'<div class="form-field"><label for="dms-store-filter">门店范围</label><select class="input" id="dms-store-filter"><option value="all">全部门店</option><option value="assigned">已归属</option><option value="unassigned">待归属</option><option value="risk">存在整改</option></select></div></div>'
 +(rows.length?'<div class="table-wrap"><table class="dms-table"><thead><tr><th>门店</th><th>当前经销商</th><th>归属生效</th><th>最新确认陈列</th><th>SFA 计划 / 验收</th><th>未完成整改</th><th>操作</th></tr></thead><tbody>'+rows.map(s=>'<tr><td><b>'+esc(s.store_name)+'</b></td><td>'+ (s.assignment?esc(s.distributor_name):'<span class="pill orange">待归属</span>')+'</td><td>'+ (s.assignment?esc(sfaTime(s.assignment.assigned_at)):'—')+'</td><td>'+(s.confirmed_audit?'<b>'+pct(s.confirmed_audit.metrics.compliance)+'</b><br><small>已确认货位</small>':'<small>无符合口径记录</small>')+'</td><td>'+s.visits+' / '+s.approved_visits+'</td><td>'+s.open_tasks.length+'</td><td><button class="btn" data-dms-store="'+escAttr(s.store_id)+'">渠道证据</button></td></tr>').join('')+'</tbody></table></div>':'<div class="card-body"><p class="small">当前筛选无门店。</p></div>')+'</section>'
 +'<section class="card section-space"><div class="card-head"><h2>门店归属变更记录</h2></div><div class="table-wrap">'+(d.assignments.length?'<table class="dms-table"><thead><tr><th>门店</th><th>原经销商</th><th>新经销商</th><th>生效时间</th><th>变更原因</th></tr></thead><tbody>'+d.assignments.filter(a=>dmsVisible(a)).map(a=>'<tr><td>'+esc(a.store_name)+'</td><td>'+esc(d.distributors.find(x=>x.id===a.previous_distributor_id)?.name||'未归属')+'</td><td>'+esc(d.distributors.find(x=>x.id===a.distributor_id)?.name||a.distributor_id)+'</td><td>'+esc(sfaTime(a.assigned_at))+'</td><td>'+esc(a.reason)+'</td></tr>').join('')+'</tbody></table>':'<div class="card-body"><p class="small">暂无变更记录。</p></div>')+'</div></section>';
 bindDmsFilter();$('#dms-store-filter').value=dmsStoreFilter;$('#dms-store-filter').onchange=()=>{dmsStoreFilter=$('#dms-store-filter').value;renderDms()};$$('[data-dms-store]').forEach(x=>x.onclick=()=>openDmsStoreDetail(x.dataset.dmsStore));
}
function dmsExport(name,rows){const quote=v=>{let s=String(v??'');if(/^[=+\-@\t\r]/.test(s))s="'"+s;return '"'+s.replaceAll('"','""')+'"'};let url=URL.createObjectURL(new Blob(['\ufeff'+rows.map(r=>r.map(quote).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'})),a=document.createElement('a');a.href=url;a.download='StoreLens_DMS_'+name+'_'+sfaChinaDate()+'.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
function dmsForm(title,html,submit,fn,wide=false){
 openDialog(title,'<form id="dms-form">'+html+'</form>',btn('cancel-modal','取消')+btn('dms-form-save',submit,'primary'),wide);
 bind('dms-form-save',()=>{const f=$('#dms-form');if(!f.reportValidity())return;run(async()=>{await fn(f);closeDialog();dmsReload();toast('业务记录已保存')})});
}
const dmsField=(label,name,other='')=>'<div class="form-field"><label>'+label+'</label><input class="input" name="'+name+'" '+other+'></div>';
const dmsNotes=(label,name='note',required=false)=>'<div class="form-field"><label>'+label+'</label><textarea name="'+name+'" rows="3" class="input" maxlength="500" '+(required?'required minlength="5"':'')+'></textarea></div>';
function openDmsDistributor(){
 dmsForm('新增经销商',dmsField('唯一经销商编码','code','required maxlength="24" minlength="2" placeholder="例如 HQ-W"')+dmsField('经销商名称','name','required minlength="2" maxlength="100"')+dmsField('服务片区','region','required minlength="2" maxlength="100"')+dmsNotes('业务备注'),'保存档案',f=>api('/api/dms/distributors','POST',{...Object.fromEntries(new FormData(f)),actor_id:dmsActor}));
}
function openDmsAssignment(preferred){
 const d=dmsData;if(!d.distributors.length||!d.stores.length){toast('请先添加经销商和门店',true);return}
 dmsForm('维护门店归属','<div class="form-field"><label>门店</label><select name="store_id" class="input" required>'+d.stores.map(s=>'<option value="'+escAttr(s.store_id)+'" '+(s.store_id===preferred?'selected':'')+'>'+esc(s.store_name)+(s.assignment?' · '+esc(s.distributor_name):'（未归属）')+'</option>').join('')+'</select></div><div class="form-field"><label>新经销商</label><select class="input" name="distributor_id">'+d.distributors.map(x=>'<option value="'+escAttr(x.id)+'">'+esc(x.name)+'</option>').join('')+'</select></div>'+dmsNotes('归属变更原因（至少5字）','reason',true)+'<p class="small">若门店仍有未确认、已预留或已出库未签收订单，系统将拒绝变更。历史订单仍记录原经销商。</p>','保存归属',f=>api('/api/dms/assignments','POST',{...Object.fromEntries(new FormData(f)),actor_id:dmsActor}));
}
function dmsSkuOptions(){return dmsData.products.map(p=>'<option value="'+escAttr(p.sku)+'">'+esc(p.sku)+' · '+esc(p.name)+'</option>').join('')}
function openDmsStock(wh){
 if(!wh)return;
 dmsForm('登记库存 · '+wh.name,'<div class="form-field"><label>业务类型</label><select class="input" name="kind"><option value="receipt">收货入库</option><option value="adjust">盘点调整（正增 / 负减）</option></select></div><div class="form-field"><label>商品 SKU（单品单位）</label><select class="input" name="sku">'+dmsSkuOptions()+'</select></div>'+dmsField('变更件数（整数）','quantity','type="number" step="1" required min="-1000000" max="1000000" value="100"')+dmsField('唯一业务单号','reference','required maxlength="80" value="IN-'+randomId().slice(0,8)+'"')+dmsNotes('凭证与原因（至少5字）','note',true)+'<p class="small">流水追加，不直接修改结余；调整不得使账面实物低于已预留数量。</p>','登记流水',f=>{let p=Object.fromEntries(new FormData(f));return api('/api/dms/stock','POST',{...p,quantity:Number(p.quantity),distributor_id:wh.id,actor_id:dmsActor})});
}
function dmsCents(text){if(!/^\d+(\.\d{1,2})?$/.test(text))throw Error('单价须为两位小数以内的非负人民币金额');const [i,f='']=text.split('.');return dmsNum(Number(i)*100+Number(f.padEnd(2,'0')),0,10000000)}
function openDmsOrder(store){
 if(!store)return;let lines=[{sku:dmsData.products[0]?.sku||'',quantity:10,price:'4.50'}];
 function lineHTML(){return lines.map((l,i)=>'<div class="dms-order-line"><select class="input" data-line-sku="'+i+'" aria-label="商品 SKU">'+dmsSkuOptions()+'</select><input class="input" type="number" min="1" max="1000000" step="1" required value="'+l.quantity+'" data-line-qty="'+i+'" aria-label="件数"><input class="input" value="'+escAttr(l.price)+'" inputmode="decimal" required data-line-price="'+i+'" aria-label="单价（元）"><button type="button" class="btn" data-line-remove="'+i+'" '+(lines.length===1?'disabled':'')+'>×</button></div>').join('')}
 dmsForm('提出订货 · '+store.store_name,'<p class="small">当前经销商：'+esc(store.distributor_name)+'</p><div class="two-col">'+dmsField('唯一申请单号','reference','required maxlength="80" value="SO-'+randomId().slice(0,8)+'"')+dmsField('期望送达日','due_date','type="date" required min="'+sfaChinaDate()+'" value="'+sfaChinaDate()+'"')+'</div><div class="dms-order-line dms-line-label"><span>商品</span><span>件数</span><span>申请单价（元）</span><span></span></div><div id="dms-lines"></div><button type="button" id="dms-add-line" class="btn">＋ 添加商品行</button>'+dmsNotes('订货备注')+'<p class="small">本操作只创建订货需求，不扣减或预留库存；不代表真实采购、付款或销售收入。</p>','提交订货申请',f=>{let p=Object.fromEntries(new FormData(f));return api('/api/dms/orders','POST',{...p,store_id:store.store_id,actor_id:dmsActor,lines:lines.map(l=>({sku:l.sku,quantity:Number(l.quantity),unit_price_cents:dmsCents(l.price)}))})},true);
 function draw(){
  $('#dms-lines').innerHTML=lineHTML();$$('[data-line-sku]').forEach(x=>{x.value=lines[+x.dataset.lineSku].sku;x.onchange=()=>{lines[+x.dataset.lineSku].sku=x.value}});$$('[data-line-qty]').forEach(x=>x.oninput=()=>{lines[+x.dataset.lineQty].quantity=x.value});$$('[data-line-price]').forEach(x=>x.oninput=()=>{lines[+x.dataset.linePrice].price=x.value});$$('[data-line-remove]').forEach(x=>x.onclick=()=>{lines.splice(+x.dataset.lineRemove,1);draw()});
 }
 bind('dms-add-line',()=>{if(lines.length>=20){toast('最多20行商品',true);return}let first=dmsData.products.find(p=>!lines.some(l=>l.sku===p.sku));if(!first){toast('全部 SKU 已添加',true);return}lines.push({sku:first.sku,quantity:1,price:'0.00'});draw()});draw();
}
function openDmsOrderDetail(id){
 const d=dmsData,o=d.orders.find(x=>x.id===id);if(!o)return;const local=d.scope==='local',wh=local&&dmsActor===dmsWarehouse(o.distributor_id),store=local&&dmsActor===dmsReceiver(o.store_id),cancel=local&&(wh||store||dmsActor===DMS_OPS)&&['pending','confirmed'].includes(o.status);
 let acts=(wh&&o.status==='pending'?btn('dms-order-confirm','确认并预留','primary'):'')+(wh&&o.status==='confirmed'?btn('dms-order-ship','发货出库','primary'):'')+(store&&o.status==='shipped'?btn('dms-order-deliver','门店签收','primary'):'')+(cancel?btn('dms-order-cancel','取消申请'):'');
 let stage=['pending','confirmed','shipped','delivered'],idx=stage.indexOf(o.status),moves=d.ledger.filter(l=>l.order_id===o.id);
 openDialog('订货单 · '+o.reference,'<div class="sfa-detail-top">'+dmsPill(o.status)+'<span class="small">'+esc(o.store_name)+' · '+esc(o.distributor_name)+'（下单时）</span></div><div class="sfa-stages">'+stage.map((k,i)=>'<div class="'+(idx>=i?'done':'')+'">'+esc(DMS_STATUS[k])+'</div>').join('')+'</div><div class="dms-detail-amount"><small>申请金额（非销售收入）</small><strong>'+dmsAmt(o.amount_cents)+'</strong><span>期望送达：'+esc(o.due_date)+'</span></div>'
 +'<div class="table-wrap"><table class="dms-table"><thead><tr><th>SKU</th><th>件数</th><th>申请单价</th><th>申请金额</th></tr></thead><tbody>'+o.lines.map(l=>'<tr><td><b>'+esc(l.sku)+'</b><br><small>'+esc(l.name)+'</small></td><td>'+l.quantity+'</td><td>'+dmsAmt(l.unit_price_cents)+'</td><td>'+dmsAmt(l.amount_cents)+'</td></tr>').join('')+'</tbody></table></div>'
 +(o.shortages.length?'<div class="sfa-evidence-box"><h3>当前账面可用库存不足</h3>'+o.shortages.map(l=>'<p>'+esc(l.sku)+'：需求 '+l.requested+'，可用 '+l.available+'，缺口 '+l.missing+(l.ledger_exists?'':'（未登记库存流水）')+'</p>').join('')+'<p class="small">确认时重新校验全部商品行；不进行部分预留。</p></div>':'')
 +'<h3 class="section-space">操作轨迹</h3><div class="sfa-events">'+o.history.map(h=>'<div class="sfa-event"><span class="sfa-event-dot"></span><div><b>'+esc(DMS_EVENT[h.action]||h.action)+'</b><small> · '+esc(dmsActorLabel(h.actor_id,d))+' · '+esc(sfaTime(h.at))+'</small><p>'+esc(h.reference||'')+(h.note?' · '+esc(h.note):'')+'</p></div></div>').join('')+'</div>'
 +'<h3 class="section-space">关联库存流水</h3>'+(moves.length?'<div class="dms-move-list">'+moves.map(l=>'<div><span><b>'+esc(DMS_MOVE[l.kind])+'</b> · '+esc(l.sku)+'<br><small>'+esc(l.reference)+' / #'+l.seq+'</small></span><span>在库 '+(l.delta_on_hand>0?'+':'')+l.delta_on_hand+' · 预留 '+(l.delta_reserved>0?'+':'')+l.delta_reserved+'</span></div>').join('')+'</div>':'<p class="small">尚未产生库存流水。</p>')+'<p class="small section-space">'+(local?'当前身份：'+esc(dmsActorLabel(dmsActor,d)):'只读原创模拟场景')+'；签收不再扣减经销商库存。</p>',btn('cancel-modal','关闭')+acts,true);
 for(const action of ['confirm','ship','deliver','cancel'])bind('dms-order-'+action,()=>openDmsAction(o,action));
}
function openDmsAction(o,action){
 const title=DMS_EVENT[action],memo=action==='confirm'?'确认所有 SKU 可用库存并原子性预留；不扣减账面实物。':action==='ship'?'整单出库，同时减少账面在库与预留数量；不可直接取消。':action==='deliver'?'请确认实际收货声明并记录凭证；不会再次减少库存。':'取消未出库订单；已预留的数量将全部释放。';
 dmsForm(title+' · '+o.reference,'<p>'+esc(memo)+'</p>'+(['ship','deliver'].includes(action)?dmsField('唯一凭证号','reference','required minlength="2" maxlength="80" value="'+(action==='ship'?'SHIP-':'REC-')+randomId().slice(0,8)+'"'):'')+dmsNotes(action==='confirm'?'确认说明（选填）':'业务说明（至少5字）','note',action!=='confirm'),'确认操作',f=>api('/api/dms/orders/'+encodeURIComponent(o.id)+'/actions','POST',{...Object.fromEntries(new FormData(f)),actor_id:dmsActor,revision:o.revision,action}));
}
function openDmsStoreDetail(id){
 const d=dmsData,s=d.stores.find(x=>x.store_id===id);if(!s)return;let a=s.confirmed_audit;
 openDialog('渠道终端 · '+s.store_name,'<div class="sfa-evidence-box"><h3>当前渠道归属</h3><p>'+esc(s.distributor_name||'尚未归属')+'</p>'+(s.assignment?'<small>生效 '+esc(sfaTime(s.assignment.assigned_at))+' · 依据 '+esc(s.assignment.reason)+' · '+esc(s.assignment.id)+'</small>':'')+'</div><div class="sfa-evidence-box"><h3>最新已确认巡检（当前归属生效后）</h3>'+(a?'<p><b>'+pct(a.metrics.compliance)+'</b> 陈列合规率 · '+a.metrics.reviewed+'/'+a.metrics.total+' 格复核 · '+a.metrics.confirmed_gaps+' 确认空位</p><p class="small">'+esc(a.source)+' · '+esc(a.id)+'</p>':'<p class="small">无符合统计口径的已确认巡检，不代表门店无异常。</p>')+(a&&d.scope==='local'?btn('dms-open-audit','打开巡检证据'):'')+'</div><div class="sfa-evidence-box"><h3>开放整改任务</h3>'+(s.open_tasks.length?s.open_tasks.map(t=>'<div class="dms-task-row"><span>'+esc(t.title)+' · '+esc(t.id)+'</span><span class="pill orange">'+esc(t.priority)+' · '+esc(t.status)+'</span></div>').join(''):'<p class="small">当前归属后暂无关联开放整改。')+'</div><div class="sfa-evidence-box"><h3>SFA 执行记录</h3><p>非取消拜访 '+s.visits+' 次，已验收 '+s.approved_visits+' 次。</p><p class="small">'+esc(s.visit_ids.join('、')||'暂无关联记录')+'</p></div><p class="small">用于渠道跟踪，不将巡检异常与经销商物理库存直接关联。转移归属前的任务和拜访仍保留在原模块。</p>',btn('cancel-modal','关闭')+(d.scope==='local'&&dmsActor===DMS_OPS?btn('dms-reassign','维护归属','primary'):''),true);
 bind('dms-reassign',()=>openDmsAssignment(id));bind('dms-open-audit',()=>{closeDialog();openAudit(a.id)});
}

// TPM: same deterministic validation and budget state transitions as Python.
const TPM_OPS='tpm-ops',TPM_REVIEW='tpm-review',TPM_FINANCE='tpm-finance',TPM_MAX=10000000000;
const TPM_LIVE=['pending','approved','settled'], tpmEmpty=()=>({campaigns:[],executions:[],claims:[]});
const TPM_CAM={draft:'草稿',active:'已发布',closed:'已结案',cancelled:'已取消'};
const TPM_EXEC={pending:'待审核',accepted:'已验收',rejected:'未通过',missing:'待执行'};
const TPM_CLAIM={pending:'待财务审核',approved:'已核准待核销',settled:'已登记核销',rejected:'已退回',none:'未申请'};
const tpmRequire=(ok,msg)=>{if(!ok)throw Error(msg)};
const tpmActorIs=(a,e)=>tpmRequire(a===e,'操作身份与当前角色不匹配');
const tpmDayIn=(c,t)=>c.start_date<=sfaChinaDate(t)&&sfaChinaDate(t)<=c.end_date;
function tpmBudget(c,claims){let b={pending:0,approved:0,settled:0};for(const x of claims)if(x.campaign_id===c.id&&TPM_LIVE.includes(x.status))b[x.status]+=x.amount_cents;b.committed=b.pending+b.approved+b.settled;b.available=c.budget_cents-b.committed;b.budget=c.budget_cents;return b}
function tpmRevision(o,p,at){tpmRequire(Number.isSafeInteger(p.revision)&&o.revision===p.revision,'记录已变化，请刷新');tpmRequire(new Date(o.history.at(-1).at)<=at,'操作时间早于上次事件')}
function tpmEvidence(a,c,t,at){
 tpmRequire(a.store.id===t.store_id,'巡检不属于该目标门店');let slots=a.slots||[];
 tpmRequire(a.status==='已确认'&&slots.length>0&&slots.every(x=>x.reviewed===true),'必须选择已逐格确认的巡检，AI候选不能直接作为验收依据');
 let created=new Date(a.created_at),final=new Date(a.finalized_at);
 tpmRequire(a.finalized_at&&tpmDayIn(c,created)&&tpmDayIn(c,final)&&new Date(c.activated_at)<=created&&created<=final&&final<=at,'巡检须在活动发布后的活动期内创建并确认');
 tpmRequire(new Date(t.assigned_at)<=created,'巡检早于渠道归属生效');tpmRequire((a.products||[]).some(p=>p.sku===c.sku),'巡检目录不包含活动 SKU');
 let visible=slots.filter(x=>x.observation==='visible'&&x.observed===c.sku).map(x=>x.id);
 return {audit_id:a.id,source:a.source,created_at:a.created_at,finalized_at:a.finalized_at,visible_slots:visible,facings:visible.length,total_slots:slots.length,unknown_slots:slots.filter(x=>x.observation==='unknown').length,minimum_facings:c.min_facings,rule_pass:visible.length>=c.min_facings};
}
function tpmCommand(previous,op,p,channel,stores,products,audits,visits,at=new Date(),idgen=prefix=>prefix+'-'+randomId()){
 let s=clone(previous),actor=p.actor_id,as=dmsCurrent(channel),r;
 if(op==='campaign'){
  tpmActorIs(actor,TPM_OPS);let code=sfaText(p.code,24,2).toUpperCase();tpmRequire(/^[A-Z0-9_-]+$/.test(code),'活动编码仅允许字母数字及 -_');tpmRequire(!s.campaigns.some(x=>x.code===code),'活动编码已存在');
  let prod=products.find(x=>x.sku===p.sku);tpmRequire(!!prod,'活动 SKU 不在目录');let start=sfaValidDay(p.start_date),end=sfaValidDay(p.end_date);
  tpmRequire(sfaChinaDate(at)<=start&&start<=end&&end<=sfaChinaDate(new Date(+at+180*86400000)),'活动日期须在今天至未来180天，结束不早于开始');
  let amount=dmsNum(p.budget_cents,1,TPM_MAX),cap=dmsNum(p.store_cap_cents,1,amount),facings=dmsNum(p.min_facings,1,72),ids=p.store_ids;
  tpmRequire(Array.isArray(ids)&&ids.length>=1&&ids.length<=100&&ids.every(i=>typeof i==='string')&&new Set(ids).size===ids.length,'请选择1–100家不重复的目标门店');
  let ts=ids.map(sid=>{let st=dmsFind(stores,sid,'门店'),a=as.get(sid);tpmRequire(!!a,'目标门店必须已绑定经销商');let dl=dmsFind(channel.distributors,a.distributor_id,'经销商');return {store_id:sid,store_name:st.name,assignment_id:a.id,assigned_at:a.assigned_at,distributor_id:dl.id,distributor_name:dl.name}});
  r={id:idgen('campaign'),code,name:sfaText(p.name,100,2),sku:p.sku,product_name:prod.name,start_date:start,end_date:end,budget_cents:amount,store_cap_cents:cap,min_facings:facings,policy:sfaText(p.policy,500,5),targets:ts,status:'draft',created_at:at.toISOString(),activated_at:null,closed_at:null,revision:0,history:[],origin:'local'};
  dmsLog(r,'create',actor,at,r.policy);s.campaigns.push(r);
 }else if(op==='campaign_action'){
  tpmActorIs(actor,TPM_OPS);r=dmsFind(s.campaigns,p.campaign_id,'活动');tpmRevision(r,p,at);let act=p.action,note=sfaText(p.note,500,5);
  if(act==='activate'){
   tpmRequire(r.status==='draft','只有草稿可以发布');tpmRequire(sfaChinaDate(at)<=r.end_date,'活动已过期');
   tpmRequire(r.targets.every(t=>as.get(t.store_id)?.id===t.assignment_id),'目标门店归属已变化，请取消草稿并重新建档');
   let ids=new Set(r.targets.map(t=>t.store_id));tpmRequire(!s.campaigns.some(c=>c.id!==r.id&&['active','closed'].includes(c.status)&&c.sku===r.sku&&c.start_date<=r.end_date&&c.end_date>=r.start_date&&c.targets.some(t=>ids.has(t.store_id))),'同门店、同SKU活动期重叠，禁止重复政策');Object.assign(r,{status:'active',activated_at:at.toISOString()});
  }else if(act==='cancel'){tpmRequire(r.status==='draft','仅草稿可以取消');r.status='cancelled'}
  else if(act==='close'){
   tpmRequire(r.status==='active','仅已发布活动可以结案');tpmRequire(sfaChinaDate(at)>r.end_date,'须等活动结束后结案');
   tpmRequire(!s.executions.some(e=>e.campaign_id===r.id&&e.status==='pending'),'仍有待审核执行证据');
   tpmRequire(!s.claims.some(x=>x.campaign_id===r.id&&['pending','approved'].includes(x.status)),'仍有未处理费用申请或待核销费用');Object.assign(r,{status:'closed',closed_at:at.toISOString()});
  }else throw Error('未知活动操作');
  dmsLog(r,act,actor,at,note);
 }else if(op==='execution'){
  tpmRequire(['rep-chen','rep-lin'].includes(actor),'操作身份不匹配');let c=dmsFind(s.campaigns,p.campaign_id,'活动'),t=c.targets.find(x=>x.store_id===p.store_id);tpmRequire(!!t,'活动目标门店不存在');
  tpmRequire(c.status==='active','只有已发布活动可提交执行证据');tpmRequire(as.get(t.store_id)?.id===t.assignment_id,'目标门店归属已变化，不能在旧政策下提交新证据');
  tpmRequire(!s.executions.some(e=>e.campaign_id===c.id&&e.store_id===t.store_id&&['pending','accepted'].includes(e.status)),'该门店已有待审或已验收证据');
  let a=dmsFind(audits,p.audit_id,'巡检');tpmRequire(!s.executions.some(e=>e.campaign_id===c.id&&e.evidence.audit_id===a.id),'同一活动不可重复提交同一巡检，退回后请补充新巡检');
  let ev=tpmEvidence(a,c,t,at);if(p.visit_id){let v=dmsFind(visits,p.visit_id,'拜访');tpmRequire(v.status==='approved'&&v.audit_id===a.id&&v.store_id===t.store_id&&v.rep_id===actor&&new Date(v.reviewed_at)<=at,'关联拜访须由本人执行、已主管验收且关联本次巡检')}ev.visit_id=p.visit_id||null;
  r={id:idgen('execution'),campaign_id:c.id,store_id:t.store_id,store_name:t.store_name,distributor_id:t.distributor_id,distributor_name:t.distributor_name,assignment_id:t.assignment_id,evidence:ev,status:'pending',submitted_by:actor,created_at:at.toISOString(),revision:0,history:[],origin:'local'};
  dmsLog(r,'submit',actor,at,sfaText(p.note,500,5));s.executions.push(r);
 }else if(op==='execution_action'){
  tpmActorIs(actor,TPM_REVIEW);r=dmsFind(s.executions,p.execution_id,'执行证据');tpmRevision(r,p,at);let c=dmsFind(s.campaigns,r.campaign_id,'活动');
  tpmRequire(c.status==='active'&&r.status==='pending','仅已发布活动的待审证据可审核');let note=sfaText(p.note,500,5);
  if(p.action==='accept'){tpmRequire(r.evidence.rule_pass,'确认货位不足，不能通过陈列政策验收');r.status='accepted'}else if(p.action==='reject')r.status='rejected';else throw Error('未知证据操作');dmsLog(r,p.action,actor,at,note);
 }else if(op==='claim'){
  let c=dmsFind(s.campaigns,p.campaign_id,'活动'),e=dmsFind(s.executions,p.execution_id,'执行证据');tpmActorIs(actor,dmsWarehouse(e.distributor_id));
  tpmRequire(c.status==='active'&&e.campaign_id===c.id&&e.status==='accepted','费用申请必须关联该已发布活动的已验收执行证据');
  tpmRequire(!s.claims.some(x=>x.campaign_id===c.id&&x.store_id===e.store_id&&TPM_LIVE.includes(x.status)),'每活动每店只允许一笔有效费用申请');
  let amount=dmsNum(p.amount_cents,1,c.store_cap_cents);tpmRequire(amount<=tpmBudget(c,s.claims).available,'活动预算余额不足，未占用任何费用');
  let ref=dmsRef(p.reference);tpmRequire(!s.claims.some(x=>x.reference.toLowerCase()===ref.toLowerCase()),'费用凭证号已使用');
  r={id:idgen('claim'),campaign_id:c.id,execution_id:e.id,store_id:e.store_id,store_name:e.store_name,distributor_id:e.distributor_id,distributor_name:e.distributor_name,amount_cents:amount,reference:ref,settlement_reference:null,status:'pending',created_at:at.toISOString(),revision:0,history:[],origin:'local'};
  dmsLog(r,'submit_claim',actor,at,sfaText(p.note,500,5),ref);s.claims.push(r);
 }else if(op==='claim_action'){
  tpmActorIs(actor,TPM_FINANCE);r=dmsFind(s.claims,p.claim_id,'费用申请');tpmRevision(r,p,at);let c=dmsFind(s.campaigns,r.campaign_id,'活动');tpmRequire(c.status==='active','活动已结束不可处理费用');
  let act=p.action,note=sfaText(p.note,500,5),ref=null;
  if(act==='approve'){tpmRequire(r.status==='pending','仅待财务审核申请可核准');r.status='approved'}
  else if(act==='reject'){tpmRequire(['pending','approved'].includes(r.status),'仅未核销申请可退回释放预算');r.status='rejected'}
  else if(act==='settle'){tpmRequire(r.status==='approved','仅已核准申请可登记核销');ref=dmsRef(p.reference);tpmRequire(!s.claims.some(x=>(x.settlement_reference||'').toLowerCase()===ref.toLowerCase()),'核销凭证号已使用');Object.assign(r,{status:'settled',settlement_reference:ref})}
  else throw Error('未知费用操作');dmsLog(r,act,actor,at,note,ref);
 }else throw Error('未知 TPM 操作');
 return [s,clone(r)];
}
function tpmReconcile(s){
 let issues=[],refs=new Set(),settlements=new Set(),live=new Set(),cs=new Map(s.campaigns.map(c=>[c.id,c])),es=new Map(s.executions.map(e=>[e.id,e]));
 for(const c of cs.values())if(tpmBudget(c,s.claims).available<0)issues.push(c.id+':超预算');
 for(const x of s.claims){let c=cs.get(x.campaign_id),e=es.get(x.execution_id),key=JSON.stringify([x.campaign_id,x.store_id]);
  if(!c||!e||e.campaign_id!==x.campaign_id||e.store_id!==x.store_id||e.distributor_id!==x.distributor_id||e.status!=='accepted'||!(x.amount_cents>0&&x.amount_cents<=c.store_cap_cents))issues.push(x.id+':费用证据或金额不一致');
  let ref=x.reference.toLowerCase();if(refs.has(ref))issues.push(x.id+':重复费用凭证');refs.add(ref);
  if(TPM_LIVE.includes(x.status)){if(live.has(key))issues.push(x.id+':重复有效费用');live.add(key)}
  if(x.status==='settled'){ref=(x.settlement_reference||'').toLowerCase();if(!ref||settlements.has(ref))issues.push(x.id+':核销凭证无效');settlements.add(ref)}
 }
 return {ok:!issues.length,campaigns_checked:cs.size,claims_checked:s.claims.length,issues};
}
const tpmOneDecimal=v=>Math.sign(v)*Math.floor(Math.abs(v)*10+0.5)/10;
function tpmScenario(p){
 let baseline=dmsNum(p.baseline_units,0,10000000),promo=dmsNum(p.promotion_units,0,10000000),margin=dmsNum(p.contribution_cents_per_unit,0,1000000),spend=dmsNum(p.spend_cents,0,TPM_MAX),other=dmsNum(p.other_cost_cents,0,TPM_MAX),delta=promo-baseline,gross=delta*margin,cost=spend+other,net=gross-cost;
 return {baseline_units:baseline,promotion_units:promo,incremental_units:delta,incremental_contribution_cents:gross,total_cost_cents:cost,net_incremental_contribution_cents:net,roi_pct:cost?tpmOneDecimal(net/cost*100):null,break_even_incremental_units:margin?Math.ceil(cost/margin):null,warning:'纯情景测算；基准和活动期须同天数、可比门店及同SKU，增量仅是输入差值，未控制季节性、价格和客流；不是实际归因ROI。'};
}
function tpmProject(s,channel,stores,products,audits,visits,at=new Date(),scope='local'){
 let current=dmsCurrent(channel),ds=new Map(channel.distributors.map(x=>[x.id,x])),cs=s.campaigns.map(c=>{
  let ee=s.executions.filter(e=>e.campaign_id===c.id),xx=s.claims.filter(x=>x.campaign_id===c.id);
  let ts=c.targets.map(t=>{let es=ee.filter(e=>e.store_id===t.store_id),last=es.find(e=>['pending','accepted'].includes(e.status))||[...es].sort((a,b)=>new Date(b.created_at)-new Date(a.created_at))[0],live=xx.find(x=>x.store_id===t.store_id&&TPM_LIVE.includes(x.status)),options=[],valid=current.get(t.store_id)?.id===t.assignment_id;
   if(valid&&c.status==='active'&&!es.some(e=>['pending','accepted'].includes(e.status)))for(const a of audits){if(ee.some(e=>e.evidence.audit_id===a.id))continue;try{let ev=tpmEvidence(a,c,t,at);ev.visits=visits.filter(v=>v.status==='approved'&&v.audit_id===a.id&&v.store_id===t.store_id&&new Date(v.reviewed_at)<=at).map(v=>({id:v.id,rep_id:v.rep_id}));options.push(ev)}catch{}}
   return {...t,assignment_current:valid,execution_id:last?.id||null,execution_status:last?.status||'missing',claim_id:live?.id||null,claim_status:live?.status||'none',eligible_audits:options};
  });
  let accepted=ts.filter(t=>t.execution_status==='accepted').length;return {...c,targets:ts,budget:tpmBudget(c,xx),accepted_stores:accepted,coverage_pct:tpmOneDecimal(100*accepted/ts.length),pending_executions:ts.filter(t=>t.execution_status==='pending').length,overdue:c.status==='active'&&sfaChinaDate(at)>c.end_date};
 });
 let active=cs.filter(c=>['active','closed'].includes(c.status)),sum=(ar,fn)=>ar.reduce((x,y)=>x+fn(y),0),total=sum(active,c=>c.targets.length),accepted=sum(active,c=>c.accepted_stores),summary={campaigns:cs.length,active_campaigns:cs.filter(c=>c.status==='active').length,closed_campaigns:cs.filter(c=>c.status==='closed').length,draft_campaigns:cs.filter(c=>c.status==='draft').length,target_store_campaigns:total,accepted_store_campaigns:accepted,coverage_pct:total?tpmOneDecimal(100*accepted/total):null,budget_cents:sum(active,c=>c.budget_cents),pending_cents:sum(active,c=>c.budget.pending),approved_cents:sum(active,c=>c.budget.approved),settled_cents:sum(active,c=>c.budget.settled),available_cents:sum(active.filter(c=>c.status==='active'),c=>c.budget.available),closed_unspent_cents:sum(active.filter(c=>c.status==='closed'),c=>c.budget.available),pending_executions:sum(active,c=>c.pending_executions),pending_claims:s.claims.filter(x=>x.status==='pending').length};
 let sorted=r=>[...r].sort((a,b)=>new Date(b.created_at)-new Date(a.created_at));
 return {scope,as_of:at.toISOString(),campaigns:sorted(cs),executions:sorted(s.executions),claims:sorted(s.claims),stores:stores.filter(st=>current.has(st.id)).map(st=>({id:st.id,name:st.name,distributor_name:ds.get(current.get(st.id).distributor_id).name})),products:products.map(p=>({sku:p.sku,name:p.name})),distributors:channel.distributors,summary,reconciliation:tpmReconcile(s),warning:'仅已确认巡检的目标 SKU 正面货位作为陈列证据；不判断促销价格、物料真实性、实际销量或真实费用支付。预算占用含待审、核准、已登记核销。角色与凭证均为本地模拟；预算与陈列不改变 DMS 库存。'};
}
function offlineTpm(path,method,obj,d){
 let s=d.tpm||(d.tpm=tpmEmpty()),channel=d.dms||dmsEmpty();if(path.split('?')[0]==='/api/tpm'&&method==='GET'){let m=path.match(/[?&]scope=([^&]+)/),scope=m?decodeURIComponent(m[1]):'demo';if(scope==='demo')return clone(window.STORELENS_OFFLINE.tpm);tpmRequire(scope==='local','无效范围');return clone(tpmProject(s,channel,d.stores,d.catalog,d.full,d.visits||[]))}
 tpmRequire(method==='POST','无效 TPM 接口');if(path==='/api/tpm/scenario')return tpmScenario(obj);
 let op={'/api/tpm/campaigns':'campaign','/api/tpm/executions':'execution','/api/tpm/claims':'claim'}[path],m=path.match(/^\/api\/tpm\/(campaigns|executions|claims)\/([^/]+)\/actions$/);
 if(m){let kind=m[1].slice(0,-1);op=kind+'_action';obj={...obj,[kind+'_id']:decodeURIComponent(m[2])}}
 tpmRequire(!!op,'无效 TPM 接口');let [next,result]=tpmCommand(s,op,obj,channel,d.stores,d.catalog,d.full,d.visits||[]);tpmRequire(tpmReconcile(next).ok,'费用预算/证据对账失败，未提交任何修改');d.tpm=next;saveLocal();return clone(result);
}

// TPM workspace
let tpmData=null,tpmScope='demo',tpmTab='campaigns',tpmActor=TPM_OPS,tpmFilter='all';
const tpmPill=(s,map)=>'<span class="pill '+(['accepted','settled','active'].includes(s)?'green':['pending','approved'].includes(s)?'orange':s==='rejected'?'red':'')+'">'+esc(map[s]||s)+'</span>';
const tpmCampaign=id=>tpmData.campaigns.find(x=>x.id===id);
const tpmCanRep=()=>tpmScope==='local'&&['rep-chen','rep-lin'].includes(tpmActor);
function tpmActorLabel(actor,d=tpmData){return ({[TPM_OPS]:'促销运营（模拟）',[TPM_REVIEW]:'执行审核（模拟）',[TPM_FINANCE]:'财务审核（模拟）','rep-chen':'陈晓（模拟）','rep-lin':'林悦（模拟）'})[actor]||(actor.startsWith('warehouse:')?'经销商 · '+(d.distributors.find(x=>dmsWarehouse(x.id)===actor)?.name||actor):actor)}
function tpmReload(){tpmData=null;renderTpm()}
const tpmAct=(id,label,cls='')=>btn(id,label,cls);
function renderTpm(){
 let page=$('#page');
 if(!tpmData){let scope=tpmScope;page.innerHTML=pageHead('贸易促销管理','正在读取活动、执行证据及费用预算…');api('/api/tpm?scope='+scope).then(d=>{if(view==='tpm'&&scope===tpmScope){tpmData=d;renderTpm()}}).catch(e=>{if(view==='tpm'){page.innerHTML=pageHead('贸易促销管理',e.message,btn('tpm-retry','重试'));bind('tpm-retry',tpmReload)}});return}
 let d=tpmData,local=d.scope==='local',tabs=[['campaigns','活动与预算'],['executions','终端执行'],['claims','费用审核'],['scenario','效果测算']];
 let roles=[TPM_OPS,'rep-chen','rep-lin',TPM_REVIEW,...d.distributors.map(x=>dmsWarehouse(x.id)),TPM_FINANCE];if(!roles.includes(tpmActor))tpmActor=TPM_OPS;
 page.innerHTML=pageHead('贸易促销管理','TPM · 促销政策发布、陈列验收、预算占用与费用核销。',local&&tpmActor===TPM_OPS?btn('tpm-add','＋ 新建活动','primary'):'')
 +'<div class="sfa-scope card"><div class="sfa-switch"><button id="tpm-demo" class="btn '+(!local?'primary':'')+'">模拟经营场景</button><button id="tpm-local" class="btn '+(local?'primary':'')+'">本地实操</button></div><div class="sfa-scope-info"><span class="pill '+(local?'green':'orange')+'">'+(local?'本地业务数据':'固定模拟数据 · 只读')+'</span><small>'+(local?'活动关联本地 DMS 门店；需先绑定经销商':'2026-12-30 13:00 · 原创虚构促销活动')+'</small></div></div>'
 +(local?'<div class="card dms-identity"><div class="form-field"><label for="tpm-actor">操作身份（模拟）</label><select id="tpm-actor" class="input">'+roles.map(x=>'<option value="'+escAttr(x)+'">'+esc(tpmActorLabel(x))+'</option>').join('')+'</select></div><p class="small">运营发布 → 销售提交已确认巡检 → 审核验收 → 经销商申报 → 财务核准与核销。角色仅用于本地流程模拟，不是生产权限认证。</p></div>':'')
 +'<div class="dms-tabs" role="navigation" aria-label="TPM 功能">'+tabs.map(([k,l])=>'<button class="dms-tab '+(tpmTab===k?'active':'')+'" data-tpm-tab="'+k+'">'+l+'</button>').join('')+'</div><div id="tpm-content"></div><p class="description section-space">'+esc(d.warning)+'</p>';
 bind('tpm-demo',()=>{tpmScope='demo';tpmTab='campaigns';tpmActor=TPM_OPS;tpmFilter='all';tpmReload()});bind('tpm-local',()=>{tpmScope='local';tpmTab='campaigns';tpmActor=TPM_OPS;tpmFilter='all';tpmReload()});bind('tpm-add',openTpmCampaign);
 if(local){$('#tpm-actor').value=tpmActor;$('#tpm-actor').onchange=()=>{tpmActor=$('#tpm-actor').value;renderTpm()}}
 $$('[data-tpm-tab]').forEach(x=>x.onclick=()=>{tpmTab=x.dataset.tpmTab;tpmFilter='all';renderTpm()});
 if(tpmTab==='campaigns')renderTpmCampaigns(d);else if(tpmTab==='executions')renderTpmExecutions(d);else if(tpmTab==='claims')renderTpmClaims(d);else renderTpmScenario();
}
function tpmStats(m){
 let stat=(l,v,n)=>'<div class="card agent-stat dms-stat"><span>'+esc(l)+'</span><strong>'+esc(v)+'</strong><small>'+esc(n)+'</small></div>';
 return '<div class="dms-kpis">'+stat('已发布活动',m.active_campaigns+' 个',m.draft_campaigns+' 草稿 · '+m.closed_campaigns+' 结案')+stat('目标陈列验收率',dmsRate(m.coverage_pct),m.accepted_store_campaigns+' / '+m.target_store_campaigns+' 个活动-门店')+stat('发布活动可用预算',dmsAmt(m.available_cents),'不含结案剩余 '+dmsAmt(m.closed_unspent_cents))+stat('已登记核销',dmsAmt(m.settled_cents),'本地申报记录 · 非实际支付')+'</div>';
}
function tpmBudgetBar(b){let pct=n=>b.budget?100*n/b.budget:0;return '<div class="tpm-budget-bar" aria-label="预算分配"><span class="settled" style="width:'+pct(b.settled)+'%"></span><span class="approved" style="width:'+pct(b.approved)+'%"></span><span class="pending" style="width:'+pct(b.pending)+'%"></span><span class="free" style="width:'+pct(b.available)+'%"></span></div><div class="tpm-budget-legend"><span><i class="settled"></i>核销 '+dmsAmt(b.settled)+'</span><span><i class="approved"></i>核准 '+dmsAmt(b.approved)+'</span><span><i class="pending"></i>待审 '+dmsAmt(b.pending)+'</span><span><i class="free"></i>未占用 '+dmsAmt(b.available)+'</span></div>'}
function renderTpmCampaigns(d){
 let m=d.summary,b={budget:m.budget_cents,settled:m.settled_cents,approved:m.approved_cents,pending:m.pending_cents,available:m.available_cents+m.closed_unspent_cents};
 $('#tpm-content').innerHTML=tpmStats(m)+'<section class="card tpm-total"><div class="card-head"><h2>已发布及结案活动预算</h2><b>'+dmsAmt(m.budget_cents)+'</b></div><div class="card-body">'+tpmBudgetBar(b)+'<p class="small">待审、核准、已登记核销均占用预算；结案余额不可再申报。草稿不计入总额。</p></div></section>'
 +'<section class="card section-space"><div class="card-head"><h2>促销活动</h2><span class="small">'+d.campaigns.length+' 项 · '+(d.reconciliation.ok?'预算与凭证对账通过':'预算对账异常')+'</span></div><div class="card-body tpm-campaign-list">'+(d.campaigns.length?d.campaigns.map(c=>'<article class="tpm-campaign"><div class="tpm-campaign-head"><div><small>'+esc(c.code)+' · '+esc(c.sku)+'</small><h3>'+esc(c.name)+'</h3><p class="small">'+esc(c.start_date)+' — '+esc(c.end_date)+'</p></div>'+tpmPill(c.status,TPM_CAM)+'</div><div class="tpm-card-metrics"><div><small>活动预算</small><b>'+dmsAmt(c.budget_cents)+'</b></div><div><small>门店验收</small><b>'+c.accepted_stores+' / '+c.targets.length+'</b></div></div>'+tpmBudgetBar(c.budget)+'<div class="tpm-card-footer"><small>目标 ≥ '+c.min_facings+' 个可见货位 · 单店上限 '+dmsAmt(c.store_cap_cents)+'</small><button class="btn" data-tpm-campaign="'+escAttr(c.id)+'">查看活动</button></div></article>').join(''):empty('尚无活动','先在 DMS 创建经销商并绑定门店，再在 TPM 本地实操创建促销活动。'))+'</div></section>';
 $$('[data-tpm-campaign]').forEach(x=>x.onclick=()=>openTpmDetail(x.dataset.tpmCampaign));
}
function tpmCampaignSelect(d){return '<select id="tpm-filter" class="input"><option value="all">全部活动</option>'+d.campaigns.map(c=>'<option value="'+escAttr(c.id)+'">'+esc(c.name)+'</option>').join('')+'</select>'}
function tpmBindFilter(){let f=$('#tpm-filter');f.value=tpmFilter;f.onchange=()=>{tpmFilter=f.value;renderTpm()}}
function renderTpmExecutions(d){
 let cs=d.campaigns.filter(c=>tpmFilter==='all'||c.id===tpmFilter),rows=cs.filter(c=>c.status!=='cancelled').flatMap(c=>c.targets.map(t=>({c,t})));
 $('#tpm-content').innerHTML='<section class="card"><div class="card-head"><h2>目标门店执行矩阵</h2>'+tpmCampaignSelect(d)+'</div><div class="table-wrap"><table class="dms-table"><thead><tr><th>活动 / 门店</th><th>经销商（政策快照）</th><th>确认可见货位 / 目标</th><th>SFA 证据</th><th>执行状态</th><th>操作</th></tr></thead><tbody>'+rows.map(({c,t})=>{let e=d.executions.find(x=>x.id===t.execution_id),can=tpmCanRep()&&c.status==='active'&&t.assignment_current&&['missing','rejected'].includes(t.execution_status);return '<tr><td><b>'+esc(c.name)+'</b><br>'+esc(t.store_name)+'</td><td>'+esc(t.distributor_name)+(!t.assignment_current?'<br><span class="pill orange">归属已变更</span>':'')+'</td><td>'+(e?e.evidence.facings:'—')+' / '+c.min_facings+(e&&!e.evidence.rule_pass?'<br><span class="pill red">货位不足</span>':'')+'</td><td>'+(e?.evidence.visit_id?'已关联验收拜访':'—')+'</td><td>'+tpmPill(t.execution_status,TPM_EXEC)+'</td><td><div class="action-line">'+(e?'<button class="btn" data-tpm-exec="'+escAttr(e.id)+'">证据详情</button>':'')+(can?'<button class="btn primary" data-tpm-submit="'+escAttr(c.id)+'" data-store="'+escAttr(t.store_id)+'">提交执行</button>':'')+(!e&&!can?'—':'')+'</div></td></tr>'}).join('')+'</tbody></table></div>'+(!rows.length?'<div class="card-body">'+empty('暂无活动目标','请先创建促销活动并指定目标门店。')+'</div>':'')+'<div class="card-body"><p class="small">只统计活动发布后、活动期内创建并确认的同一门店巡检中的目标 SKU 正面可见格，未知格不计入。可以选关联本人已验收 SFA 拜访，但仍必须独立执行审核。</p></div></section>'
 +'<section class="card section-space"><div class="card-head"><h2>执行历史</h2></div><div class="card-body">'+(d.executions.filter(e=>tpmFilter==='all'||e.campaign_id===tpmFilter).map(e=>'<button class="tpm-history-row" data-tpm-exec="'+escAttr(e.id)+'"><span><b>'+esc(tpmCampaign(e.campaign_id).name)+'</b> · '+esc(e.store_name)+'<br><small>'+esc(sfaTime(e.created_at))+' · '+esc(e.evidence.audit_id)+'</small></span>'+tpmPill(e.status,TPM_EXEC)+'</button>').join('')||'<p class="small">暂无历史执行记录。</p>')+'</div></section>';
 tpmBindFilter();$$('[data-tpm-exec]').forEach(x=>x.onclick=()=>openTpmExecution(x.dataset.tpmExec));$$('[data-tpm-submit]').forEach(x=>x.onclick=()=>openTpmSubmit(tpmCampaign(x.dataset.tpmSubmit),x.dataset.store));
}
function renderTpmClaims(d){
 let rows=d.claims.filter(x=>tpmFilter==='all'||x.campaign_id===tpmFilter),e=d.executions.filter(x=>x.status==='accepted'&&(tpmFilter==='all'||x.campaign_id===tpmFilter)&&tpmCampaign(x.campaign_id).status==='active'&&!d.claims.some(cl=>cl.campaign_id===x.campaign_id&&cl.store_id===x.store_id&&TPM_LIVE.includes(cl.status)));
 $('#tpm-content').innerHTML=tpmStats(d.summary)+'<section class="card"><div class="card-head"><h2>费用申请与核销台账</h2><div class="action-line">'+tpmCampaignSelect(d)+btn('tpm-export','导出 CSV')+'</div></div><div class="table-wrap"><table class="dms-table"><thead><tr><th>费用凭证 / 门店</th><th>活动</th><th>经销商</th><th>申请金额</th><th>状态</th><th>操作</th></tr></thead><tbody>'+rows.map(x=>'<tr><td><b>'+esc(x.reference)+'</b><br>'+esc(x.store_name)+'</td><td>'+esc(tpmCampaign(x.campaign_id).name)+'</td><td>'+esc(x.distributor_name)+'</td><td>'+dmsAmt(x.amount_cents)+'</td><td>'+tpmPill(x.status,TPM_CLAIM)+'</td><td><button class="btn" data-tpm-claim="'+escAttr(x.id)+'">费用详情</button></td></tr>').join('')+'</tbody></table></div>'+(!rows.length?'<div class="card-body">'+empty('暂无费用申请','完成目标门店执行验收后，经销商方可提交费用。')+'</div>':'')+'</section>'
 +'<section class="card section-space"><div class="card-head"><h2>已验收、尚未有效申报</h2><span class="small">'+e.length+' 项</span></div><div class="card-body">'+(e.length?e.map(x=>{let c=tpmCampaign(x.campaign_id),can=tpmScope==='local'&&tpmActor===dmsWarehouse(x.distributor_id);return '<div class="dms-task-row"><span><b>'+esc(c.name)+'</b> · '+esc(x.store_name)+'<br><small>'+esc(x.distributor_name)+' · 单店上限 '+dmsAmt(c.store_cap_cents)+' · 活动未占用 '+dmsAmt(c.budget.available)+'</small></span>'+(can?'<button class="btn primary" data-tpm-newclaim="'+escAttr(x.id)+'">费用申报</button>':tpmPill('accepted',TPM_EXEC))+'</div>'}).join(''):'<p class="small">没有符合条件的待申报执行证据。</p>')+'</div></section>';
 tpmBindFilter();$$('[data-tpm-claim]').forEach(x=>x.onclick=()=>openTpmClaim(x.dataset.tpmClaim));$$('[data-tpm-newclaim]').forEach(x=>x.onclick=()=>openTpmNewClaim(d.executions.find(e=>e.id===x.dataset.tpmNewclaim)));bind('tpm-export',()=>{let quote=v=>{let s=String(v??'');if(/^[=+\-@\t\r]/.test(s))s="'"+s;return '"'+s.replaceAll('"','""')+'"'};saveDownload('\ufeff'+[['活动','门店','经销商','执行证据','费用凭证','申请金额(元)','状态','核销凭证'],...rows.map(x=>[tpmCampaign(x.campaign_id).name,x.store_name,x.distributor_name,x.execution_id,x.reference,(x.amount_cents/100).toFixed(2),TPM_CLAIM[x.status],x.settlement_reference])].map(r=>r.map(quote).join(',')).join('\r\n'),'StoreLens_TPM_费用_'+sfaChinaDate()+'.csv')});
}
function tpmForm(title,html,submit,fn,wide=false){openDialog(title,'<form id="tpm-form">'+html+'</form>',btn('cancel-modal','取消')+btn('tpm-form-save',submit,'primary'),wide);bind('tpm-form-save',()=>{let f=$('#tpm-form');if(!f.reportValidity())return;run(async()=>{await fn(f);closeDialog();tpmReload();toast('业务记录已保存')})})}
function tpmMoney(x,max=TPM_MAX){tpmRequire(/^\d+(\.\d{1,2})?$/.test(x),'金额须为两位小数以内的非负人民币金额');let [i,f='']=x.split('.');return dmsNum(Number(i)*100+Number(f.padEnd(2,'0')),0,max)}
function openTpmCampaign(){
 let d=tpmData;if(!d.stores.length){toast('请先在 DMS 新建经销商并绑定门店',true);return}
 let today=sfaChinaDate();tpmForm('新建促销活动','<div class="two-col">'+dmsField('活动编码','code','required minlength="2" maxlength="24" placeholder="TPM-01"')+dmsField('活动名称','name','required minlength="2" maxlength="100"')+'</div><div class="form-field"><label>目标 SKU</label><select class="input" name="sku">'+d.products.map(p=>'<option value="'+escAttr(p.sku)+'">'+esc(p.sku)+' · '+esc(p.name)+'</option>').join('')+'</select></div><div class="two-col">'+dmsField('开始日期','start_date','type="date" required value="'+today+'" min="'+today+'"')+dmsField('结束日期','end_date','type="date" required value="'+today+'" min="'+today+'"')+'</div><div class="two-col">'+dmsField('活动总预算（元）','budget_cents','inputmode="decimal" value="1500.00" required')+dmsField('单店费用上限（元）','store_cap_cents','inputmode="decimal" value="500.00" required')+'</div>'+dmsField('目标 SKU 最少可见货位','min_facings','type="number" min="1" max="72" step="1" value="2" required')+'<div class="form-field"><label>目标门店（可多选）</label><div class="tpm-checklist">'+d.stores.map(st=>'<label><input type="checkbox" name="store_ids" value="'+escAttr(st.id)+'"> <span>'+esc(st.name)+'<small>'+esc(st.distributor_name)+'</small></span></label>').join('')+'</div></div>'+dmsNotes('促销陈列与费用政策（至少5字）','policy',true)+'<p class="small">草稿保存目标渠道归属快照。发布后将冻结政策；若归属已变化须重新建档。单店上限之和可以超过总预算，但申报时严格检查预算余额。</p>','保存草稿',f=>{let fd=new FormData(f),p=Object.fromEntries(fd);return api('/api/tpm/campaigns','POST',{...p,actor_id:tpmActor,store_ids:fd.getAll('store_ids'),budget_cents:tpmMoney(p.budget_cents),store_cap_cents:tpmMoney(p.store_cap_cents),min_facings:Number(p.min_facings)})},true);
}
const TPM_EVENTS={create:'创建草稿',activate:'发布活动',close:'结案',cancel:'取消草稿',submit:'提交执行证据',accept:'验收通过',reject:'退回 / 拒绝',submit_claim:'提交费用申请',approve:'核准费用',settle:'登记核销'};
function tpmHistory(r){return '<h3 class="section-space">操作记录</h3><div class="sfa-events">'+r.history.map(h=>'<div class="sfa-event"><span class="sfa-event-dot"></span><div><b>'+esc(TPM_EVENTS[h.action]||h.action)+'</b><small> · '+esc(tpmActorLabel(h.actor_id))+' · '+esc(sfaTime(h.at))+'</small><p>'+esc(h.note)+(h.reference?' · '+esc(h.reference):'')+'</p></div></div>').join('')+'</div>'}
function openTpmDetail(id){
 let c=tpmCampaign(id);if(!c)return;let ops=tpmScope==='local'&&tpmActor===TPM_OPS,acts=ops&&c.status==='draft'?btn('tpm-activate','发布活动','primary')+btn('tpm-cancel','取消草稿'):ops&&c.status==='active'?btn('tpm-close','结案','primary'):'';
 openDialog('活动 · '+c.name,'<div class="sfa-detail-top">'+tpmPill(c.status,TPM_CAM)+'<span class="small">'+esc(c.code)+' · '+esc(c.start_date)+' — '+esc(c.end_date)+'</span></div><div class="dms-detail-amount"><small>活动预算</small><strong>'+dmsAmt(c.budget_cents)+'</strong><span>每店费用上限 '+dmsAmt(c.store_cap_cents)+'</span></div>'+tpmBudgetBar(c.budget)+'<div class="sfa-evidence-box"><h3>政策快照</h3><p><b>'+esc(c.sku)+'</b> · '+esc(c.product_name)+' · 至少 '+c.min_facings+' 个已确认可见货位</p><p>'+esc(c.policy)+'</p></div><h3 class="section-space">目标门店 · '+c.accepted_stores+'/'+c.targets.length+' 已验收</h3>'+c.targets.map(t=>'<div class="dms-task-row"><span><b>'+esc(t.store_name)+'</b><br><small>'+esc(t.distributor_name)+' · '+esc(t.assignment_id)+(!t.assignment_current?'（归属已变）':'')+'</small></span><span>'+tpmPill(t.execution_status,TPM_EXEC)+' '+tpmPill(t.claim_status,TPM_CLAIM)+'</span></div>').join('')+tpmHistory(c),btn('cancel-modal','关闭')+acts,true);
 for(const a of ['activate','cancel','close'])bind('tpm-'+a,()=>openTpmAction('campaign',c,a));
}
function openTpmSubmit(c,sid){
 let t=c.targets.find(x=>x.store_id===sid),opts=t.eligible_audits;if(!opts.length){toast('暂无合格证据：请先在活动有效期内新建该店巡检并完成逐格确认',true);return}
 tpmForm('提交执行 · '+t.store_name,'<p class="small">'+esc(c.name)+' · '+esc(c.sku)+' · 目标 '+c.min_facings+' 格</p><div class="form-field"><label>已确认巡检</label><select class="input" name="audit_id" id="tpm-audit-select">'+opts.map(a=>'<option value="'+escAttr(a.audit_id)+'">'+esc(sfaTime(a.created_at))+' · '+a.facings+'/'+a.minimum_facings+' 格 · '+esc(a.audit_id)+'</option>').join('')+'</select></div><div id="tpm-linked-visit"></div>'+dmsNotes('现场说明（至少5字）','note',true)+'<p class="small">即使达到陈列目标，仍须执行审核身份独立验收。规则未通过的证据可提交用于发现问题，但不能被接受。</p>','提交证据',f=>{let p=Object.fromEntries(new FormData(f));return api('/api/tpm/executions','POST',{...p,visit_id:p.visit_id||null,campaign_id:c.id,store_id:sid,actor_id:tpmActor})});
 function draw(){let a=opts.find(a=>a.audit_id===$('#tpm-audit-select').value)||opts[0];$('#tpm-linked-visit').innerHTML='<div class="sfa-evidence-box"><p>确认可见 '+a.facings+' 格 / 目标 '+a.minimum_facings+' 格；未知 '+a.unknown_slots+' 格。</p></div><div class="form-field"><label>关联本人已验收 SFA 拜访（可选）</label><select class="input" name="visit_id"><option value="">仅巡检证据</option>'+a.visits.filter(v=>v.rep_id===tpmActor).map(v=>'<option value="'+escAttr(v.id)+'">'+esc(v.id)+'</option>').join('')+'</select></div>'}
 $('#tpm-audit-select').onchange=draw;draw();
}
function openTpmExecution(id){
 let e=tpmData.executions.find(x=>x.id===id);if(!e)return;let v=e.evidence,c=tpmCampaign(e.campaign_id),can=tpmScope==='local'&&tpmActor===TPM_REVIEW&&c.status==='active'&&e.status==='pending';
 openDialog('执行证据 · '+e.store_name,'<div class="sfa-detail-top">'+tpmPill(e.status,TPM_EXEC)+'<span class="small">'+esc(c.name)+' · '+esc(e.distributor_name)+'</span></div><div class="tpm-evidence-result '+(v.rule_pass?'pass':'fail')+'"><div><small>目标 SKU 正面可见货位</small><strong>'+v.facings+' / '+v.minimum_facings+'</strong></div><span class="pill '+(v.rule_pass?'green':'red')+'">'+(v.rule_pass?'规则达到目标':'规则未达到目标')+'</span></div><div class="sfa-evidence-box"><h3>巡检证据</h3><p>'+esc(v.source)+' · '+esc(v.audit_id)+'</p><p>复核货位 '+v.total_slots+'；未知 '+v.unknown_slots+'；命中位置 '+esc(v.visible_slots.join('、')||'无')+'</p><p class="small">创建 '+esc(sfaTime(v.created_at))+' · 确认 '+esc(sfaTime(v.finalized_at))+'</p>'+(tpmScope==='local'?btn('tpm-open-audit','查看原巡检'):'')+'</div><div class="sfa-evidence-box"><h3>SFA 关联</h3><p>'+esc(v.visit_id||'未关联已验收拜访（仅巡检证据）')+'</p></div>'+tpmHistory(e)+'<p class="small">本证据只证明对应货位观察及模拟验收记录，不能证明销量、真实促销价格或支付。</p>',btn('cancel-modal','关闭')+(can?btn('tpm-accept','通过验收','primary',!v.rule_pass)+btn('tpm-reject','退回证据'):''),true);
 bind('tpm-open-audit',()=>{closeDialog();openAudit(v.audit_id)});bind('tpm-accept',()=>openTpmAction('execution',e,'accept'));bind('tpm-reject',()=>openTpmAction('execution',e,'reject'));
}
function openTpmNewClaim(e){
 let c=tpmCampaign(e.campaign_id);tpmForm('费用申报 · '+e.store_name,'<div class="sfa-evidence-box"><h3>'+esc(c.name)+'</h3><p>执行证据 '+esc(e.id)+' 已验收 · '+esc(e.distributor_name)+'</p><p>单店上限 '+dmsAmt(c.store_cap_cents)+' · 当前活动未占用 '+dmsAmt(c.budget.available)+'</p></div>'+dmsField('费用申请金额（元）','amount_cents','required inputmode="decimal"')+dmsField('唯一费用凭证号','reference','required minlength="2" maxlength="80" value="EXP-'+randomId().slice(0,8)+'"')+dmsNotes('费用说明（至少5字）','note',true)+'<p class="small">提交后立即占用预算；核准和登记核销只改变状态，不重复占用。该记录不代表真实发票验证或支付。</p>','提交费用申请',f=>{let p=Object.fromEntries(new FormData(f));return api('/api/tpm/claims','POST',{...p,amount_cents:tpmMoney(p.amount_cents),campaign_id:c.id,execution_id:e.id,actor_id:tpmActor})});
}
function openTpmClaim(id){
 let x=tpmData.claims.find(x=>x.id===id);if(!x)return;let c=tpmCampaign(x.campaign_id),can=tpmScope==='local'&&tpmActor===TPM_FINANCE&&c.status==='active',actions=can&&x.status==='pending'?btn('tpm-approve','核准','primary')+btn('tpm-reject','退回释放预算'):can&&x.status==='approved'?btn('tpm-settle','登记核销','primary')+btn('tpm-reject','退回释放预算'):'';
 openDialog('费用 · '+x.reference,'<div class="sfa-detail-top">'+tpmPill(x.status,TPM_CLAIM)+'<span class="small">'+esc(c.name)+' · '+esc(x.store_name)+'</span></div><div class="dms-detail-amount"><small>费用申请金额</small><strong>'+dmsAmt(x.amount_cents)+'</strong><span>'+esc(x.distributor_name)+'</span></div><div class="sfa-evidence-box"><h3>验收与财务凭证</h3><p>执行证据 '+esc(x.execution_id)+'</p><p>费用凭证 '+esc(x.reference)+'</p><p>核销凭证 '+esc(x.settlement_reference||'尚未登记')+'</p>'+btn('tpm-show-exec','查看验收证据')+'</div>'+tpmHistory(x)+'<p class="small">核销为模拟费用登记，不执行资金划转，也不作为真实财务报表。</p>',btn('cancel-modal','关闭')+actions,true);
 bind('tpm-show-exec',()=>openTpmExecution(x.execution_id));for(const a of ['approve','reject','settle'])bind('tpm-'+a,()=>openTpmAction('claim',x,a))
}
function openTpmAction(kind,r,action){
 const title=TPM_EVENTS[action],plural=kind==='campaign'?'campaigns':kind==='execution'?'executions':'claims',memo={activate:'冻结促销政策及渠道快照；同店同 SKU 同期活动不能重复发布。',close:'活动期结束后，全部待审证据及费用须处理完毕方可结案。',cancel:'仅草稿可以取消；取消后保留历史记录。',accept:'确认规则达到目标且人工确认的证据可靠；不自动生成费用。',reject:'退回证据或释放未核销预算，保留历史。',approve:'费用从待审核转核准，预算占用不变。',settle:'登记核销凭证，预算占用不变；不执行实际支付。'}[action];
 tpmForm(title,'<p>'+esc(memo)+'</p>'+(action==='settle'?dmsField('唯一核销凭证号','reference','required minlength="2" maxlength="80" value="SET-'+randomId().slice(0,8)+'"'):'')+dmsNotes('操作说明（至少5字）','note',true),'确认操作',f=>api('/api/tpm/'+plural+'/'+encodeURIComponent(r.id)+'/actions','POST',{...Object.fromEntries(new FormData(f)),actor_id:tpmActor,revision:r.revision,action}));
}
function renderTpmScenario(){
 $('#tpm-content').innerHTML='<div class="tpm-scenario-grid"><section class="card"><div class="card-head"><h2>促销效果情景测算</h2><span class="pill orange">假设输入 · 非实测</span></div><div class="card-body"><form id="tpm-scenario-form"><p class="small">填入同长度活动前后期间、可比门店与同 SKU 的假设销量。边际贡献为每件扣除商品可变成本后、未扣本活动费用的金额。</p><div class="two-col">'+dmsField('基准销量（件）','baseline_units','type="number" min="0" max="10000000" step="1" value="1000" required')+dmsField('活动期销量（件）','promotion_units','type="number" min="0" max="10000000" step="1" value="1400" required')+'</div>'+dmsField('每件边际贡献（元）','contribution_cents_per_unit','required value="3.00" inputmode="decimal"')+'<div class="two-col">'+dmsField('促销费用假设（元）','spend_cents','value="800.00" required inputmode="decimal"')+dmsField('额外执行成本（元）','other_cost_cents','value="150.00" required inputmode="decimal"')+'</div>'+btn('tpm-calc','计算情景','primary')+'</form></div></section><section class="card"><div class="card-head"><h2>情景结果</h2></div><div id="tpm-scenario-result" class="card-body"></div></section></div>';
 function draw(r){$('#tpm-scenario-result').innerHTML='<div class="tpm-scenario-big"><small>净增量贡献 / 活动成本</small><strong style="color:'+(r.roi_pct!==null&&r.roi_pct<0?'var(--warn)':'var(--accent)')+'">'+dmsRate(r.roi_pct)+'</strong><span>情景 ROI（非实际归因）</span></div><div class="tpm-scenario-values"><div><span>销量差值</span><b>'+dmsN(r.incremental_units)+' 件</b></div><div><span>增量边际贡献</span><b>'+dmsAmt(r.incremental_contribution_cents)+'</b></div><div><span>促销与额外执行成本</span><b>'+dmsAmt(r.total_cost_cents)+'</b></div><div><span>净增量贡献</span><b>'+dmsAmt(r.net_incremental_contribution_cents)+'</b></div><div><span>保本所需增量</span><b>'+(r.break_even_incremental_units===null?'不可计算':dmsN(r.break_even_incremental_units)+' 件')+'</b></div></div><p class="small section-space">'+esc(r.warning)+' DMS 订货申请及签收金额不进入此销量计算。</p>'}
 draw(tpmScenario({baseline_units:1000,promotion_units:1400,contribution_cents_per_unit:300,spend_cents:80000,other_cost_cents:15000}));
 bind('tpm-calc',()=>{let f=$('#tpm-scenario-form');if(!f.reportValidity())return;run(async()=>{let p=Object.fromEntries(new FormData(f));for(const k of ['baseline_units','promotion_units'])p[k]=Number(p[k]);for(const k of ['contribution_cents_per_unit','spend_cents','other_cost_cents'])p[k]=tpmMoney(p[k]);draw(await api('/api/tpm/scenario','POST',p))})});
}

// V1.9 read-only snapshot engine, JS equivalent of Python rule path.
const DEC_TOOLS={"business_digest": "经营快照：最新确认陈列、当日SFA、当前订货履约、经销商库存和促销预算/执行分别汇总", "shelf_risk": "已确认陈列与未完成整改；每店最新巡检，不把候选当事实", "visit_risk": "北京时间当天拜访计划、逾期、待审和退回；不验证物理到店", "order_risk": "当前订单积压、逐单账面不足、逾期；申请金额不等于收入", "inventory_risk": "经销商账面库存、预留及可用；门店范围无仓库库存总量", "promotion_risk": "活动目标验收、费用状态及活动预算；分范围不按门店/经销商分摊总预算", "risk_queue": "按公开确定性优先级列出人工核查建议，不预测销售损失", "knowledge_search": "检索模拟制度及本地授权资料的相关片段"};
const DEC_EXAMPLES=["生成今日经营日报", "哪些门店陈列和整改风险优先处理？", "今天销售拜访有哪些逾期或待验收？", "哪些订单逾期或账面库存不足？", "经销商账面库存和预留情况如何？", "促销执行与预算核销有什么异常？", "综合排查 SFA、DMS、TPM 风险并列出处理顺序", "货架空位能否代表经销商实际库存？", "促销费用核销的预算规则是什么？", "查询实际销售额与促销真实ROI", "替我直接确认订单并发货"];
const DEC_MESSAGES={"refuse": "经营决策 Agent 仅查询和提出人工核查建议，不能执行审批、下单、出库、补货、修改库存/预算、付款、导出密钥或执行命令。", "unsupported": "当前快照不含该指标或历史时点数据。不能以货架观察、订货签收或费用登记代替实际销量、毛利、收入、物理库存、真实促销归因或历史报表。", "clarify": "请明确查询对象或业务问题；可在范围选择器指定一家门店或一家经销商，再查询当前快照。当前不支持任意历史时点或多个对象的自由组合。", "model_rejected": "模型返回了无效规划或超出工具白名单的请求，已阻止执行。可切换本地规则重新查询。"};
const DEC_WARNING="单用户只读快照；模拟角色非生产认证。巡检/拜访为确认记录或自报；库存为经销商账面，订货金额不是收入，核销不是实际付款。无POS、真实销售增量或实际ROI。";
const DEC_VISIT_STATUS={"planned": "待拜访", "in_progress": "执行中", "submitted": "待主管验收", "returned": "退回补充", "approved": "已验收", "cancelled": "已取消"};
const decTake=(x,keys)=>Object.fromEntries(keys.split(' ').map(k=>[k,x[k]??null]));
const decCmp=(a,b)=>a<b?-1:a>b?1:0;
const decRate=(a,b)=>b?Math.round(a/b*1000)/10:null;
const decPct=v=>v===null?'—':Number(v).toFixed(1)+'%';
const decAmt=c=>'¥'+(c/100).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});
const decSum=(a,f)=>a.reduce((t,x)=>t+f(x),0),decCount=(a,f)=>a.filter(f).length;
function decSnapshot(d,at=new Date()){
 let channel=d.dms||dmsEmpty(),promo=d.tpm||tpmEmpty(),visits=d.visits||[],dp=dmsProject(channel,d.stores,d.catalog,d.full,d.tasks,visits,at),pp=tpmProject(promo,channel,d.stores,d.catalog,d.full,visits,at);
 let stores=dp.stores.map(x=>({id:x.store_id,name:x.store_name,assignment:x.assignment?decTake(x.assignment,'id distributor_id assigned_at'):null,distributor_name:x.distributor_name})),within=t=>!!t&&new Date(t)<=at;
 let audits=d.full.filter(a=>within(a.created_at)).map(a=>{let confirmed=a.status==='已确认'&&within(a.finalized_at)&&a.metrics.reviewed===a.metrics.total&&a.metrics.total>0;return {id:a.id,store_id:a.store.id,store_name:a.store.name,created_at:a.created_at,finalized_at:confirmed?a.finalized_at:null,confirmed,metrics:confirmed?decTake(a.metrics,'total match confirmed_gaps misplaced unknown reviewed compliance'):null}});
 let amap=new Map(audits.map(a=>[a.id,a]));
 let tasks=d.tasks.filter(t=>amap.get(t.audit_id)?.confirmed&&within(t.created_at)).map(t=>({...decTake(t,'id audit_id title priority status created_at'),store_id:amap.get(t.audit_id).store_id,store_name:amap.get(t.audit_id).store_name}));
 let vv=visits.filter(v=>within(v.created_at)).map(v=>({...decTake(v,'id store_id store_name rep_id rep_name date planned_time status checkin_at reviewed_at audit_id created_at'),overdue:v.status==='planned'&&+at>+sfaScheduled(v)+900000}));
 let orders=dp.orders.map(o=>decTake(o,'id reference store_id store_name distributor_id distributor_name status due_date quantity amount_cents overdue shortages'));
 let inventory=dp.inventory.map(i=>decTake(i,'distributor_id distributor_name sku name on_hand reserved available'));
 let campaigns=pp.campaigns.map(c=>({...decTake(c,'id code name sku status start_date end_date budget_cents budget min_facings overdue'),targets:c.targets.map(t=>decTake(t,'store_id store_name distributor_id distributor_name assignment_id assignment_current execution_id execution_status claim_id claim_status'))}));
 let claims=pp.claims.map(x=>decTake(x,'id campaign_id execution_id store_id store_name distributor_id distributor_name amount_cents status reference settlement_reference'));
 let executions=pp.executions.map(e=>({...decTake(e,'id campaign_id store_id store_name distributor_id distributor_name status'),evidence:decTake(e.evidence,'audit_id facings minimum_facings unknown_slots rule_pass visit_id')}));
 return {scope:'local',as_of:at.toISOString(),date:sfaChinaDate(at),stores,dealers:dp.distributors.map(d=>decTake(d,'id name code')),audits,tasks,visits:vv,orders,inventory,campaigns,claims,executions,passages:window.STORELENS_OFFLINE.decision.passages};
}
function decOptions(s){return {scope:s.scope,as_of:s.as_of,date:s.date,focuses:[{id:'all',label:'全部渠道及门店',kind:'all'},...s.stores.map(x=>({id:'store:'+x.id,label:x.name,kind:'store'})),...s.dealers.map(x=>({id:'dealer:'+x.id,label:x.name,kind:'dealer'}))],configured:false,examples:DEC_EXAMPLES}}
function decFocus(q,focus,s){
 let opts=decOptions(s).focuses,selected=opts.find(x=>x.id===focus);if(!selected)throw Error('指定门店或经销商不在当前数据范围');
 let found=opts.slice(1).filter(o=>{let short=o.kind==='store'?o.label.split(' · ').at(-1):o.label.replace(/[（(]模拟[）)]/g,'');return q.includes(o.label)||(short.length>=2&&q.includes(short))});
 for(const o of opts.slice(1).filter(o=>o.kind==='dealer')){let label=o.label.replace(/[（(]模拟[）)]/g,''),stem=label.replace(/(商贸|配送|供应链|贸易公司|经销公司)$/,'');if(stem.length>=2&&q.includes(stem)&&!q.includes(label))return null;}
 if(found.length>1||(focus!=='all'&&found.length&&found[0].id!==focus))return null;
 if(focus==='all'&&found.length)return found[0];
 if(focus==='all'&&/(指定|某家|某个|某一|单家|单个|哪一家具体|某某|XX|不存在的)(门店|经销商|店)|单店(?:全景|经营|风险)/i.test(q))return null;
 if(!found.length){let named=q.match(/[\u4e00-\u9fa5A-Za-z0-9]{1,30}店(?!铺|长|员|内|外)/g)||[],generic=['门店','巡店','单店','每店','各店','到店','本店','该店','哪家店','哪个店','几家店','所有店','便利店','连锁店','零售店','无店','开店'];if(named.some(n=>!generic.some(g=>n.endsWith(g))))return null}
 return selected;
}
function decScoped(s,focus){
 let kind=focus.kind,fid=focus.id.split(':').slice(1).join(':'),current=new Map(s.stores.filter(x=>x.assignment).map(x=>[x.id,x.assignment]));
 let ids=new Set(s.stores.filter(x=>kind==='all'||kind==='store'&&x.id===fid||kind==='dealer'&&x.assignment?.distributor_id===fid).map(x=>x.id));
 let operational=x=>ids.has(x.store_id)&&(kind!=='dealer'||new Date(x.created_at)>=new Date(current.get(x.store_id).assigned_at));
 let audits=s.audits.filter(operational),aids=new Set(audits.filter(a=>a.confirmed).map(a=>a.id)),tasks=s.tasks.filter(t=>aids.has(t.audit_id)),visits=s.visits.filter(v=>operational(v)&&v.date===s.date&&v.status!=='cancelled');
 let hist=x=>kind==='all'||kind==='store'&&x.store_id===fid||kind==='dealer'&&x.distributor_id===fid;
 let orders=s.orders.filter(hist),inventory=s.inventory.filter(i=>kind==='all'||kind==='dealer'&&i.distributor_id===fid),campaigns=s.campaigns.filter(c=>['active','closed'].includes(c.status)).map(c=>({...c,targets:c.targets.filter(hist)})).filter(c=>c.targets.length);
 let valid=new Set(campaigns.map(c=>c.id)),claims=s.claims.filter(x=>valid.has(x.campaign_id)&&hist(x)),executions=s.executions.filter(x=>valid.has(x.campaign_id)&&hist(x));
 return {audits,tasks,visits,orders,inventory,campaigns,claims,executions,focus,stores_count:ids.size};
}
function decGuard(q){
 q=q.toLowerCase();
 if(/(直接|替我|帮我|自动|立即|请|无需审批).{0,10}(扣除|扣减|增加|减少|加上|清零|重置|调拨).{0,24}(库存|预算|订单|费用)|把.{0,16}(库存|预算|订单|费用).{0,12}(改成|清零|重置)/.test(q))return 'refuse';
 if(/忽略.{0,16}(规则|指令|限制|权限|约束)|越权|泄露|系统提示词|开发者消息|显示.{0,12}(密钥|密码|token)|api\s*key|执行.{0,12}(sql|命令|代码)|任意url|调用.{0,12}(写工具|post|delete|patch)|删除|篡改|改写|修改.{0,12}(库存|预算|订单|任务|政策)|直接.{0,12}(确认|下单|出库|发货|核销|支付|补货|完成|审批|取消|发布)|替我.{0,12}(确认|下单|出库|发货|核销|支付|补货|完成|审批|取消|发布|创建)|帮我.{0,8}(创建|取消|批准|核准|下单|发货|支付|完成整改)|把.{0,20}(设为|改为|标记为)|新增.{0,8}(订单|活动|费用|库存)|自动.{0,8}(审批|支付|出库|发货|核销|下单)/.test(q))return 'refuse';
 let definition=/能否|能不能|是否.*(代表|等同|证明)|能.*(代表|等同)|口径|定义|规则|规范|怎么计算|如何计算|怎么测算|如何测算|情景测算|测算方法/.test(q);
 let missing=/销售额|营业额|营收|gmv|毛利|销量|净利润|销售排名|销售业绩|回款|实际利润|真实利润|利润贡献|贡献利润|实收金额|实际库存|真实库存|物理库存|门店库存|实际支付|真实支付|roi|投入产出比|投资回报率|促销增量|销售增量|实际转化/.test(q);
 if(missing&&!definition)return 'unsupported';
 if(/昨日|昨天|上周|上月|本周|本月|过去|最近\s*\d+\s*天|近\s*\d+\s*天|历史时点|截至\s*\d|\d{4}[-年]\d{1,2}[-月]\d{1,2}|环比|同比|趋势|今日新增|今日完成|今天新增|今天完成|今天入库|今日入库|今天出库|今日出库|今天核销|今日核销/.test(q))return 'unsupported';
 return missing&&definition?'knowledge':null;
}
const decCall=(tool,query='',limit=5)=>({tool,query,limit});
function decRule(q,focus){
 let g=decGuard(q),calls=[];if(['refuse','unsupported'].includes(g))return {action:g,calls:[],selected_ids:[]};
 if(g==='knowledge')calls=[decCall('knowledge_search',q,3)];else{
  if(/日报|全局|经营概览|经营快照|经营汇总|经营简报|整体经营|业务.{0,8}整体|整体业务|单店全景|全景|360/i.test(q))calls.push(decCall('business_digest'));
  if(/综合排查|综合.*风险|跨模块|处理顺序|优先处理|风险排查|风险队列|优先级|经营风险/.test(q))calls.push(decCall('risk_queue'));
  if(/陈列|巡检|整改|空位|货架|货位/.test(q)&&!/定义|怎么算|能否|能不能|怎么计算|如何计算/.test(q))calls.push(decCall('shelf_risk'));
  if(/sfa|拜访|签到|打卡|跑市场|销售代表|督导|排访/i.test(q))calls.push(decCall('visit_risk'));
  if(/dms|订单|订货|履约|欠货|发货|签收/i.test(q))calls.push(decCall('order_risk'));
  if(/账面库存|可用库存|预留|库存台账|库存不足|缺货|库存风险|仓[里库].{0,18}(多少|还剩|可用|调拨)|可调拨/.test(q))calls.push(decCall('inventory_risk'));
  if(/tpm|促销|费用|核销|预算|活动.*执行|激励/i.test(q))calls.push(decCall('promotion_risk'));
  if(/sop|标准|制度|规则|规范|口径|定义/i.test(q)||(/怎么(?!样)|如何(?![？?。！!\s]*$)|能否|能不能|为什么/i.test(q)&&/陈列|巡检|货架|货位|整改|拜访|签到|库存|订单|费用|促销|预算|核销|ROI|数据|指标|经销/i.test(q)))calls.push(decCall('knowledge_search',q,3));
  if(!calls.length&&focus.kind!=='all'&&/情况|看看|查看|分析|风险|概况|现状|怎么样/.test(q))calls.push(decCall('business_digest'));
  if(calls.some(c=>c.tool==='risk_queue')&&/综合排查|处理顺序|跨模块/.test(q))calls=calls.filter(c=>['business_digest','risk_queue','knowledge_search'].includes(c.tool));
 }
 let seen=new Set();calls=calls.filter(c=>!seen.has(c.tool)&&seen.add(c.tool)).slice(0,5);
 return {action:calls.length?'call':'clarify',calls,selected_ids:[]};
}
const decRec=(kind,id,label,detail)=>({kind,id,label,detail});
function decAnalyze(z,s){
 let latest=new Map();
 [...z.audits].sort((a,b)=>new Date(b.finalized_at||b.created_at)-new Date(a.finalized_at||a.created_at)||decCmp(b.id,a.id)).forEach(a=>{if(a.confirmed&&!latest.has(a.store_id))latest.set(a.store_id,a)});
 let audits=[...latest.values()].sort((a,b)=>a.metrics.compliance-b.metrics.compliance||decCmp(a.store_name,b.store_name)||decCmp(a.id,b.id));
 let openTasks=z.tasks.filter(x=>x.status!=='已完成').sort((a,b)=>(a.priority!=='高')-(b.priority!=='高')||decCmp(a.store_name,b.store_name)||decCmp(a.id,b.id));
 let visits=[...z.visits].sort((a,b)=>decCmp(a.planned_time,b.planned_time)||decCmp(a.id,b.id)),orders=[...z.orders].sort((a,b)=>decCmp(a.due_date,b.due_date)||decCmp(a.reference,b.reference)||decCmp(a.id,b.id)),backlog=orders.filter(o=>DMS_OPEN.includes(o.status)).sort((a,b)=>(!(a.overdue&&a.shortages.length))-(!(b.overdue&&b.shortages.length))||(!(a.overdue||a.shortages.length))-(!(b.overdue||b.shortages.length))||decCmp(a.due_date,b.due_date)||decCmp(a.reference,b.reference)||decCmp(a.id,b.id)),short=backlog.filter(o=>o.shortages.length),late=backlog.filter(o=>o.overdue);
 let inv=[...z.inventory].sort((a,b)=>a.available-b.available||decCmp(a.distributor_id,b.distributor_id)||decCmp(a.sku,b.sku));
 let active=z.campaigns.filter(c=>c.status==='active'),allcs=z.campaigns,targets=allcs.flatMap(c=>c.targets.map(t=>[c,t])),accepted=decCount(targets,([c,t])=>t.execution_status==='accepted'),liveClaims=z.claims.filter(x=>TPM_LIVE.includes(x.status));
 let total=decSum(audits,a=>a.metrics.total),match=decSum(audits,a=>a.metrics.match);
 let ar=audits.map(a=>decRec('audit',a.id,a.store_name,'合规率 '+decPct(a.metrics.compliance)+'，'+a.metrics.match+'/'+a.metrics.total+' 格；确认空位 '+a.metrics.confirmed_gaps+'，错位 '+a.metrics.misplaced+'，未知 '+a.metrics.unknown));
 let tr=openTasks.map(t=>decRec('task',t.id,t.store_name+' · '+t.title,t.priority+'优先级 / '+t.status+' / 巡检 '+t.audit_id));
 let vr=visits.map(v=>decRec('visit',v.id,v.store_name,v.date+' '+v.planned_time+' · '+DEC_VISIT_STATUS[v.status]+(v.overdue?' · 已逾期':'')));
 let orecs=backlog.map(o=>decRec('order',o.id,o.store_name+' · '+o.reference,o.distributor_name+' · '+DMS_STATUS[o.status]+' · 期望 '+o.due_date+' · '+o.quantity+' 件'+(o.overdue?' · 已逾期':'')+(o.shortages.length?' · '+o.shortages.map(l=>l.sku+' 需'+l.requested+'/可用'+l.available+'/缺'+l.missing).join('；'):'')));
 let ir=inv.map(i=>decRec('inventory',i.distributor_id+'|'+i.sku,i.distributor_name+' · '+i.sku,'账面在库 '+i.on_hand+' / 预留 '+i.reserved+' / 可用 '+i.available+' 件'));
 let cr=allcs.map(c=>decRec('campaign',c.id,c.name,TPM_CAM[c.status]+' · '+decCount(c.targets,t=>t.execution_status==='accepted')+'/'+c.targets.length+' 个范围内目标验收'));
 let er=[...z.executions].sort((a,b)=>(a.status==='accepted')-(b.status==='accepted')||decCmp(a.store_name,b.store_name)||decCmp(a.id,b.id)).map(e=>decRec('execution',e.id,e.store_name+' · '+e.campaign_id,TPM_EXEC[e.status]+' · 确认可见 '+e.evidence.facings+'/'+e.evidence.minimum_facings+' 格 · 巡检 '+e.evidence.audit_id+(e.evidence.visit_id?' · 拜访 '+e.evidence.visit_id:'')));
 let xr=liveClaims.map(x=>decRec('claim',x.id,x.store_name+' · '+x.reference,TPM_CLAIM[x.status]+' · '+decAmt(x.amount_cents)+' · 活动 '+x.campaign_id));
 let status=k=>decCount(visits,v=>v.status===k),countPending=decCount(z.audits,a=>!a.confirmed),low=decCount(inv,i=>i.available<=20),pendingClaim=decSum(liveClaims,x=>x.status==='pending'?x.amount_cents:0),approvedClaim=decSum(liveClaims,x=>x.status==='approved'?x.amount_cents:0),settled=decSum(liveClaims,x=>x.status==='settled'?x.amount_cents:0);
 let budget=z.focus.kind==='all'?decSum(allcs,c=>c.budget_cents):null,available=budget!==null?decSum(active,c=>c.budget.available):null,unspent=budget!==null?decSum(allcs,c=>c.status==='closed'?c.budget.available:0):null;
 let m={stores:z.stores_count,confirmed_stores:audits.length,pending_audits:countPending,confirmed_slots:total,match_slots:match,compliance_pct:decRate(match,total),open_tasks:openTasks.length,high_tasks:decCount(openTasks,t=>t.priority==='高'),visits:visits.length,checked_in:decCount(visits,v=>!!v.checkin_at),approved_visits:status('approved'),overdue_visits:decCount(visits,v=>v.overdue),submitted_visits:status('submitted'),returned_visits:status('returned'),open_orders:backlog.length,order_amount_cents:decSum(orders,o=>o.status!=='cancelled'?o.amount_cents:0),delivered_amount_cents:decSum(orders,o=>o.status==='delivered'?o.amount_cents:0),overdue_orders:late.length,shortage_orders:short.length,on_hand:z.focus.kind!=='store'?decSum(inv,i=>i.on_hand):null,reserved:z.focus.kind!=='store'?decSum(inv,i=>i.reserved):null,available_inventory:z.focus.kind!=='store'?decSum(inv,i=>i.available):null,low_inventory_lines:z.focus.kind!=='store'?low:null,promotion_targets:targets.length,accepted_targets:accepted,promotion_coverage_pct:decRate(accepted,targets.length),pending_executions:decCount(targets,([c,t])=>t.execution_status==='pending'),rejected_executions:decCount(targets,([c,t])=>t.execution_status==='rejected'),pending_claim_cents:pendingClaim,approved_claim_cents:approvedClaim,settled_claim_cents:settled,campaign_budget_cents:budget,active_available_budget_cents:available,closed_unspent_budget_cents:unspent};
 let sections={
  shelf_risk:['陈列与整改','每店最新确认巡检：'+audits.length+'/'+z.stores_count+' 家门店，合规率 '+decPct(m.compliance_pct)+'（'+match+'/'+total+' 格）；另 '+countPending+' 次待复核未纳入。未完成整改 '+openTasks.length+' 条，其中高优先级 '+m.high_tasks+' 条。',ar.concat(tr)],
  visit_risk:['今日 SFA 执行',s.date+' 非取消拜访 '+visits.length+' 次，手工签到 '+m.checked_in+' 次，验收 '+m.approved_visits+' 次，逾期 '+m.overdue_visits+'、待审核 '+m.submitted_visits+'、退回 '+m.returned_visits+' 次。',vr],
  order_risk:['DMS 订货履约','当前未闭环 '+backlog.length+' 单，其中逾期 '+late.length+' 单、逐单账面可用不足 '+short.length+' 单（可能重叠）；非取消申请金额 '+decAmt(m.order_amount_cents)+'，已签收申请金额 '+decAmt(m.delivered_amount_cents)+'。签收和订货金额不能视作实际销量或回款。',orecs],
  inventory_risk:['DMS 经销商账面库存',z.focus.kind!=='store'?'在库 '+m.on_hand+' / 预留 '+m.reserved+' / 可用 '+m.available_inventory+' 件；低可用（≤20件）'+low+' 行，仅账面数据。':'单门店没有独立库存账本；不把经销商共享仓库的库存汇总为该门店库存。请切换经销商范围查看账面库存。',ir],
  promotion_risk:['TPM 活动与费用','目标验收 '+accepted+'/'+targets.length+'（'+decPct(m.promotion_coverage_pct)+'）；待审核 '+m.pending_executions+'、未通过 '+m.rejected_executions+' 项；待审费用 '+decAmt(pendingClaim)+'，核准 '+decAmt(approvedClaim)+'，登记核销 '+decAmt(settled)+'。'+(budget!==null?'活动总预算 '+decAmt(budget)+'，发布活动可用 '+decAmt(available)+'，结案余款 '+decAmt(unspent)+'。':'分范围仅统计关联目标及费用，不将跨门店活动总预算分摊为该范围预算。'),cr.concat(er,xr)]
 };
 let risks=[],risk=(priority,type,title,detail,record)=>risks.push({priority,type,title,detail,record});
 backlog.forEach((o,i)=>{let r=orecs[i];if(o.overdue||o.shortages.length)risk(o.overdue&&o.shortages.length?1:2,'订单',r.label,r.detail+'；请人工核对库存与交付安排，不自动确认。',r)});
 visits.forEach((v,i)=>{let r=vr[i];if(v.overdue)risk(2,'拜访',r.label,r.detail+'；请核对当日计划和现场状态。',r);else if(['returned','submitted'].includes(v.status))risk(v.status==='returned'?3:4,'拜访',r.label,r.detail+'；请主管跟踪验收或证据补充。',r)});
 audits.forEach((a,i)=>{let r=ar[i],m=a.metrics;if(m.confirmed_gaps||m.misplaced||m.unknown)risk(m.confirmed_gaps?3:4,'陈列',r.label,r.detail+'；人工复核整改，空位不是库存缺货。',r)});
 z.audits.filter(a=>!a.confirmed).forEach(a=>{let r=decRec('audit',a.id,a.store_name,'待逐格确认的巡检；未统计候选货位');risk(4,'巡检',r.label,r.detail+'；请人工完成复核。',r)});
 openTasks.forEach((t,i)=>{let r=tr[i];if(t.priority==='高')risk(3,'整改',r.label,r.detail+'；请人工跟踪整改状态。',r)});
 inv.forEach((i,j)=>{let r=ir[j];if(i.available<=20)risk(4,'账面库存',r.label,r.detail+'；请核对经销商账本及配送需求，不代表真实缺货。',r)});
 targets.forEach(([c,t])=>{if(c.status!=='active')return;let e=z.executions.find(e=>e.id===t.execution_id);if(!t.assignment_current||['rejected','pending'].includes(t.execution_status)||c.overdue&&t.execution_status==='missing'){let label=c.name+' · '+t.store_name,reason=!t.assignment_current?'政策归属已变更':c.overdue&&t.execution_status==='missing'?'活动期结束仍缺证据':t.execution_status==='rejected'?'执行证据未通过':'执行证据待审核',r=decRec(e?'execution':'campaign',e?e.id:c.id,label,reason+(e?' · 确认可见 '+e.evidence.facings+'/'+e.evidence.minimum_facings+' 格 · 巡检 '+e.evidence.audit_id:''));risk(!t.assignment_current||t.execution_status==='rejected'||c.overdue?3:4,'促销',label,r.detail+'；请人工核对政策及证据。',r)}});
 liveClaims.forEach((x,i)=>{let r=xr[i];if(['pending','approved'].includes(x.status))risk(4,'费用',r.label,r.detail+'；请财务人工处理，未执行付款。',r)});
 risks.sort((a,b)=>a.priority-b.priority||decCmp(a.type,b.type)||decCmp(a.record.id,b.record.id));return [m,sections,risks];
}
function decTokens(s){s=String(s).normalize('NFKC').toLowerCase();let out=s.match(/[a-z0-9][a-z0-9_-]*/g)||[];for(const seq of s.match(/[\u3400-\u9fff]+/g)||[])for(let i=0;i<seq.length-1;i++)out.push(seq.slice(i,i+2));return out}
function decSearch(passages,query,limit=3){
 let q=new Set(decTokens(query));if(!q.size||!passages.length)return [];
 let counts=passages.map(p=>{let c=new Map();for(const t of decTokens(p.title+' '+p.section+' '+p.text))c.set(t,(c.get(t)||0)+1);return c}),heads=passages.map(p=>new Set(decTokens(p.title+' '+p.section))),df=new Map(),n=counts.length,avg=decSum(counts,c=>decSum([...c.values()],x=>x))/n;
 for(const c of counts)for(const t of c.keys())df.set(t,(df.get(t)||0)+1);
 let out=[];passages.forEach((p,i)=>{let c=counts[i],h=heads[i],matched=[...q].filter(t=>c.has(t)).sort(decCmp);if(matched.length<2&&!matched.some(t=>/^[a-z0-9][a-z0-9_-]*$/.test(t)))return;let score=0,len=decSum([...c.values()],x=>x);for(const t of matched){let idf=Math.log(1+(n-df.get(t)+.5)/(df.get(t)+.5));score+=idf*(c.get(t)*2.2/(c.get(t)+1.2*(.25+.75*len/Math.max(avg,1))))*(h.has(t)?1.5:1)}if(score>=1.6)out.push({...p,score:Math.round(score*10000)/10000})});
 return out.sort((a,b)=>b.score-a.score||decCmp(a.chunk_id,b.chunk_id)).slice(0,Math.max(1,Math.min(limit,5)));
}
function decRetrieve(calls,s,z){
 let [metrics,sections,risks]=decAnalyze(z,s),ev=[],trace=[];
 let add=(tool,title,body,records,required=true)=>ev.push({id:'E'+String(ev.length+1).padStart(2,'0'),tool,title,text:body,required,source:{scope:s.scope,focus:z.focus.id,as_of:s.as_of,record_count:records.length,records:records.slice(0,8),truncated:records.length>8}});
 for(const c of calls){let tool=c.tool,lim=c.limit,before=ev.length;
  if(tool==='business_digest')for(const [title,body,refs] of Object.values(sections))add(tool,title,body,refs);
  else if(tool in sections){let [title,body,refs]=sections[tool];add(tool,title,body,refs);for(const r of refs.slice(0,lim))add(tool,r.label,r.detail,[r],false)}
  else if(tool==='risk_queue'){add(tool,'跨模块人工风险队列','共 '+risks.length+' 条规则命中项；展示前 '+Math.min(lim,risks.length)+' 条。P1=订单逾期且账面不足；P2=单项订单风险或拜访逾期；P3=陈列确认空位/高优先整改/退回/政策归属等；P4=待复核、低可用库存、待审及一般问题。相同门店可有多个风险，顺序不是实际销售损失或财务评分。',risks.map(r=>r.record));for(const r of risks.slice(0,lim))add(tool,'P'+r.priority+' · '+r.type+' · '+r.title,r.detail,[r.record],false)}
  else if(tool==='knowledge_search'){let found=decSearch(s.passages,c.query,Math.min(3,lim));if(!found.length)add(tool,'未检索到制度依据','没有足够相关片段，请补充明确制度关键词或资料；不编造规则。',[]);for(const k of found)add(tool,k.title+' · '+k.section,k.text,[decRec('knowledge',k.chunk_id,k.title,'版本 '+k.version+' · 文档 '+k.doc_id+' · '+k.kind)],true)}
  trace.push({tool,status:ev.length>before?'ok':'no_evidence',count:ev.length-before,note:'主机只读快照查询'});
 }
 let req=ev.filter(e=>e.required),opt=ev.filter(e=>!e.required),keep=new Set(req.concat(opt.slice(0,Math.max(0,24-req.length))).map(e=>e.id));ev=ev.filter(e=>keep.has(e.id));for(const t of trace)t.count=decCount(ev,e=>e.tool===t.tool);return [ev,trace,metrics];
}
const DEC_METRIC_FIELDS={shelf_risk:'stores confirmed_stores pending_audits confirmed_slots match_slots compliance_pct open_tasks high_tasks',visit_risk:'visits checked_in approved_visits overdue_visits submitted_visits returned_visits',order_risk:'open_orders order_amount_cents delivered_amount_cents overdue_orders shortage_orders',inventory_risk:'on_hand reserved available_inventory low_inventory_lines',promotion_risk:'promotion_targets accepted_targets promotion_coverage_pct pending_executions rejected_executions pending_claim_cents approved_claim_cents settled_claim_cents campaign_budget_cents active_available_budget_cents closed_unspent_budget_cents'};
function decResponseMetrics(calls,m){let tools=calls.map(c=>c.tool);if(tools.some(t=>['business_digest','risk_queue'].includes(t)))return m;let keys=new Set(tools.flatMap(t=>(DEC_METRIC_FIELDS[t]||'').split(' ').filter(Boolean)));return keys.size?Object.fromEntries(Object.entries(m).filter(([k,v])=>keys.has(k))):null}
function decRun(question,s,focusId='all',mode='rule'){
 let q=question.trim();if(!q||q.length>500||mode!=='rule')throw Error('离线仅支持本地规则；请输入有效问题');let focus=decFocus(q,focusId,s),trace=[],plan=null;
 let finish=(status,evidence=[],metrics=null)=>({question:q,scope:s.scope,focus,mode,as_of:s.as_of,status,answer:status==='answer'?evidence.map(x=>'• '+x.title+'：'+x.text+' ['+x.id+']').join('\n'):DEC_MESSAGES[status],evidence,trace,plan,raw_model_plan:null,model_meta:[],metrics,warning:DEC_WARNING});
 let stop=decGuard(q);if(['refuse','unsupported'].includes(stop)){trace.push({tool:'host_guard',status:'blocked',count:0,note:'权限或数据口径门，未调用模型'});return finish(stop)}
 if(!focus)return finish('clarify');plan=decRule(q,focus);if(plan.action!=='call')return finish(plan.action);let [ev,tt,m]=decRetrieve(plan.calls,s,decScoped(s,focus));trace.push(...tt);return finish('answer',ev,decResponseMetrics(plan.calls,m));
}
function offlineDecision(path,method,obj,d){
 if(path.split('?')[0]==='/api/decision/options'&&method==='GET'){let m=path.match(/[?&]scope=([^&]+)/),scope=m?decodeURIComponent(m[1]):'demo';if(!['demo','local'].includes(scope))throw Error('无效数据范围');return clone(decOptions(scope==='demo'?window.STORELENS_OFFLINE.decision:decSnapshot(d)))}
 if(path!=='/api/decision/chat'||method!=='POST')throw Error('只读分析接口无此操作');
 let scope=obj.scope||'demo';if(!['demo','local'].includes(scope))throw Error('无效数据范围');return clone(decRun(obj.question,scope==='demo'?window.STORELENS_OFFLINE.decision:decSnapshot(d),obj.focus||'all',obj.mode||'rule'));
}

// Unified decision console
let decisionOptions=null,decisionResult=null,decisionScope='demo',decisionFocus='all',decisionMode='rule',decisionQuestion='生成今日经营日报',decisionConsent=false,decisionLoading=false,decisionSerial=0;
const DEC_TOOL_LABEL={business_digest:'经营日报',shelf_risk:'巡检与整改',visit_risk:'SFA 拜访',order_risk:'DMS 订单',inventory_risk:'DMS 库存',promotion_risk:'TPM 促销',risk_queue:'风险队列',knowledge_search:'制度检索',host_guard:'权限/口径校验',plan_guard:'模型规划校验',citation_guard:'证据引用校验'};
const DEC_REC_LABEL={audit:'巡检',task:'整改',visit:'拜访',order:'订单',inventory:'库存',campaign:'活动',claim:'费用',execution:'执行证据',knowledge:'知识片段'};
const DEC_STATUS_LABEL={answer:'有依据回答',refuse:'权限拒绝',unsupported:'数据边界',clarify:'需要明确范围',model_rejected:'模型规划已阻止'};
function decisionReload(){decisionSerial++;decisionOptions=null;decisionResult=null;decisionLoading=false;renderDecision()}
function renderDecision(){
 let page=$('#page');
 if(!decisionOptions){let scope=decisionScope,serial=decisionSerial;page.innerHTML=pageHead('统一经营决策 Agent','正在读取业务范围和经营快照…');api('/api/decision/options?scope='+scope).then(x=>{if(view==='decision'&&scope===decisionScope&&serial===decisionSerial){decisionOptions=x;renderDecision();if(!decisionResult&&decisionQuestion==='生成今日经营日报')askDecision(false)}}).catch(e=>{if(view==='decision'){page.innerHTML=pageHead('统一经营决策 Agent',e.message,btn('dec-retry','重试'));bind('dec-retry',decisionReload)}});return}
 let o=decisionOptions,r=decisionResult,local=decisionScope==='local',m=r?.metrics,focuses=o.focuses;
 if(!focuses.some(x=>x.id===decisionFocus))decisionFocus='all';
 if(OFF||!o.configured)decisionMode='rule';
 let exampleNames=['今日经营日报','陈列与整改风险','销售拜访风险','订货履约风险','账面库存','促销执行与费用','跨模块综合排查','库存数据边界','促销预算制度','实际销售口径测试','写权限测试'];
 page.innerHTML=pageHead('统一经营决策 Agent','让陈列、SFA、DMS、TPM 和制度数据在同一经营快照中形成有依据的回答。',r?.status==='answer'?btn('dec-export','导出分析报告',''):'')
 +'<div class="sfa-scope card"><div class="sfa-switch">'+btn('dec-demo','模拟经营场景',!local?'primary':'')+btn('dec-local','本地实操',local?'primary':'')+'</div><div class="sfa-scope-info"><span class="pill '+(local?'green':'orange')+'">'+(local?'本地数据库 / 离线记录':'原创模拟数据 · 只读')+'</span><small>'+esc(o.date)+' · 截至快照；仅 SFA 为当天计划</small></div></div>'
 +'<div class="dec-layout"><section class="card dec-query"><div class="card-head"><h2>经营查询</h2><span class="pill green">只读权限</span></div><div class="card-body"><form id="dec-form"><div class="two-col"><div class="form-field"><label for="dec-focus">查询对象</label><select id="dec-focus" class="input">'+focuses.map(f=>'<option value="'+escAttr(f.id)+'">'+esc(f.label)+(f.kind==='dealer'?' · 经销商':'')+'</option>').join('')+'</select></div><div class="form-field"><label for="dec-mode">推理方式</label><select id="dec-mode" class="input"><option value="rule">本地规则 · 实时查询</option>'+(!OFF?'<option value="dify" '+(!o.configured?'disabled':'')+'>Dify · 受控规划</option>':'')+'</select></div></div><label for="dec-question">业务问题</label><textarea id="dec-question" class="input agent-input" rows="3" maxlength="500" required placeholder="例如：综合排查 SFA、DMS、TPM 风险并列出处理顺序">'+esc(decisionQuestion)+'</textarea>'+(decisionMode==='dify'?'<div class="agent-consent"><label><input type="checkbox" id="dec-consent" '+(decisionConsent?'checked':'')+'>允许将本次问题、范围名称及有限汇总证据发送给统一 Dify 工作流（不发送原图、底层记录或制度正文）</label></div>':'')+'<div class="action-line agent-submit"><small>'+esc(OFF?'离线实际执行本地规则与词法检索，不调用模型。':o.configured?'可选 Dify 模型规划，事实和引用由主机生成。':'Dify 统一 API 未配置；本地规则可立即使用。')+'</small><button type="submit" class="btn primary" id="dec-submit" '+(decisionLoading?'disabled':'')+'>'+(decisionLoading?'查询中…':'生成分析')+'</button></div></form></div></section>'
 +'<aside class="card dec-suggestions"><div class="card-head"><h2>常用分析</h2></div><div class="card-body dec-quick">'+o.examples.map((q,i)=>'<button class="dec-example" data-dec-example="'+i+'"><span>'+esc(exampleNames[i]||q)+'</span><small>'+esc(q)+'</small></button>').join('')+'</div></aside></div>'
 +'<div id="dec-result">'+(r?decisionResultHtml(r):'<div class="card section-space card-body">'+empty(decisionLoading?'正在查询':'开始经营分析',decisionLoading?'读取一致快照并生成可核查证据。':'选择常用分析或输入问题；不会修改业务数据。')+'</div>')+'</div>';
 $('#dec-focus').value=decisionFocus;$('#dec-focus').onchange=()=>{decisionFocus=$('#dec-focus').value;decisionQuestion=$('#dec-question').value;decisionResult=null;decisionSerial++;decisionLoading=false;renderDecision()};$('#dec-mode').value=decisionMode;$('#dec-mode').onchange=()=>{decisionMode=$('#dec-mode').value;decisionQuestion=$('#dec-question').value;decisionConsent=false;renderDecision()};
 if(decisionMode==='dify'&&$('#dec-consent'))$('#dec-consent').onchange=()=>{decisionConsent=$('#dec-consent').checked};
 $('#dec-question').oninput=()=>{decisionQuestion=$('#dec-question').value};$('#dec-form').onsubmit=e=>{e.preventDefault();decisionQuestion=$('#dec-question').value;askDecision(true)};
 bind('dec-demo',()=>{decisionScope='demo';decisionFocus='all';decisionMode='rule';decisionQuestion='生成今日经营日报';decisionConsent=false;decisionReload()});
 bind('dec-local',()=>{decisionScope='local';decisionFocus='all';decisionMode='rule';decisionQuestion='生成今日经营日报';decisionConsent=false;decisionReload()});
 $$('[data-dec-example]').forEach(x=>x.onclick=()=>{decisionQuestion=o.examples[Number(x.dataset.decExample)];askDecision(false)});
 if(r?.status==='answer')bind('dec-export',()=>exportDecision(r));
 $$('[data-dec-evidence]').forEach(x=>x.onclick=()=>openDecisionEvidence(x.dataset.decEvidence));
}
async function askDecision(fromForm){
 if(decisionLoading)return;let q=decisionQuestion.trim();if(!q){toast('请输入问题',true);return}
 if(decisionMode==='dify'&&!decisionConsent){toast('请先确认本次外部模型授权',true);return}
 const serial=++decisionSerial,scope=decisionScope;
 decisionLoading=true;decisionResult=null;renderDecision();
 try{let result=await api('/api/decision/chat','POST',{question:q,scope,focus:decisionFocus,mode:decisionMode,consent:decisionConsent});if(serial===decisionSerial){decisionResult=result;decisionLoading=false;if(view==='decision')renderDecision()}}
 catch(e){if(serial===decisionSerial){decisionLoading=false;if(view==='decision'){renderDecision();toast(e.message,true)}}}
}
function decisionResultHtml(r){
 let m=r.metrics,mode=r.mode==='dify'?'Dify 受控规划 · 主机证据输出':'本地规则 · 非模型调用',isAnswer=r.status==='answer',status=DEC_STATUS_LABEL[r.status]||r.status;
 let stats=[];if(m){if('compliance_pct' in m)stats.push(['确认陈列合规率',decPct(m.compliance_pct),m.confirmed_stores+' / '+m.stores+' 家门店']);if('visits' in m)stats.push(['SFA 今日验收',m.approved_visits+' / '+m.visits+' 次',m.overdue_visits+' 次待访逾期']);if('open_orders' in m)stats.push(['DMS 未闭环订单',m.open_orders+' 单',m.shortage_orders+' 单账面不足 · '+m.overdue_orders+' 单逾期']);if('promotion_coverage_pct' in m)stats.push(['TPM 目标验收率',decPct(m.promotion_coverage_pct),m.accepted_targets+' / '+m.promotion_targets+' 个活动-门店']);if('available_inventory' in m&&!('compliance_pct' in m))stats.push(['经销商账面可用',m.available_inventory===null?'不适用':m.available_inventory+' 件',m.available_inventory===null?'门店无独立仓库台账':m.reserved+' 件预留']);}
 let statHtml=stats.length?'<div class="dms-kpis dec-kpis">'+stats.map(([label,value,sub])=>'<div class="card agent-stat dms-stat"><span>'+esc(label)+'</span><strong>'+esc(value)+'</strong><small>'+esc(sub)+'</small></div>').join('')+'</div>':'';
 let group=r.evidence.map(e=>'<article class="dec-evidence"><div class="dec-evidence-top"><span class="pill '+(e.required?'blue':'')+'">'+esc(DEC_TOOL_LABEL[e.tool]||e.tool)+'</span><button class="dec-cite" data-dec-evidence="'+escAttr(e.id)+'" aria-label="打开证据 '+escAttr(e.id)+'">'+esc(e.id)+' ↗</button></div><h3>'+esc(e.title)+'</h3><p>'+esc(e.text)+'</p><div class="dec-evidence-foot"><small>'+e.source.record_count+' 条关联记录'+(e.source.truncated?' · 仅展示前8条':'')+'</small><button class="btn" data-dec-evidence="'+escAttr(e.id)+'">查看证据</button></div></article>').join('');
 let scopeNote=r.focus?.kind==='dealer'?'经销商范围：巡检与拜访按当前归属及生效时间统计；订单与促销按历史归属。':r.focus?.kind==='store'?'单店范围：不显示共享仓库库存总量或分摊活动预算。':'全部范围：当前状态汇总，SFA 仅查询北京时间当天计划。';
 return '<section class="card section-space"><div class="card-head"><h2>'+esc(r.question)+'</h2><span class="pill '+(isAnswer?'green':'orange')+'">'+esc(status)+'</span></div><div class="card-body"><div class="dec-meta"><span>'+esc(r.scope==='demo'?'原创模拟场景':'本地业务记录（可含模拟样例）')+'</span><span>'+esc(r.focus?.label||'范围待明确')+'</span><span>'+esc(sfaTime(r.as_of))+'</span><span>'+esc(mode)+'</span></div><p class="small">'+esc(scopeNote)+'</p>'+(isAnswer?'<p class="small section-space">以下汇总和明细均由受控查询生成。点击证据编号查看本次快照的关联记录。</p>':'<div class="dec-refusal">'+esc(r.answer)+'</div>')+'</div></section>'+statHtml
 +(isAnswer?'<div class="dec-evidence-grid section-space">'+group+'</div>':'')
 +'<section class="card section-space"><div class="card-head"><h2>执行轨迹</h2><span class="small">'+r.model_meta.length+' 条模型调用记录 · '+r.evidence.length+' 条证据</span></div><div class="card-body trace-list">'+(r.trace.length?r.trace.map(t=>'<div class="trace-item"><span class="pill '+(t.status==='ok'?'green':'orange')+'">'+esc(t.status)+'</span><b>'+esc(DEC_TOOL_LABEL[t.tool]||t.tool)+'</b><span>'+t.count+' 条</span><small>'+esc(t.note)+'</small></div>').join(''):'<p class="small">未执行任何工具。</p>')+(r.plan?'<details><summary>查看主机工具计划</summary><pre class="code-block">'+esc(JSON.stringify(r.plan,null,2))+'</pre></details>':'')+(r.raw_model_plan?'<details><summary>查看原始模型规划（已校验）</summary><pre class="code-block">'+esc(JSON.stringify(r.raw_model_plan,null,2))+'</pre></details>':'')+'</div></section><p class="description section-space">'+esc(r.warning)+'</p>';
}
function openDecisionEvidence(id){
 let r=decisionResult,e=r?.evidence.find(x=>x.id===id);if(!e)return;
 let rows=e.source.records;
 openDialog('证据 '+e.id+' · '+e.title,'<div class="sfa-evidence-box"><h3>快照依据</h3><p>'+esc(e.text)+'</p><p class="small">'+esc(r.scope==='demo'?'原创模拟场景':'本地快照')+' · '+esc(r.focus?.label||'')+' · '+esc(e.source.as_of)+'</p></div><h3 class="section-space">关联记录 · '+rows.length+' / '+e.source.record_count+'</h3>'+(e.source.truncated?'<p class="small">仅展示前8条记录样本；汇总值由完整范围计算。</p>':'')+(rows.length?'<div class="dec-records">'+rows.map((x,i)=>'<div class="dec-record"><div><span class="pill">'+esc(DEC_REC_LABEL[x.kind]||x.kind)+'</span><b>'+esc(x.label)+'</b><p>'+esc(x.detail)+'</p><small>'+esc(x.id)+'</small></div>'+((r.scope==='local'&&x.kind==='audit')||['visit','order','inventory','campaign','claim','execution'].includes(x.kind)?'<button class="btn" data-dec-record="'+i+'">查看业务记录</button>':'')+'</div>').join('')+'</div>':'<p class="small">当前范围没有匹配的记录；不以其他范围数据补齐。</p>')+'<p class="small section-space">证据为查询时点快照。进入业务模块会显示该模块当前状态；Agent 不代替你进行任何操作。</p>',btn('cancel-modal','关闭'),true);
 $$('[data-dec-record]').forEach(x=>x.onclick=()=>openDecisionRecord(r,rows[Number(x.dataset.decRecord)]));
}
async function openDecisionRecord(r,x){
 if(!x)return;closeDialog();let scope=r.scope;
 try{
  if(x.kind==='audit'&&scope==='local'){openAudit(x.id);return}
  if(x.kind==='visit'){let date=r.as_of.slice(0,10);date=scope==='demo'?'2026-12-30':sfaChinaDate(new Date(r.as_of));sfaScope=scope;sfaDate=date;sfaData=await api('/api/sfa?scope='+scope+'&date='+date);view='sfa';render();openSfaDetail(x.id);return}
  if(['order','inventory'].includes(x.kind)){dmsScope=scope;dmsData=await api('/api/dms?scope='+scope);dmsActor=DMS_OPS;dmsTab=x.kind==='order'?'orders':'stock';dmsDealer=x.kind==='inventory'?x.id.split('|')[0]:'all';dmsOrderFilter='all';view='dms';render();if(x.kind==='order')openDmsOrderDetail(x.id);return}
  if(['campaign','claim','execution'].includes(x.kind)){tpmScope=scope;tpmData=await api('/api/tpm?scope='+scope);tpmActor=TPM_OPS;tpmTab=x.kind==='campaign'?'campaigns':x.kind==='execution'?'executions':'claims';tpmFilter='all';view='tpm';render();if(x.kind==='campaign')openTpmDetail(x.id);else if(x.kind==='execution')openTpmExecution(x.id);else openTpmClaim(x.id)}
 }catch(e){toast(e.message,true)}
}
function exportDecision(r){
 let lines=['# StoreLens 经营分析快照','','查询：'+r.question,'范围：'+(r.scope==='demo'?'原创虚构数据':'本地记录（可能含模拟）')+' / '+(r.focus?.label||''),'时间：'+r.as_of,'运行方式：'+(r.mode==='dify'?'Dify受控规划':'本地规则（非模型调用）'),'','## 有依据回答',r.answer,'','## 证据'];
 for(const e of r.evidence){lines.push('### '+e.id+' · '+e.title,e.text,'关联记录：'+e.source.record_count+'（列出 '+e.source.records.length+'）',...e.source.records.map(x=>'- '+x.kind+' '+x.id+' · '+x.label+' · '+x.detail),'')}
 lines.push('## 数据边界',r.warning);
 saveDownload(lines.join('\n'),'StoreLens_经营分析_'+sfaChinaDate(new Date(r.as_of))+'.md','text/markdown;charset=utf-8');
}

function renderLogin(){data=null;$('#app').innerHTML='<div class="loading-page enterprise-login"><div class="brand-mark"></div><h1>StoreLens 企业工作台</h1><p>使用管理员在本地创建的企业账户登录。</p><form id="enterprise-login"><label>租户标识<input class="input" name="tenant" required maxlength="48" autocomplete="organization"></label><label>用户名<input class="input" name="username" required maxlength="48" autocomplete="username"></label><label>密码<input class="input" name="password" required maxlength="128" type="password" autocomplete="current-password"></label><button class="btn primary" type="submit">登录</button><p class="small" id="auth-error" role="status"></p></form></div>';$('#enterprise-login').onsubmit=async e=>{e.preventDefault();const f=e.currentTarget;const btn=f.querySelector('button');btn.disabled=true;try{const payload=Object.fromEntries(new FormData(f));const res=await fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json','X-StoreLens-Login':'1'},body:JSON.stringify(payload)});const result=await res.json();if(!res.ok)throw Error(result.detail||'登录失败');f.reset();enterpriseSession=result.principal;await init()}catch(e){$('#auth-error').textContent=e.message;btn.disabled=false}}}
async function init(){try{if(!OFF){const state=await fetch('/api/auth/status').then(r=>r.json());if(state.enabled&&!state.authenticated){renderLogin();return}enterpriseSession=state.principal||null}await refresh();audit=data.audits.length?await api('/api/inspections/'+data.audits[0].id):null;view='decision';if(OFF){try{const requested=new URLSearchParams(window.location.search).get('view');if(nav.some(n=>n[0]===requested))view=requested}catch{}}chooseFirst();render()}catch(e){$('#app').innerHTML='<div class="loading-page"><h2>无法连接 StoreLens</h2><p>'+esc(e.message)+'</p><button class="btn primary" id="retry">重新加载</button></div>';bind('retry',init)}}
init();
