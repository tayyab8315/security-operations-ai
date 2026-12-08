import { responseStatus } from './response-status.js';
// Workspace controller; response statuses come from backend evidence metadata.
export function mountSentinel(host,{api,user,company,onView,onLogout}){
const $ = (s,root=host)=>root.querySelector(s);
const escape = v => String(v ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function inlineMarkdown(value){return escape(value).replace(/`([^`]+)`/g,'<code>$1</code>').replace(/\*\*([^*]+)\*\*/g,'<strong>$1</strong>').replace(/__([^_]+)__/g,'<strong>$1</strong>').replace(/\*([^*]+)\*/g,'<em>$1</em>');}
function tableCells(line){return line.trim().replace(/^\||\|$/g,'').split('|').map(cell=>inlineMarkdown(cell.trim()));}
function isTableDivider(line){return /^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$/.test(line);}
function renderMarkdown(value){const lines=String(value??'').replace(/\r\n?/g,'\n').split('\n'),html=[];let i=0;while(i<lines.length){const line=lines[i];if(!line.trim()){i++;continue;}if(/^```/.test(line)){const code=[];for(i++;i<lines.length&&!/^```/.test(lines[i]);i++)code.push(lines[i]);if(i<lines.length)i++;html.push(`<pre class="markdown-code"><code>${escape(code.join('\n'))}</code></pre>`);continue;}if(i+1<lines.length&&line.includes('|')&&isTableDivider(lines[i+1])){const head=tableCells(line);i+=2;const rows=[];while(i<lines.length&&lines[i].includes('|')&&lines[i].trim())rows.push(tableCells(lines[i++]));html.push(`<div class="markdown-table"><table><thead><tr>${head.map(cell=>`<th scope="col">${cell}</th>`).join('')}</tr></thead><tbody>${rows.map(row=>`<tr>${head.map((_,index)=>`<td>${row[index]||''}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`);continue;}const heading=line.match(/^(#{1,3})\s+(.+)$/);if(heading){const level=heading[1].length;html.push(`<h${level}>${inlineMarkdown(heading[2])}</h${level}>`);i++;continue;}const list=line.match(/^\s*[-*+]\s+(.+)$/),ordered=line.match(/^\s*\d+[.)]\s+(.+)$/);if(list||ordered){const tag=ordered?'ol':'ul',items=[];do{const match=ordered?lines[i].match(/^\s*\d+[.)]\s+(.+)$/):lines[i].match(/^\s*[-*+]\s+(.+)$/);if(!match)break;items.push(`<li>${inlineMarkdown(match[1])}</li>`);i++;}while(i<lines.length);html.push(`<${tag}>${items.join('')}</${tag}>`);continue;}const paragraph=[line];for(i++;i<lines.length&&lines[i].trim()&&!/^```/.test(lines[i])&&!/^(#{1,3})\s+/.test(lines[i])&&!/^\s*(?:[-*+]|\d+[.)])\s+/.test(lines[i])&&!(lines[i].includes('|')&&i+1<lines.length&&isTableDivider(lines[i+1]));i++)paragraph.push(lines[i]);html.push(`<p>${paragraph.map(inlineMarkdown).join('<br>')}</p>`);}return html.join('');}
const icons={plus:'M12 5v14M5 12h14',chat:'M21 11.5a8.4 8.4 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.4 8.4 0 0 1-3.8-.9L3 21l1.9-5.7a8.4 8.4 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.4 8.4 0 0 1 3.8-.9H13a8.5 8.5 0 0 1 8 8v.5Z',grid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',database:'M20 6c0 2-3.6 3-8 3s-8-1-8-3 3.6-3 8-3 8 1 8 3ZM4 6v12c0 2 3.6 3 8 3s8-1 8-3V6M4 12c0 2 3.6 3 8 3s8-1 8-3',search:'M21 21l-5-5M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0',shield:'M12 3 3 7v5c0 5 9 9 9 9s9-4 9-9V7l-9-4Z',settings:'m9 3-1 3-3 1-2 3 2 2-1 3 3 3 3-1 2 3 3-1 1-3 3-1 2-3-2-2 1-3-3-3-3 1-2-3H9ZM15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0',help:'M9 9a3 3 0 0 1 6 0c0 2-3 2-3 4M12 17h.01M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0',sun:'M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5 19 19M5 19l1.5-1.5M17.5 6.5 19 5M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0',menu:'M3 6h18M3 12h18M3 18h18','arrow-up':'m6 12 6-6 6 6M12 6v14','arrow-down':'m6 12 6 6 6-6M12 4v14',lock:'M5 11h14v10H5zM8 11V7a4 4 0 0 1 8 0v4',download:'M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5',users:'M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M13 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0M20 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75',pin:'M20 10c0 6-8 12-8 12S4 16 4 10a8 8 0 1 1 16 0ZM15 10a3 3 0 1 1-6 0 3 3 0 0 1 6 0',briefcase:'M3 7h18v14H3zM8 7V3h8v4M3 12c6 4 12 4 18 0M10 12h4',copy:'M8 8h13v13H8zM16 8V3H3v13h5',close:'m6 6 12 12M6 18 18 6',more:'M5 12h.01M12 12h.01M19 12h.01',mic:'M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3ZM5 10v2a7 7 0 0 0 14 0v-2M12 19v3M8 22h8',square:'M6 6h12v12H6z'};
const icon=name=>`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${icons[name]||icons.chat}"/></svg>`;
function hydrateIcons(root=host){root.querySelectorAll('[data-icon]').forEach(el=>el.innerHTML=icon(el.dataset.icon));}
const prompts=JSON.parse($('#data-view')?.dataset.starterQuestions||'[]');
const assistantName=company.assistant_title||'Company Assistant';
// Configured domains are supplied by FastHTML; no database call is needed to render the page.
const domains=JSON.parse($('#data-view')?.dataset.domains||'[]');
const originalDomains=new Set(JSON.parse($('#data-view')?.dataset.starterTables||'[]'));
for(const domain of domains){
 if(originalDomains.has(domain.table))continue;
 const label=domain.table.replaceAll('_',' ');
 prompts.push({category:label,icon:'database',title:`Explore ${label}`,description:domain.description,question:`How many records are in ${domain.table}?`});
}
if($('#prompt-count'))$('#prompt-count').textContent=String(prompts.length);
const prefsKey='completing-flow.preferences.v3.'+company.id+'.'+(user.tenant?.deployment_id||'legacy')+'.'+user.id;
const lifecycle=new AbortController();
const signal=lifecycle.signal;
let disposed=false, loadingHistory=false, opening=false, openVersion=0, historyVersion=0;
let preferences={theme:'dark',showTechnicalDetails:true},chats=[],activeId=null,view='chat',category='All',pending=null,health=null,toastTimer,tableState=new Map();
try{const p=JSON.parse(localStorage.getItem(prefsKey)||'null');if(p){preferences.theme=p.theme==='light'?'light':'dark';preferences.showTechnicalDetails=p.showTechnicalDetails!==false;}}catch{}
document.documentElement.dataset.theme=preferences.theme;
$('#profile-name').textContent=user.email;
$('#profile-role').textContent=user.role;
$('#brand-title').textContent=company.name;
$('#profile-name').title=user.email;
$('.model-chip').firstChild.textContent='';
$('.profile .avatar').textContent=user.email.slice(0,2).toUpperCase();
$('.top-actions .avatar').textContent=user.email.slice(0,2).toUpperCase();
for(const key of ['analysis','benchmark','admin','onboarding']){
  const allowed=key==='analysis'||(user.role==='admin'&&(key!=='onboarding'||company.onboarding_enabled));
  $(`[data-action="${key}"]`).hidden=!allowed;
}
function toast(text){if(disposed)return;$('#toast').textContent=text;$('#toast').hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>{if(!disposed)$('#toast').hidden=true;},4200);}
function persist(){try{localStorage.setItem(prefsKey,JSON.stringify(preferences));}catch{}}
function handleError(e){if(disposed)return;if(e?.status===401){onLogout();return;}toast(e?.message||'Request failed.');}
async function refreshHistory(){
  if(disposed)return;const version=++historyVersion;loadingHistory=true;
  try{const result=await api.listConversations();if(disposed||version!==historyVersion)return;
    const previous=new Map(chats.map(c=>[c.id,c]));
    const serverChats=result.conversations.map(c=>({id:String(c.id),conversationId:c.id,title:c.title||'Untitled',messages:previous.get(String(c.id))?.messages||[],created:Date.parse(c.created_at)||Date.now()}));
    chats=[...chats.filter(c=>!c.conversationId),...serverChats];
    if(activeId&&!chats.some(c=>c.id===activeId)){activeId=null;if(view==='chat')setView('chat');}
    renderHistory();
  }catch(e){handleError(e);}finally{if(version===historyVersion){loadingHistory=false;if(!disposed)syncComposer();}}
}
async function openChat(id){
  if(pending||disposed||loadingHistory)return; const c=chats.find(x=>x.id===id);if(!c)return;
  const version=++openVersion;activeId=id;setView('chat');if(!c.conversationId){opening=false;syncComposer();return;}opening=true;syncComposer();
  try{const result=await api.conversationMessages(c.conversationId);if(disposed||version!==openVersion)return;
    c.messages=result.messages.map(m=>({id:'h-'+m.id,role:m.role,time:Date.parse(m.created_at)||Date.now(),text:m.text,response:m.role==='assistant'?{answer:m.text,route:m.route,status:responseStatus({route:m.route},true),sql:user.role==='admin'?m.sql:null}:undefined}));
    if(activeId===id&&view==='chat')renderMessages();
  }catch(e){if(version===openVersion){activeId=null;setView('chat');handleError(e);}}finally{if(version===openVersion){opening=false;if(!disposed)syncComposer();}}
}
function normalizeFlowResult(raw){const status=responseStatus(raw);const rows=Array.isArray(raw.data)&&['verified','partial'].includes(status)?raw.data:[];return {status,answer:raw.answer,sql:user.role==='admin'&&['verified','partial'].includes(status)?raw.sql:null,columns:rows.length?Object.keys(rows[0]):[],rows,route:raw.route,resolved_question:raw.resolved_question,documents:{sources:(!['error','unavailable','knowledge_not_found'].includes(status)?raw.citations||[]:[]).map(c=>({filename:[c.document_title,c.section,c.page!=null?'Page '+c.page:null].filter(Boolean).join(' · ')}))},debug:user.role==='admin'?{routing:raw.verification,step_outputs:raw.query_details?[{node:'query_details',output:raw.query_details}]:[]}:null};}
const current=()=>chats.find(c=>c.id===activeId);
function card(p,i){return `<button class="prompt-card" data-prompt="${i}"><div class="card-top"><span class="card-icon">${icon(p.icon)}</span><span class="arrow">&#8599;</span></div><strong>${escape(p.title)}</strong><p>${escape(p.description)}</p></button>`;}
$('#prompt-cards').innerHTML=prompts.slice(0,3).map(card).join('');
function renderHistory(){const term=$('#history-search').value.toLowerCase();const matches=chats.filter(c=>(c.title+' '+c.messages.map(m=>m.text||m.response?.answer||'').join(' ')).toLowerCase().includes(term));$('#history').innerHTML=matches.length?matches.map(c=>`<div class="history-row ${c.id===activeId?'selected':''}"><button class="history-open" data-chat="${escape(c.id)}">${icon('chat')}<span>${escape(c.title)}</span></button></div>`).join(''):`<div class="history-empty">${term?'No matching conversations.':'A fresh start.<br>Your conversations will appear here.'}</div>`;}
function setView(next){if(disposed)return;
  const tools=['documents','analysis','benchmark','admin','onboarding'];
  if(['benchmark','admin','onboarding'].includes(next)&&(user.role!=='admin'||(next==='onboarding'&&!company.onboarding_enabled)))return;
  view=next;document.body.classList.remove('menu-open');
  $('#page-label').textContent={chat:'AI assistant',library:'Prompt library',data:'Data explorer',documents:'Upload documents',analysis:'Spreadsheet analysis',benchmark:'Benchmark',admin:'Administration',onboarding:'Company setup'}[view];
  $('.workspace-nav').querySelectorAll('button').forEach(b=>b.classList.toggle('active',b.dataset.action===view));
  $('#welcome').hidden=view!=='chat'||!!current();$('#conversation').hidden=view!=='chat'||!current();$('#library').hidden=view!=='library';$('#data-view').hidden=view!=='data';$('#extra-view').hidden=!tools.includes(view);$('#composer-area').hidden=view!=='chat';
  onView(tools.includes(view)?view:null);
  if(view==='library')renderLibrary();if(view==='data')renderData();if(view==='chat')renderMessages();renderHistory();
}
function newChat(){if(pending){toast('Wait for the current question to finish.');return;}++openVersion;opening=false;activeId=null;$('#question').value='';syncComposer();setView('chat');$('#question').focus();}
const statusNames={verified:'Evidence checks passed',historical:'Saved response',partial:'Partial response',routed:'Resolved question',unavailable:'Data unavailable',ok:'Response ready',clarification_required:'Clarification needed',knowledge_not_found:'Knowledge unavailable',out_of_scope:'Outside data scope',unsafe_request:'Request blocked',error:'Request failed'};
const valueText=v=>v==null?'\u2014':typeof v==='object'?JSON.stringify(v):String(v);

function documentEvidence(data) {
  if (!data) return '';
  const names = [...new Set((data.sources || []).map(source => typeof source === 'string' ? source : source.filename || source.name).filter(Boolean))];
  const matches = data.matches || [];
  const sources = names.length ? `<div class="sources">${icon('grid')} Documents ${names.map(name => `<span class="source-tag">${escape(name)}</span>`).join('')}</div>` : '';
  const evidence = matches.length ? `<details class="detail-block"><summary>Document evidence (${matches.length} passages)</summary>${matches.map(match => `<section class="evidence-passage"><strong>${escape(match.filename || 'Document')} · Chunk ${escape(match.chunk ?? '')}</strong><p dir="auto">${escape(match.text || '')}</p></section>`).join('')}</details>` : '';
  return sources + evidence;
}
function renderMessages(){
  const c=current(); if(!c){$('#messages').replaceChildren();return;}
  $('#conversation-title').textContent=c.title;
  $('#messages').innerHTML=c.messages.map(m=>{
    const assistant=m.role==='assistant',r=m.response||{};
    const text=assistant?(r.clarification_question||r.answer||'No answer was returned.'):m.text;
    const details=assistant&&preferences.showTechnicalDetails;
    return `<article class="message ${assistant?'assistant':'user'}" data-message="${escape(m.id)}">
      <span class="${assistant?'assistant-avatar':'avatar'}">${assistant?'&#10022;':'YO'}</span>
      <div class="message-body"><div class="message-author">${assistant?escape(assistantName):'You'}<time>${escape(new Date(m.time).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'}))}</time>${assistant?`<span class="status-badge ${escape(r.status)}">${escape(statusNames[r.status]||'Response')}</span>`:''}</div>
      <div class="message-text" dir="auto">${assistant?renderMarkdown(text):escape(text)}</div>
      ${details&&Array.isArray(r.columns)&&r.columns.length?`<div class="result-panel" data-table="${escape(m.id)}"></div>${r.truncated?'<p class="view-description">The backend limited these results. Refine your question to see a smaller set.</p>':''}`:''}
      ${details&&r.sql?`<details class="detail-block"><summary>View generated SQL</summary><pre>${escape(r.sql)}</pre><button class="text-button" data-copy-sql="${escape(m.id)}">${icon('copy')}Copy SQL</button></details>`:''}
      ${details?documentEvidence(r.documents):''}
      ${details&&r.route?`<div class="sources">${icon('chat')} Route <span class="source-tag">${escape(r.route)}</span></div>`:''}
      ${details&&r.debug?`<details class="detail-block" data-flow-details="${escape(m.id)}"><summary>View workflow steps and details</summary><div class="workflow-detail-content"></div></details>`:''}
      <div class="message-tools"><button class="text-button" data-copy="${escape(m.id)}">${icon('copy')}Copy</button>${assistant&&['error','partial'].includes(r.status)&&m.question?`<button class="text-button" data-retry="${escape(m.id)}">Retry question</button>`:''}</div>
      </div></article>`;
  }).join('');
  c.messages.forEach(m=>{if($(`[data-table="${m.id}"]`))renderTable(m.id);});
  $('#messages').querySelectorAll('[data-flow-details]').forEach(details=>details.addEventListener('toggle',()=>{
    const host=details.querySelector('.workflow-detail-content');
    if(!details.open||host.dataset.loaded)return;
    const response=findMessage(details.dataset.flowDetails)?.response;
    host.innerHTML=`<p class="view-description">Resolved question: ${escape(response.resolved_question||'')}</p>${(response.debug.step_outputs||[]).map(step=>`<details class="detail-block"><summary>${escape(step.node.replaceAll('_',' '))}</summary><pre>${escape(JSON.stringify(step,null,2))}</pre></details>`).join('')}<details class="detail-block"><summary>Routing details</summary><pre>${escape(JSON.stringify(response.debug.routing??{},null,2))}</pre></details>`;
    host.dataset.loaded='true';
  }));
  $('#thinking').hidden=!(pending&&pending.chatId===activeId);
}

function findMessage(id){return chats.flatMap(c=>c.messages).find(m=>m.id===id);}
function filteredRows(m,state){const rows=Array.isArray(m.response.rows)?m.response.rows:[];return rows.filter(r=>m.response.columns.some(c=>valueText(r[c]).toLowerCase().includes(state.filter.toLowerCase())));}
function renderTable(id,keepFocus=false){const m=findMessage(id),host=$(`[data-table="${id}"]`);if(!m||!host)return;const state=tableState.get(id)||{filter:'',page:0};tableState.set(id,state);const rows=filteredRows(m,state),pages=Math.max(1,Math.ceil(rows.length/10));state.page=Math.min(state.page,pages-1);const columns=m.response.columns;const selection=keepFocus?$('input',host)?.selectionStart:null;host.innerHTML=`<div class="result-toolbar"><strong>Results <span class="status-badge">${rows.length} rows</span></strong><input data-filter="${id}" value="${escape(state.filter)}" placeholder="Filter results&hellip;" aria-label="Filter result rows"><button class="text-button" data-csv="${id}">${icon('download')}CSV</button></div>${rows.length?`<div class="table-scroll"><table><thead><tr>${columns.map(c=>`<th scope="col">${escape(c)}</th>`).join('')}</tr></thead><tbody>${rows.slice(state.page*10,(state.page+1)*10).map(row=>`<tr>${columns.map(c=>`<td title="${escape(valueText(row[c]))}">${escape(valueText(row[c]))}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`:'<div class="empty-results">No rows match this query or filter.</div>'}<div class="table-footer"><span>Page ${state.page+1} of ${pages}</span><div><button class="text-button" data-page="${id}" data-direction="-1" ${state.page===0?'disabled':''}>Previous</button><button class="text-button" data-page="${id}" data-direction="1" ${state.page===pages-1?'disabled':''}>Next</button></div></div>`;if(keepFocus){const input=$('input',host);input.focus();input.setSelectionRange(selection,selection);}}
function renderLibrary(){$('#library').innerHTML=`<span class="eyebrow">THE RIGHT QUESTION CHANGES EVERYTHING</span><h1>A starting point for every insight.</h1><p class="view-description">Make your next question a good one. Choose a prompt, make it your own, and let your data do the talking.</p><div class="category-tabs" role="group" aria-label="Prompt categories">${['All',...new Set(prompts.map(p=>p.category))].map(c=>`<button data-category="${escape(c)}" class="${c===category?'active':''}">${escape(c)}</button>`).join('')}</div><div class="library-grid">${prompts.map((p,i)=>category==='All'||category===p.category?card(p,i):'').join('')}</div><div class="info-box">Prompts are starting points, not precomputed reports. Available fields depend on your indexed database; The assistant may ask for clarification when needed.</div>`;}

async function renderData(){
  $('#data-view').innerHTML=`<span class="eyebrow">CONNECTED SOURCES</span><h1>Your business, in focus.</h1><p class="view-description">Ask about structured records, uploaded documents, or both in the same question.</p><div class="domain-grid">${[
    ['database','Database questions','Retrieve business records, counts and summaries through the existing database workflow.','What company records can you answer questions about?'],
    ['grid','Knowledge documents','Find answers grounded in your uploaded policies, manuals and procedures.','What is our annual leave policy?'],
    ['briefcase','Combined questions','Run database and document questions together and see both answers.','What records and documents can help me understand leave?']
  ].map(([image,title,description,question])=>`<article class="domain-card"><span class="card-icon">${icon(image)}</span><h2>${escape(title)}</h2><p>${escape(description)}</p><button class="text-button" data-question="${escape(question)}">Ask a question &#8599;</button></article>`).join('')}<article class="domain-card"><span class="card-icon">${icon('grid')}</span><h2>Document library</h2><p id="document-status" role="status">Loading the document index…</p><button class="text-button" data-action="documents">Manage documents &#8599;</button></article></div><div class="info-box">This overview describes available workflows. It does not claim live database counts or expose a database schema.</div>`;
  try {
    const data=await api.listDocuments();if(disposed)return;
    const target=$('#document-status');
    if(target)target.textContent=`${data.documents.length} visible documents`;
  } catch(error) { if(disposed)return;const target=$('#document-status');if(target)target.textContent=error.message;handleError(error); }
}

function syncComposer(){const length=$('#question').value.length;$('#char-count').textContent=`${length.toLocaleString()} / 8,000`;$('#send-button').disabled=!!pending||opening||loadingHistory||!$('#question').value.trim();$('#question').style.height='auto';$('#question').style.height=Math.min(140,Math.max(68,$('#question').scrollHeight))+'px';}

let thinkingTimer;
async function ask(question){
  if(disposed||pending||opening||loadingHistory)return;
  question=question.trim();if(!question||question.length>8000)return;
  let c=current();
  if(!c){c={id:crypto.randomUUID(),conversationId:null,title:question.slice(0,58),messages:[],created:Date.now()};chats.unshift(c);activeId=c.id;}
  c.messages.push({id:crypto.randomUUID(),role:'user',text:question,time:Date.now()});
  pending={chatId:c.id,started:Date.now()};
  $('#thinking-title').firstChild.textContent='Working on your request';$('#thinking-detail').textContent='Waiting for the existing backend to return an answer.';
  $('#question').value='';setView('chat');syncComposer();$('#chat-bottom').scrollIntoView({block:'end'});
  thinkingTimer=setInterval(()=>{if(!disposed&&pending)$('#elapsed').textContent=Math.floor((Date.now()-pending.started)/1000)+'s';},1000);
  try{
    const raw=await api.chat(question,c.conversationId??undefined);
    if(disposed)return;
    c.conversationId=raw.conversation_id;c.id=String(raw.conversation_id);activeId=c.id;pending.chatId=c.id;
    c.messages.push({id:crypto.randomUUID(),role:'assistant',response:normalizeFlowResult(raw),question,time:Date.now()});
    await refreshHistory();
  }catch(error){
    if(disposed)return;if(error?.status===401){onLogout();return;}
    c.messages.push({id:crypto.randomUUID(),role:'assistant',time:Date.now(),response:{status:'error',answer:(error.message||'Request failed')+' Refresh your conversation history before retrying if the connection was interrupted.'}});
  }finally{
    clearInterval(thinkingTimer);pending=null;if(!disposed){$('#elapsed').textContent='0s';syncComposer();if(view==='chat') {renderMessages();$('#chat-bottom').scrollIntoView({block:'end'});}renderHistory();}
  }
}
async function checkHealth(){const button=$('#health-pill');try{const res=await fetch('/ready',{signal});const data=await res.json();if(disposed)return;if(!res.ok||data.status!=='ready')throw new Error('Backend dependencies not ready');health={online:true,...data};button.className='health-pill online';$('#health-label').textContent='API ready';}catch(e){if(disposed)return;health={online:false,error:e.message};button.className='health-pill offline';$('#health-label').textContent='Check connection';}}
function modal(title,content,actions=''){$('#modal-content').innerHTML=`<div class="modal-heading"><h2>${escape(title)}</h2><button class="icon-button" data-action="close-modal" aria-label="Close dialog">${icon('close')}</button></div>${content}${actions?`<div class="modal-actions">${actions}</div>`:''}`;if(!$('#modal').open)$('#modal').showModal();}

function settings(){modal('Make yourself at home',`<p class="modal-description">Your connection and preferences, in one place.</p><div class="connection-details"><strong>${health?.online?'API ready':'Backend readiness unavailable'}</strong><br><span>${escape(company.name)}</span><br><span>Readiness does not guarantee model availability or query accuracy.</span></div><button class="secondary-button" data-action="recheck">Check connection</button><label class="settings-row"><span><strong>Light appearance</strong><small>A brighter space for your work.</small></span><input type="checkbox" id="light-setting" ${preferences.theme==='light'?'checked':''}></label><label class="settings-row"><span><strong>Show technical details</strong><small>Show result tables, authorized SQL and sources.</small></span><input type="checkbox" id="technical-details-setting" ${preferences.showTechnicalDetails?'checked':''}></label><p class="modal-description">Conversations are saved by your existing authenticated backend. This interface stores only appearance preferences in the browser.</p>`,`<button class="primary-button" data-action="close-modal">Done</button>`);}
function download(name,text,type){const url=URL.createObjectURL(new Blob([text],{type}));const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
async function copy(text){try{await navigator.clipboard.writeText(text);toast('Copied to clipboard');}catch{toast('Clipboard access is unavailable in this browser.');}}
function exportChat(){const c=current();if(!c)return;download('completing-flow-conversation.json',JSON.stringify({title:c.title,exportedAt:new Date().toISOString(),messages:c.messages},null,2),'application/json');}
function exportCsv(id){const m=findMessage(id);if(!m)return;const rows=filteredRows(m,tableState.get(id)||{filter:''});const cell=value=>{let t=value==null?'':valueText(value);if(/^[\s]*[=+@-]/.test(t))t="'"+t;return '"'+t.replaceAll('"','""')+'"';};const csv=[m.response.columns,...rows.map(r=>m.response.columns.map(c=>r[c]))].map(row=>row.map(cell).join(',')).join('\r\n');download('completing-flow-results.csv','\ufeff'+csv,'text/csv;charset=utf-8');}
host.addEventListener('click',async event=>{const b=event.target.closest('button');if(!b||b.disabled||b.closest('#extra-view'))return;const d=b.dataset;
 if(d.question!==undefined){setView('chat');$('#question').value=d.question;syncComposer();$('#question').focus();return;}
 if(d.prompt!==undefined){setView('chat');$('#question').value=prompts[Number(d.prompt)].question;syncComposer();$('#question').focus();return;}
 if(d.chat){await openChat(d.chat);return;}
 if(d.category){category=d.category;renderLibrary();return;}
 if(d.copy){const m=findMessage(d.copy);if(m)copy(m.role==='user'?m.text:m.response.clarification_question||m.response.answer||'');return;}
 if(d.copySql){const m=findMessage(d.copySql);if(m?.response.sql)copy(m.response.sql);return;}
 if(d.csv){exportCsv(d.csv);return;}if(d.page){const state=tableState.get(d.page);state.page+=Number(d.direction);renderTable(d.page);return;}
 if(d.retry){$('#question').value=findMessage(d.retry).question;syncComposer();$('#question').focus();return;}
 switch(d.action){case'new':newChat();break;case'chat':case'library':case'data':case'documents':case'analysis':case'benchmark':case'admin':case'onboarding':setView(d.action);break;
 case'logout':onLogout();break;case'search':$('#history-search').focus();break;case'menu':document.body.classList.add('menu-open');break;case'close-menu':document.body.classList.remove('menu-open');break;case'theme':preferences.theme=preferences.theme==='dark'?'light':'dark';document.documentElement.dataset.theme=preferences.theme;persist();break;
 case'settings':settings();break;case'close-modal':$('#modal').close();break;case'recheck':b.disabled=true;b.textContent='Checking...';await checkHealth();if(!disposed&&$('#modal').open)settings();break;case'export-chat':exportChat();break;
 case'help':modal('A clearer path to answers',`<p class="modal-description">Ask about database records or uploaded documents. Follow-up context is handled by the existing backend. Authorized SQL and sources appear when the backend returns them. Use the prompt library, result filters and CSV export to explore data.</p><p class="modal-description">Enter sends, Shift + Enter adds a line, Ctrl/Cmd + K starts a new conversation.</p>`,`<button class="primary-button" data-action="close-modal">Got it</button>`);break;}
},{signal});
host.addEventListener('input',event=>{if(event.target.closest('#extra-view'))return;if(event.target.id==='question')syncComposer();if(event.target.id==='history-search')renderHistory();if(event.target.dataset.filter){const id=event.target.dataset.filter;tableState.set(id,{filter:event.target.value,page:0});renderTable(id,true);}},{signal});
host.addEventListener('change',event=>{if(event.target.id==='light-setting'){preferences.theme=event.target.checked?'light':'dark';document.documentElement.dataset.theme=preferences.theme;persist();}if(event.target.id==='technical-details-setting'){preferences.showTechnicalDetails=event.target.checked;persist();renderMessages();}},{signal});
$('#ask-form').addEventListener('submit',e=>{e.preventDefault();ask($('#question').value);},{signal});
$('#question').addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();ask($('#question').value);}},{signal});
document.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){e.preventDefault();if(!$('#modal').open)newChat();}if(e.key==='Escape')document.body.classList.remove('menu-open');},{signal});
$('#modal').addEventListener('click',e=>{if(e.target===$('#modal')){const r=$('#modal').getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)$('#modal').close();}},{signal});
hydrateIcons();setView('chat');syncComposer();checkHealth();refreshHistory();syncComposer();const healthTimer=setInterval(checkHealth,60000);
return ()=>{disposed=true;lifecycle.abort();clearInterval(healthTimer);clearInterval(thinkingTimer);clearTimeout(toastTimer);document.body.classList.remove('menu-open');};

}
