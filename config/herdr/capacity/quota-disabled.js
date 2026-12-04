// Original IXATU status row. Local Codex session reading is separately opt-in.
import { View } from "gpui-kit";
import { h_flex } from "gpui-base";
export default class Quota extends View {
  render() {
    return h_flex().size_full().items_center().px(12).text_size(11)
      .child("Codex: local quota disabled · Cursor: unavailable · Claude: unavailable");
  }
}
