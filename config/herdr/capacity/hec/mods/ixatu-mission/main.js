// IXATU Mission Control: read-only GitHub Projects, issues, milestones and PRs.
import { View, div } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { spaces, checking, exec, theme } from "herdr";
const PROJECTS={"ixatu/dotfiles":3,"ixatu/ixatu-operations":4,"ixatu/devx":5,"ixatu/energy-billing-automation":2};
const color=(s,t)=>/done|closed|merged/i.test(s)?t.ansi2:/review/i.test(s)?t.ansi3:/progress/i.test(s)?t.ansi4:t.muted;
const milestone=x=>typeof x==="string"?x:x?.title??"";
const date=x=>x?String(x).slice(0,10):"";
export default class Mission extends View {
 init(_p,cx){this.serial=0;this.message="Select a repository space";this.filter=null;this.expanded={};this.key="";if(checking())return;this.refresh(cx);cx.timer.every(1000,cx=>{const s=spaces().find(s=>s.active);if((s?.id??"")!==this.key)this.refresh(cx);});}
 refresh(cx){
  const s=spaces().find(s=>s.active),serial=++this.serial;
  if(this.key!==(s?.id??"")){this.filter=null;this.expanded={};}
  this.key=s?.id??"";this.data=null;this.message="Reading GitHub…";cx.notify();
  if(!s?.folder||s.machine!==@WSL_MACHINE@){this.message="Select a WSL repository space";cx.notify();return;}
  cx.spawn(async cx=>{try{
   const opts={on:@WSL_MACHINE@,cwd:s.folder,timeout:25000};
   const read=async args=>{const r=await exec("gh",args,opts);if(r.code!==0)throw Error("GitHub read unavailable");return JSON.parse(r.stdout);};
   const repo=await read(["repo","view","--json","nameWithOwner"]);const name=repo.nameWithOwner;
   if(!/^IXATU\/[A-Za-z0-9_.-]+$/i.test(name))throw Error("Not an IXATU repository");
   const id=PROJECTS[name.toLowerCase()];
   const results=await Promise.allSettled([
    read(["api","repos/"+name+"/milestones?state=open&per_page=100"]),
    read(["issue","list","--repo",name,"--state","open","--limit","200","--json","number,title,state,labels,milestone,assignees,url,updatedAt"]),
    read(["pr","list","--repo",name,"--state","open","--limit","100","--json","number,title,state,isDraft,reviewDecision,url,updatedAt"]),
    id?read(["project","item-list",String(id),"--owner","IXATU","--limit","500","--format","json"]):Promise.resolve(null),
    id?read(["project","field-list",String(id),"--owner","IXATU","--format","json"]):Promise.resolve(null)
   ]);
   if(serial!==this.serial)return;
   const val=i=>results[i].status==="fulfilled"?results[i].value:null;
   const board=val(3),fields=val(4),statuses=fields?.fields?.find(x=>x.name==="Status")?.options?.map(x=>x.name)??[];
   const items=board?.items?.filter(x=>x.content?.type==="DraftIssue"||x.content?.type==="Draft"||String(x.content?.repository??x.repository??"").replace(/^https:\/\/github.com\//i,"").toLowerCase()===name.toLowerCase())??[];
   this.data={name,id,board,items,statuses,milestones:val(0),issues:val(1),prs:val(2)};this.message="Native gh identity · read-only";this.at=Date.now();
  }catch(e){if(serial===this.serial)this.message=e.message;}finally{cx.notify();}});
 }
 open(url,cx){if(!/^https:\/\/github\.com\/(?:IXATU\/[A-Za-z0-9_.-]+(?:\/(?:issues|pull|milestone)\/\d+)?|orgs\/IXATU\/projects\/\d+)$/i.test(url??""))return;cx.spawn(async cx=>{await exec("powershell.exe",["-NoProfile","-NonInteractive","-Command","Start-Process '"+url+"'"],{on:null,timeout:5000}).catch(()=>null);});}
 render(){
  const t=theme(),d=this.data;
  const small=s=>div().text_size(11).text_color(t.muted).child(s);
  const title=s=>div().text_size(15).font_semibold().child(s);
  const button=(id,label,fn)=>div().id(id).px(9).py(6).rounded(5).bg(t.surface).text_color(t.accent).cursor_pointer().hover(x=>x.bg(t.hover)).on_click(fn).child(label);
  const section=s=>div().pt(8).text_size(12).font_semibold().text_color(t.muted).child(s.toUpperCase());
  const card=()=>v_flex().min_w(0).gap(6).p(9).rounded(6).bg(t.surface).border(1).border_color(t.border);
  const body=v_flex().size_full().min_h(0).p(14).gap(10).overflow_y_scrollbar().text_color(t.foreground);
  body.child(h_flex().items_center().gap(8).child(div().flex_1().text_size(22).font_semibold().child("Mission Control")).child(button("mission-refresh","Refresh",(_,cx)=>this.refresh(cx))));
  body.child(small((d?.name?d.name+" · ":"")+this.message+(d?" · "+new Date(this.at).toLocaleTimeString():"")));
  if(!d)return body;
  const count=(label,n)=>card().flex_1().child(small(label)).child(div().text_size(25).font_semibold().child(n==null?"—":String(n)));
  body.child(h_flex().gap(8).child(count("Open issues",d.issues?.length)).child(count("Open PRs",d.prs?.length)).child(count("Milestones",d.milestones?.length)).child(count("Project cards",d.board?d.items.length:null)));
  body.child(h_flex().items_center().child(div().flex_1().child(section("01 · Milestones"))).child(button("all-milestones",this.filter?"Clear filter":"All milestones",(_,cx)=>{this.filter=null;cx.notify();})));
  if(d.milestones===null)body.child(small("Milestones unavailable"));
  else if(!d.milestones.length)body.child(card().child("No open milestones"));
  else { let pair=h_flex().gap(8); for(const [mi,m] of d.milestones.entries()){
   const total=m.open_issues+m.closed_issues,pct=total?Math.round(100*m.closed_issues/total):0;
   pair.child(card().flex_1().id("milestone-"+m.number).cursor_pointer().on_click((_,cx)=>{this.filter=this.filter===m.title?null:m.title;cx.notify();}).child(h_flex().items_center().gap(8).child(div().flex_1().font_semibold().child((this.filter===m.title?"✓ ":"")+m.title)).child(div().text_color(t.ansi2).child(pct+"%"))).child(div().h(6).rounded(3).bg(t.border).child(div().h_full().rounded(3).bg(t.ansi2).w(pct+"%"))).child(small(m.closed_issues+" closed · "+m.open_issues+" open"+(m.due_on?" · due "+date(m.due_on):" · no due date"))));
   if(mi%2===1||mi===d.milestones.length-1){body.child(pair);pair=h_flex().gap(8);}
  }}
  body.child(h_flex().items_center().gap(5).child(div().flex_1().child(section("02 · Project Kanban"))).when(Boolean(d.id),el=>el.child(button("github-project","GitHub ↗",(_,cx)=>this.open("https://github.com/orgs/IXATU/projects/"+d.id,cx)))));
  const matches=x=>!this.filter||milestone(x.milestone)===this.filter;
  const issueCard=(x,key)=>{const c=x.content??x, url=c.url;const titleText=x.title??c.title??"Untitled";return card().id(key).gap(4).when(Boolean(url),el=>el.cursor_pointer().hover(v=>v.bg(t.hover)).on_click((_,cx)=>this.open(url,cx))).child(small(c.number?"#"+c.number+(c.type==="PullRequest"?" · PR":""):c.type?.startsWith("Draft")?"Draft · planning":"Planning card")).child(div().text_size(12).child(titleText)).when(Boolean(x.assignees?.length),el=>el.child(small(x.assignees.map(a=>typeof a==="string"?a:a.login).filter(Boolean).join(", ")))).when(Boolean(milestone(x.milestone)),el=>el.child(small(milestone(x.milestone))));};
  if(d.board){
   const items=d.items.filter(matches), statuses=[...d.statuses,...new Set(items.map(x=>x.status??"No status").filter(s=>!d.statuses.includes(s)))];
   body.child(small("GitHub Projects #"+d.id+" · "+items.length+" cards"+(this.filter?" · "+this.filter:"")+(d.board.totalCount>d.board.items.length?" · limited to 500":"")));
   const columns=h_flex().gap(6).items_start();
   for(const status of statuses){
    const cards=items.filter(x=>(x.status??"No status")===status),limit=this.expanded[status]?cards.length:/done/i.test(status)?4:8;
    const col=v_flex().flex_1().min_w(0).gap(5).p(5).rounded(6).bg(t.background).border(1).border_color(t.border).child(div().h(3).rounded(2).bg(color(status,t))).child(h_flex().items_center().gap(4).child(div().flex_1().text_size(11).font_semibold().child(status)).child(small(String(cards.length))));
    const sorted=/done/i.test(status)?[...cards].reverse():cards;
    for(const [i,x] of sorted.slice(0,limit).entries())col.child(issueCard(x,"board-"+status+"-"+i));
    if(!cards.length)col.child(small("—"));
    if(cards.length>limit||this.expanded[status])col.child(button("more-"+status,this.expanded[status]?"Show less":"+"+(cards.length-limit)+" more",(_,cx)=>{this.expanded[status]=!this.expanded[status];cx.notify();}));
    columns.child(col);
   }
   body.child(columns);
  }else body.child(card().child(d.id?"GitHub Project unavailable":"No GitHub Project mapped for this repository").child(small("Repository issues below · no workflow statuses inferred")));
  const linked=new Set(d.items.filter(x=>x.content?.type==="Issue").map(x=>x.content.number));
  const other=d.issues?.filter(x=>!linked.has(x.number)&&matches(x))??[];
  body.child(section(d.board?"03 · Open issues outside Project":"03 · Open repository issues"));
  if(d.issues===null)body.child(small("Issues unavailable"));else if(!other.length)body.child(small("No additional open issues"));else for(const x of other)body.child(issueCard(x,"issue-"+x.number));
  body.child(section("04 · Pull requests"));
  if(d.prs===null)body.child(small("Pull requests unavailable"));else if(!d.prs.length)body.child(card().child("No open pull requests"));else for(const x of d.prs)body.child(card().id("pr-"+x.number).cursor_pointer().on_click((_,cx)=>this.open(x.url,cx)).child(h_flex().gap(8).child(div().text_color(t.accent).child("#"+x.number)).child(div().flex_1().child(x.title))).child(small(x.isDraft?"Draft":x.reviewDecision||"Open")));
  return body.child(small("Read-only · repository limits: 200 issues, 100 PRs and milestones · use GitHub for complete history"));
 }
}
