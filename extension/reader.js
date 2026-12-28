function signedInOwner(doc) {
  if (!/^https:\/\/x\.com\/i\/(?:bookmarks|history)\/?(?:[?#].*)?$/.test(doc.location.href)) {
    throw new Error("Open your X bookmarks page first.");
  }

  if (doc.location.pathname.startsWith("/i/history")) {
    const tabs = [...doc.querySelectorAll('main [role="tab"][aria-selected="true"]')];
    if (tabs.length !== 1 || !["Bookmarks", "북마크", "ブックマーク", "书签", "書籤"].includes(tabs[0].innerText.trim())) {
      throw new Error("Select Bookmarks under History.");
    }
  }

  const handles = new Set(
    [...doc.querySelectorAll('a[data-testid="AppTabBar_Profile_Link"]')]
      .filter((link) => link.checkVisibility?.({ visibilityProperty: true }) !== false)
      .map((link) => matchXPath(link, /^\/(\w{1,15})\/?$/)?.[1].toLowerCase()),
  );
  const [handle] = handles;
  if (handles.size !== 1 || !handle) {
    throw new Error("Could not identify the signed-in X account.");
  }

  return "@" + handle;
}

function parseHttps(value) {
  try {
    const url = new URL(value);
    return url.protocol === "https:" && !url.port && !url.username && !url.password ? url : null;
  } catch {
    return null;
  }
}

function matchXPath(link, pattern) {
  const url = parseHttps(link?.href);
  return url?.origin === "https://x.com" ? url.pathname.match(pattern) : null;
}

function readBookmarks(doc) {
  const account = signedInOwner(doc);
  const history = doc.location.pathname.startsWith("/i/history");
  const uniqueHrefs = (urls) => [...new Set(urls.filter(Boolean).map((url) => url.href))];
  const posts = new Map();
  for (const article of doc.querySelectorAll('main article[data-testid="tweet"]')) {
    if (article.parentElement.closest('article, aside, [data-testid="sidebarColumn"]')) continue;

    const findOwn = (selector) =>
      [...article.querySelectorAll(selector)].filter(
        (element) => element.closest('article, div[role="link"]') === article,
      );
    if (history && !findOwn('[data-testid="removeBookmark"]').length) continue;
    const permalink = findOwn("time")[0]?.closest("a[href]");
    const [, author, id] = matchXPath(permalink, /^\/(\w{1,15})\/status\/([1-9]\d{0,18})\/?$/) ?? [];
    if (!id || posts.has(id)) continue;

    const textElement = findOwn('[data-testid="tweetText"]')[0];
    const links = [...(textElement?.querySelectorAll("a[href]") ?? [])];
    const images = findOwn('[data-testid="tweetPhoto"] img')
      .map((image) => parseHttps(image.src))
      .filter((url) => url?.origin === "https://pbs.twimg.com" && /^\/media\/./.test(url.pathname));

    posts.set(id, {
      url: `https://x.com/${author}/status/${id}`,
      text: textElement?.innerText?.trim() || "",
      links: uniqueHrefs(links.map((link) => parseHttps(link.href)).filter((u) => u?.hostname !== "x.com")),
      images: uniqueHrefs(images),
    });
  }
  return { account, posts: [...posts.values()] };
}

function saveCapture(account, posts) {
  const json = JSON.stringify({ format: "bmxv-capture-1", account, posts });
  const url = URL.createObjectURL(new Blob([json], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "bmxv-bookmarks.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
