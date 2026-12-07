import { View, div } from "gpui-kit";
export default class LocalCI extends View {
  render() { return div().size_full().p(8).text_size(11).child("Local CI · unavailable · no observed run evidence"); }
}
