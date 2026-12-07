// Graphs retain upstream helpers; provider quotas come exclusively from ixatu-quota.
import { image, div } from "gpui-kit";
export const agentIcon = (agent, size) => image(`icons/${agent === "codex" ? "codex" : "claude"}.svg`).w(size).h(size).flex_none();
export function publishLimits(_snapshot) {}
export default class Glance {
  init() {}
  render() { return div().child("Use IXATU quota for provider availability"); }
}
