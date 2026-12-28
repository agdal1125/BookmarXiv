// No persistent site access. The toolbar click grants access to this tab only.
chrome.action.onClicked.addListener(async (tab) => {
  if (!/^https:\/\/x\.com\/i\/(?:bookmarks|history)\/?(?:[?#].*)?$/.test(tab.url || "")) {
    await chrome.action.setBadgeText({ tabId: tab.id, text: "X?" });
    return;
  }
  await chrome.action.setBadgeText({ tabId: tab.id, text: "" });
  await chrome.scripting.executeScript({
    target: { tabId: tab.id }, files: ["reader.js", "panel.js"],
  });
});
