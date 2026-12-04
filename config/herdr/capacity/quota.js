// IXATU local quota and authentication status. No provider credential files.
import { View, div } from "gpui-kit";
import { h_flex, v_flex } from "gpui-base";
import { exec, checking } from "herdr";

const BLUE = "#60a5fa";
const label = (w) => w.cycle_label ?? (w.window_minutes === 300 ? "5h" : w.window_minutes === 10080 ? "7d" : `${w.window_minutes}m`);
const reset = (w) => {
  if (w.reset_label) return w.reset_label;
  const m = Math.ceil(w.resets_in_seconds / 60);
  return m >= 1440 ? `${Math.floor(m / 1440)}d ${Math.floor(m % 1440 / 60)}h` : `${Math.floor(m / 60)}h ${m % 60}m`;
};
function meter(w) {
  const known = typeof w.used_percent === "number" && Number.isFinite(w.used_percent);
  const last = w.status === "stale";
  const left = known ? Math.round((100 - w.used_percent) * 10) / 10 : 0;
  const color = last ? "#94a3b8" : BLUE;
  return v_flex().gap(2).flex_none().w(92)
    .child(h_flex().items_center().justify_between().text_size(10).child(label(w) + (last && known ? " · last" : "")).child(div().text_color(color).font_semibold().child(known ? `${left}%` : "—")))
    .child(div().h(4).w_full().rounded(2).bg("#64748b44").child(div().h_full().rounded(2).w(`${left}%`).bg(color)))
    .child(div().text_size(9).text_color("#94a3b8").child(known ? `reset ${reset(w)}` : "renewed · refresh"));
}
function provider(name, q) {
  q = q ?? {};
  const windows = [q.primary, q.secondary].filter(w => w?.status === "available" || (name !== "Cursor" && w?.status === "stale" && w.window_minutes));
  const status = q.status === "stale" ? (name === "Cursor" ? "stale · awaiting refresh" : "stale · refresh on use") : q.authenticated === true ? name === "Claude" ? "connected · awaiting usage" : "connected · quota unavailable" : q.authenticated === false ? "sign in" : "quota unavailable";
  return h_flex().h(40).px(8).gap(8).items_center().rounded(5).border_1().border_color("#64748b44")
    .child(div().text_size(11).font_semibold().child(name))
    .children(windows.length ? windows.map(meter) : [div().text_size(10).text_color(q.authenticated === true ? BLUE : "#94a3b8").child(status)]);
}
export default class Quota extends View {
  init(_props, cx) {
    this.data = {};
    if (checking()) return;
    this.refresh(cx);
    cx.timer.every(60000, cx => this.refresh(cx));
  }
  refresh(cx) {
    if (this.busy) return;
    this.busy = true;
    cx.spawn(async cx => {
      try {
        const r = await exec("python3", [@COLLECTOR@], { on: @WSL_MACHINE@ });
        this.data = r.code === 0 ? JSON.parse(r.stdout) : {};
      } catch { this.data = {}; }
      finally { this.busy = false; cx.notify(); }
    });
  }
  render() {
    return h_flex().size_full().items_center().px(8).gap(6).overflow_hidden()
      .child(provider("Codex", this.data.codex))
      .child(provider("Cursor", this.data.cursor))
      .child(provider("Claude", this.data.claude));
  }
}
