(() => {
  if (document.getElementById("bmxv-panel")) return;
  const languages = {
    ko: ["한국어", "X의 사전 서면 허가가 있을 때만 수집하세요. 북마크 탭에서 스크롤한 글을 이 기기에 저장합니다.", "수집 시작", "자동 스크롤", "저장", "닫기", "모은 북마크", "계정과 북마크 화면을 확인하고 다시 여세요.", "새 글이 보이지 않아 멈췄습니다. 저장 전 목록을 확인하세요."],
    en: ["English", "Collect only with prior written permission from X. Scroll in Bookmarks and save posts on this device.", "Start", "Auto-scroll", "Save", "Close", "Collected", "Check your account and reopen on the bookmarks page.", "Paused after no new posts appeared. Check coverage before saving."],
    ja: ["日本語", "Xの書面による事前許可がある場合のみ収集してください。ブックマークで表示した投稿をこの端末に保存します。", "収集を開始", "自動スクロール", "保存", "閉じる", "収集した件数", "アカウントとブックマーク画面を確認し、再度開いてください。", "新しい投稿が表示されないため停止しました。保存前に範囲を確認してください。"],
    zh: ["简体中文", "请仅在获得 X 事先书面许可后采集。在书签中滚动浏览，帖子只保存在本机。", "开始采集", "自动滚动", "保存", "关闭", "已采集", "请核对账号并在书签页重新打开。", "没有新帖子，已暂停。请在保存前检查范围。"],
  };
  const host = document.createElement("aside");
  host.id = "bmxv-panel";
  const root = host.attachShadow({ mode: "open" });
  const element = (parent, tag, id, text = "") => {
    const el = document.createElement(tag);
    el.id = id;
    el.textContent = text;
    parent.appendChild(el);
    return el;
  };
  element(root, "style", "style", `
    :host {all:initial;position:fixed;right:16px;bottom:22px;z-index:2147483647;color-scheme:light}
    section {width:min(295px,calc(100vw - 72px));padding:18px;border-radius:16px;background:#fff;
      box-shadow:0 8px 48px #14224338;border:1px solid #d7dde4;font:14px/1.5 system-ui;color:#172537}
    header, footer {display:flex;align-items:center;gap:8px} header {justify-content:space-between}
    strong {font-size:18px;letter-spacing:-.6px} p {margin:12px 0;color:#425266;overflow-wrap:anywhere}
    output {display:block;margin:10px 0;font-weight:650;color:#006b59;font-variant-numeric:tabular-nums}
    button, select {border-radius:9px;font:inherit;border:1px solid #cfdae3;background:white;color:inherit;
      padding:7px 10px;cursor:pointer} select{padding:4px 6px} footer {margin-top:14px}
    #save,#start {background:#046c5a;color:white;border:0;flex:1;font-weight:650}
    button:disabled {opacity:.5;cursor:default} :focus-visible{outline:3px solid #2581e3;outline-offset:2px}
    input {accent-color:#046c5a} label {display:flex;align-items:center;gap:6px} [hidden]{display:none}
  `);
  const panel = element(root, "section", "panel");
  const header = element(panel, "header", "top");
  element(header, "strong", "title", "BookmarXiv");
  const lang = element(header, "select", "lang");
  lang.setAttribute("aria-label", "언어 / Language / 言語 / 语言");
  for (const [code, labels] of Object.entries(languages)) {
    element(lang, "option", code, labels[0]).value = code;
  }
  const notice = element(panel, "p", "notice");
  const status = element(panel, "output", "progress");
  const label = element(panel, "label", "scroll");
  const auto = element(label, "input", "auto");
  auto.type = "checkbox";
  const caption = element(label, "span", "caption");
  const footer = element(panel, "footer", "actions");
  const start = element(footer, "button", "start");
  const save = element(footer, "button", "save");
  const close = element(footer, "button", "close");
  const posts = new Map();
  let owner, running = false, message = 1, idle = 0, timer;
  function render() {
    const copy = languages[lang.value];
    panel.lang = lang.value;
    notice.textContent = copy[message];
    status.textContent = owner ? owner + " · " + copy[6] + " " + posts.size : "";
    start.textContent = copy[2];
    start.hidden = running || !owner;
    caption.textContent = copy[3];
    label.hidden = !owner;
    save.textContent = copy[4];
    save.hidden = !running;
    save.disabled = !posts.size;
    close.textContent = copy[5];
  }
  function stop() {
    clearInterval(timer);
    posts.clear();
    window.removeEventListener("pagehide", stop);
    host.remove();
  }
  function collect() {
    const before = posts.size;
    try {
      const scan = readBookmarks(document);
      if (scan.account !== owner) throw new Error();
      for (const post of scan.posts) posts.set(post.url.split("/").pop(), post);
    } catch {
      clearInterval(timer);
      posts.clear();
      owner = null;
      message = 7;
      running = false;
    }
    if (!owner || posts.size !== before) render();
  }
  lang.onchange = render;
  start.onclick = () => {
    running = true;
    render();
    collect();
    if (!running) return;
    let previous = posts.size, tick = 0;
    timer = setInterval(() => {
      if (!host.isConnected) return stop();
      if (document.hidden) return;
      collect();
      if (!running || !auto.checked || ++tick % 6) return;
      idle = previous === posts.size ? idle + 1 : 0;
      previous = posts.size;
      if (idle >= 4) {
        auto.checked = false;
        message = 8;
        render();
      } else {
        window.scrollBy(0, Math.floor(innerHeight * 0.7));
      }
    }, 300);
  };
  auto.onchange = () => { idle = 0; message = 1; render(); };
  close.onclick = stop;
  save.onclick = () => {
    collect();
    if (!owner || !posts.size) return;
    saveCapture(owner, [...posts.values()]);
    stop();
  };
  try { owner = signedInOwner(document); } catch { message = 7; }
  render();
  document.body.appendChild(host);
  window.addEventListener("pagehide", stop, { once: true });
  lang.focus();
})();
