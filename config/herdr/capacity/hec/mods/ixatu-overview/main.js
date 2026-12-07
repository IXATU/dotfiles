// Metro: native space topology + bounded read-only git worktree discovery.
import { View, div } from "gpui-kit";
import { h_flex, v_flex } from "gpui-base";
import { spaces, agents, panes, props, run, theme, exec, checking, layout } from "herdr";
const basename=p=>p?.split(/[\\/]/).filter(Boolean).at(-1)??"";
const normalize=p=>String(p??"").replace(/\/$/,"");
const find=(n,id)=>n?.id===id?n:(n?.children??[]).map(c=>find(c,id)).find(Boolean);
function parseWorktrees(text){
 return text.trim().split(/\n\s*\n/).filter(Boolean).map((block,i)=>{
  const lines=block.split("\n"),get=key=>lines.find(x=>x.startsWith(key+" "))?.slice(key.length+1);
  return {path:get("worktree"),branch:get("branch")?.replace(/^refs\/heads\//,"")??(lines.includes("detached")?"detached HEAD":"unknown"),main:i===0,prunable:lines.some(x=>x.startsWith("prunable")),locked:lines.some(x=>x.startsWith("locked"))};
 }).filter(x=>x.path);
}
export default class Overview extends View {
 init(_p,cx){this.repos={};this.signature="";this.busy=false;this.at=null;if(checking()||props()?.role==="navigation")return;this.refresh(cx);cx.timer.every(15000,cx=>{const key=this.key();if(key!==this.signature)this.refresh(cx);});}
 key(){return spaces().filter(s=>s.machine===@WSL_MACHINE@&&s.folder).map(s=>s.id+":"+s.folder).join("|");}
 refresh(cx){
  if(this.busy)return;this.busy=true;this.signature=this.key();cx.notify();
  const candidates=spaces().filter(s=>s.machine===@WSL_MACHINE@&&s.folder);
  cx.spawn(async cx=>{try{
   const next={};
   for(const s of candidates){next[s.id]=null;for(let attempt=0;attempt<2;attempt++){try{const r=await exec("git",["worktree","list","--porcelain"],{cwd:s.folder,on:@WSL_MACHINE@,timeout:4000});if(r.code===0){next[s.id]=parseWorktrees(r.stdout);break;}if(/not a git repository/i.test(r.stderr??"")){next[s.id]=[];break;}}catch{}if(!attempt)await cx.sleep(600);}}
   this.repos=next;this.at=Date.now();
  }finally{this.busy=false;cx.notify();}});
 }
 go(tab){run("tab.select",{id:tab.id});run("layout.select",{stack:"view",child:"main"});}
 openTree(s,w){if(w.prunable)return;const existing=spaces().flatMap(x=>x.tabs).find(t=>panes().some(p=>p.tab===t.id&&normalize(p.cwd)===normalize(w.path)));if(existing){this.go(existing);return;}const same=spaces().find(x=>x.machine===s.machine&&normalize(x.folder)===normalize(w.path));if(same){run("tab.new",{space:same.id,folder:w.path,name:w.main?"Shell":basename(w.path)});run("layout.select",{stack:"view",child:"main"});return;}
 const tab=s.tabs.find(t=>panes().some(p=>p.tab===t.id&&normalize(p.cwd)===normalize(w.path)));
 if(tab){this.go(tab);return;}
 run("tab.new",{space:s.id,folder:w.path,name:basename(w.path)||"Worktree"});run("layout.select",{stack:"view",child:"main"});}
 render(){
  const t=theme(),all=spaces(),fleet=agents(),current=all.find(s=>s.active);
  const small=s=>div().text_size(11).text_color(t.muted).child(s);
  const button=(id,label,fn,selected=false)=>div().id(id).px(9).py(6).rounded(5).bg(selected?t.selected:t.surface).text_color(selected?t.foreground:t.accent).cursor_pointer().hover(x=>x.bg(t.hover)).on_click(fn).child(label);
  if(props()?.role==="navigation"){const active=find(layout(),"view")?.active;return h_flex().size_full().px(10).gap(7).items_center().child(button("home","⌂ Home",()=>run("layout.select",{stack:"view",child:"overview"}),active==="overview")).child(button("back","← Back",()=>run("layout.select",{stack:"view",child:active==="overview"?"main":"overview"}))).child(button("terminal","Terminal",()=>run("layout.select",{stack:"view",child:"main"}),active==="main")).child(div().flex_1()).child(small(current?.name??"No active space"));}
  const repos=new Map(),plain=[];
  for(const s of all){const rows=this.repos[s.id];if(rows?.length){const k=rows[0].path;if(!repos.has(k))repos.set(k,{s,rows,spaces:[]});const group=repos.get(k);group.spaces.push(s);if(normalize(s.folder)===normalize(k))group.s=s;}else plain.push(s);}
  const trees=[...repos.values()].flatMap(r=>r.rows.filter(w=>!w.main));
  const card=()=>v_flex().min_w(0).gap(8).p(12).rounded(7).bg(t.surface).border(1).border_color(t.border);
  const metric=(label,n)=>card().flex_1().child(small(label)).child(div().text_size(24).font_semibold().child(String(n)));
  const body=v_flex().size_full().min_h(0).p(14).gap(10).overflow_y_scrollbar().text_color(t.foreground);
  body.child(h_flex().items_center().gap(8).child(div().flex_1().text_size(22).font_semibold().child("Metro · Workspace topology")).child(button("refresh",this.busy?"Reading…":"Refresh",(_,cx)=>this.refresh(cx))));
  body.child(small("Native Herdr spaces + git worktrees · "+(this.at?new Date(this.at).toLocaleTimeString():"Collecting…")));
  body.child(h_flex().gap(7).child(metric("Spaces",all.length)).child(metric("Repositories",this.at?repos.size:"—")).child(metric("Worktrees",this.at?trees.length:"—")).child(metric("Tabs",all.reduce((n,s)=>n+s.tabs.length,0))));
  const section=s=>div().pt(8).font_semibold().text_size(12).text_color(t.muted).child(s.toUpperCase());
  const tabRow=(s,tab)=>{const a=fleet.filter(x=>x.tab===tab.id),on=tab.active&&s.active;return h_flex().id("tab-"+tab.id).gap(6).items_center().px(8).py(5).rounded(4).bg(on?t.selected:t.background).cursor_pointer().hover(x=>x.bg(t.hover)).on_click(()=>this.go(tab)).child(div().size(6).rounded(3).bg(a.length?t.accent:t.muted)).child(div().flex_1().min_w(0).truncate().child(tab.name||"Shell")).child(small(a.length?a.map(x=>x.status).join(", "):"Terminal"));};
  body.child(section("01 · Repositories & worktrees"));
  for(const {s,rows,spaces:members} of repos.values()){
   const active=members.some(x=>x.active), c=card().id("repo-"+s.id).border_color(active?t.accent:t.border);
   c.child(h_flex().items_center().gap(8).child(div().size(9).rounded(3).bg(active?t.accent:t.dim)).child(div().flex_1().font_semibold().text_size(16).child(s.name)).child(small(rows.length+" checkouts")));
   c.child(small(basename(rows[0].path)+" · "+members.reduce((n,x)=>n+x.tabs.length,0)+" tabs"));
   for(const w of rows){
    const same=all.filter(x=>x.machine===s.machine&&normalize(x.folder)===normalize(w.path));
    const links=members.flatMap(x=>x.tabs.map(tab=>({s:x,tab}))).filter(({s:x,tab})=>panes().some(p=>p.tab===tab.id&&normalize(p.cwd)===normalize(w.path))||(same.some(y=>y.id===x.id)&&!panes().some(p=>p.tab===tab.id&&p.cwd)));
    const block=v_flex().gap(4).p(8).rounded(5).bg(t.background).border(1).border_color(t.border);
    block.child(h_flex().items_center().gap(7).child(div().size(7).rounded(3).bg(w.main?t.ansi2:t.ansi4)).child(div().flex_1().min_w(0).font_semibold().truncate().tooltip(w.path).child(w.main?"Main checkout":basename(w.path))).child(small(w.prunable?"Prunable":w.locked?"Locked":links.length?"Open":"No linked tab")));
    block.child(h_flex().items_center().gap(6).child(div().flex_1().min_w(0).text_size(12).text_color(t.muted).truncate().tooltip(w.branch).child(w.branch)).when(!w.prunable,el=>el.child(button("open-"+w.path,links.length?"Show":"Open shell",()=>this.openTree(s,w)))));
    for(const x of links)block.child(tabRow(x.s,x.tab));
    c.child(block);
   }
   const unmatched=members.flatMap(x=>x.tabs.map(tab=>({s:x,tab}))).filter(({tab})=>!rows.some(w=>panes().some(p=>p.tab===tab.id&&normalize(p.cwd)===normalize(w.path))));
   if(unmatched.length){c.child(small("Other tabs · checkout not resolved"));for(const x of unmatched)c.child(tabRow(x.s,x.tab));}
   body.child(c);
  }
  if(!repos.size)body.child(small(this.busy?"Reading repositories…":"No repository worktree information available"));
  body.child(section("02 · Other spaces"));
  for(const s of plain){const c=card().id("plain-"+s.id).child(div().font_semibold().child(s.name)).child(small((s.machine??"Windows")+" · "+s.tabs.length+" tabs"+(s.machine===@WSL_MACHINE@?(this.repos[s.id]===null?" · Git topology unavailable":this.repos[s.id]?.length===0?" · Not a Git repository":" · Git discovery pending"):"")));for(const tab of s.tabs)c.child(tabRow(s,tab));body.child(c);}
  return body.child(small("Read-only discovery · opens an ordinary shell only on request · no agents launched"));
 }
}
