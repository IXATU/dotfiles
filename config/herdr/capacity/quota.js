// Original IXATU code; no third-party Usage Bar source. Explicit --quota opt-in.
import { View } from "gpui-kit";
import { h_flex } from "gpui-base";
import { exec, checking } from "herdr";

export default class Quota extends View {
  init(_props, cx) {
    this.text = "Codex: unavailable · Cursor: unavailable · Claude: unavailable";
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
        if (r.code !== 0) throw new Error("collector unavailable");
        const q = JSON.parse(r.stdout).codex;
        const chips = ["primary", "secondary"].map(name => {
          const w = q[name];
          return w?.status === "available"
            ? `${Math.round((100 - w.used_percent) * 10) / 10}% left/${w.window_minutes === 300 ? "5h" : w.window_minutes === 10080 ? "7d" : `${w.window_minutes}m`} · reset ${Math.ceil(w.resets_in_seconds / 60)}m`
            : `${name}: ${w?.status ?? q.status}`;
        });
        this.text = `Codex ${chips.join(" | ")} · age ${q.age_seconds ?? "?"}s · Cursor: unavailable · Claude: unavailable`;
      } catch { this.text = "Codex: unavailable · Cursor: unavailable · Claude: unavailable"; }
      finally { this.busy = false; cx.notify(); }
    });
  }
  render() {
    return h_flex().size_full().items_center().px(12).text_size(11).child(this.text);
  }
}
