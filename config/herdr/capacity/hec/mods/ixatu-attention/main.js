// T3 attention strip, adapted from the WSK v1.2.0 attention-summary concept.
// Native Inbox owns search, snooze, settle and navigation; no duplicate agent model.
import { View, div } from "gpui-kit";
import { h_flex, v_flex } from "gpui-base";
import { agents, spaces, theme, layout, run, props } from "herdr";
const find=(n,id)=>n?.id===id?n:(n?.children??[]).map(c=>find(c,id)).find(Boolean);
const states=[["Needs you","blocked"],["Done · unread","done"],["Working","working"],["Idle","idle"]];
export default class Attention extends View {
 render(){
  const t=theme(),all=agents(),projects=spaces(),active=projects.find(s=>s.active),tab=active?.tabs.find(x=>x.active);
  const attention=all.filter(a=>["blocked","done"].includes(a.status)).sort((a,b)=>Number(b.status==="blocked")-Number(a.status==="blocked")||(a.since??Infinity)-(b.since??Infinity));
  const selected=all.find(a=>a.focused);
  const small=s=>div().text_size(11).text_color(t.muted).child(s);
  const button=(id,label,fn,on=false,enabled=true)=>{const el=div().id(id).px(9).py(6).rounded(5).border(1).border_color(on?t.accent:t.border).bg(on?t.selected:t.surface).text_color(enabled?t.foreground:t.dim).child(label);return enabled?el.cursor_pointer().hover(x=>x.bg(t.hover)).on_click(fn):el;};
  const go=a=>{if(a)run("agent.focus",{terminal:a.address});};
  if(props()?.role==="workspace")return h_flex().size_full().px(12).gap(8).items_center().bg(t.surface).child(div().font_semibold().child("Selected workspace")).child(div().flex_1().min_w(0).truncate().text_color(t.muted).child([active?.name,tab?.name].filter(Boolean).join(" / "))).child(small(selected?"Agent · "+selected.status:"No focused agent"));
  const inbox=find(layout(),"sidebar-lists")?.active==="inbox";
  const mode=child=>()=>run("layout.select",{stack:"sidebar-lists",child});
  const colors={blocked:t.blocked??t.ansi3,done:t.done??t.ansi2,working:t.working??t.ansi4,idle:t.muted};
  return v_flex().size_full().px(13).py(9).gap(8).bg(t.chrome).border_b(1).border_color(t.border)
   .child(h_flex().items_center().gap(8).child(div().flex_1().text_size(20).font_semibold().child("Agent Inbox")).child(small("Human attention")))
   .child(small(projects.length+" spaces · "+all.length+" reporting agents"))
   .child(h_flex().gap(6).children(states.map(([label,status])=>{const n=all.filter(a=>a.status===status).length;return v_flex().flex_1().min_w(0).p(8).gap(3).rounded(6).border(1).border_color(t.border).bg(t.background).child(div().text_size(11).text_color(t.muted).truncate().child(label)).child(div().text_size(23).font_semibold().text_color(n?colors[status]:t.dim).child(String(n)));})))
   .child(h_flex().gap(6).items_center().child(button("inbox","Inbox",mode("inbox"),inbox)).child(button("projects","Projects",mode("lists"),!inbox)).child(button("next-attention","Next attention",()=>{const i=attention.findIndex(a=>a.focused);go(attention[(i+1)%attention.length]);},false,attention.length>0)).child(div().flex_1()))
   .child(div().text_size(12).text_color(attention.length?colors[attention[0].status]:t.muted).child(!all.length?"No agents reporting · open a project or start an agent from Capacity.":attention.length?attention.length+" agent(s) need attention · blocked first, then unread completions.":"No pending blocked or unread agents."));
 }
}
