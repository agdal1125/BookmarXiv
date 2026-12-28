// Run with Node and jsdom on a synthetic page. Never signs in to X.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const { JSDOM } = require("jsdom");
const script = name => fs.readFileSync("extension/" + name, "utf8");
const html = (id = 100) => '<article data-testid="tweet">' +
  '<a href="/author/status/' + id + '?s=10"><time>Yesterday</time></a>' +
  '<div data-testid="tweetText">Hello 세계 <a href="https://example.com/reference">see</a>' +
  '<a href="https://name:secret@host.com/">bad</a></div>' +
  '<div data-testid="tweetPhoto"><img src="https://pbs.twimg.com/media/FAKE.png?format=png"></div>' +
  '<div role="link"><a href="/quote/status/567"><time>Yesterday</time></a>' +
  '<div data-testid="tweetText">quoted</div></div><button data-testid="removeBookmark"></button></article>';
const start = '<nav><a href="/Reader" data-testid="AppTabBar_Profile_Link">Reader</a></nav>' +
  '<main><a role="tab" aria-selected="true">Bookmarks</a><section>' + html() + html() + '</section></main>';

function prepare(url) {
  const w = new JSDOM(start, { url, runScripts: "outside-only", pretendToBeVisual: true }).window;
  Object.defineProperty(w.HTMLElement.prototype, "innerText", { get() { return this.textContent; } });
  w.eval(script("reader.js"));
  return w;
}

assert.deepEqual(JSON.parse(script("manifest.json")).permissions.sort(), ["activeTab", "scripting"]);
for (const url of ["https://x.com/home", "https://other.example/i/bookmarks", "https://x.com/i/likes"]) {
  const w = prepare(url);
  assert.throws(() => w.readBookmarks(w.document));
  w.close();
}
const classic = prepare("https://x.com/i/bookmarks");
assert.equal(classic.readBookmarks(classic.document).posts.length, 1);
classic.close();

const w = prepare("https://x.com/i/history");
const doc = w.document;
const tab = doc.querySelector('[role="tab"]');
const section = doc.querySelector("section");
for (const locale of ["Bookmarks", "북마크", "ブックマーク", "书签"]) {
  tab.textContent = locale;
  const capture = w.readBookmarks(doc);
  assert.equal(capture.account, "@reader");
  assert.equal(capture.posts.length, 1);
  const [post] = capture.posts;
  assert.equal(post.url, "https://x.com/author/status/100");
  assert.ok(!post.text.includes("quoted") && post.text.includes("세계"));
  assert.deepEqual([...post.links], ["https://example.com/reference"]);
  assert.equal(post.images.length, 1);
  assert.ok(!JSON.stringify(capture).includes("secret"));
}
tab.textContent = "Likes";
assert.throws(() => w.readBookmarks(doc));
tab.textContent = "Bookmarks";
section.innerHTML = html(900).replace("removeBookmark", "bookmark");
assert.equal(w.readBookmarks(doc).posts.length, 0);
section.innerHTML = html();
let tick, saved, scrolls = 0;
w.setInterval = callback => { tick = callback; return 1; };
w.clearInterval = () => { tick = null; };
w.scrollBy = () => ++scrolls;
w.Blob = class {
  constructor(parts, options) {
    assert.equal(options.type, "application/json");
    saved = JSON.parse(parts.join(""));
  }
};
w.URL.createObjectURL = () => "blob:local";
w.URL.revokeObjectURL = () => {};
let filename;
w.HTMLAnchorElement.prototype.click = function () { filename = this.download; };
function open() {
  w.eval(script("panel.js"));
  const root = doc.getElementById("bmxv-panel").shadowRoot;
  return id => root.getElementById(id);
}
const button = open();
assert.equal(button("lang").value, "ko");
assert.equal(button("auto").checked, false);
assert.equal(tick, undefined);
for (const [code, label] of Object.entries({ ko: "저장", en: "Save", ja: "保存", zh: "保存" })) {
  button("lang").value = code;
  button("lang").dispatchEvent(new w.Event("change"));
  assert.equal(button("save").textContent, label);
}
button("start").click();
section.innerHTML = html(101) + html();
tick();
assert.ok(button("progress").textContent.endsWith("2"));
assert.equal(scrolls, 0);
button("auto").click();
for (let i = 0; i < 32; ++i) tick();
assert.ok(scrolls > 0 && scrolls < 6 && !button("auto").checked);
button("save").click();
assert.equal(filename, "bmxv-bookmarks.json");
assert.equal(saved.format, "bmxv-capture-1");
assert.equal(saved.account, "@reader");
assert.equal(saved.posts.length, 2);
assert.equal(doc.getElementById("bmxv-panel"), null);
assert.equal(tick, null);
for (const change of [() => tab.textContent = "Likes", () => doc.querySelector("nav a").href = "/other"]) {
  tab.textContent = "Bookmarks";
  const controls = open();
  controls("start").click();
  change();
  tick();
  assert.equal(tick, null);
  assert.ok(controls("save").disabled && !controls("progress").textContent);
  controls("close").click();
}
w.close();
if (process.argv.includes("--export")) process.stdout.write(JSON.stringify(saved));
else console.log("Extension tests passed");
