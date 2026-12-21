// marked.min.js is loaded via <script> tag (UMD bundle).
const marked = globalThis.marked;

if (marked) {
  marked.setOptions({ gfm: true, breaks: false });
}

export { marked };
export default marked;