(() => {
  const dialog = document.getElementById('resource-discovery-dialog');
  const open = document.getElementById('resource-discovery-open');
  const close = document.getElementById('resource-discovery-close');
  const retry = document.getElementById('resource-discovery-retry');
  const results = document.getElementById('resource-discovery-results');
  let requestNumber = 0;

  function paragraph(text, className = '') {
    const node = document.createElement('p');
    node.className = className;
    node.textContent = text;
    return node;
  }

  async function search() {
    const chat = activeChat();
    if (!chat?.documentId) return;
    const current = ++requestNumber;
    retry.disabled = true;
    results.replaceChildren(paragraph(window.t('Searching for resources…')));
    try {
      const data = await roadmapRequest('discover_resources', { language: window.uiLanguage || 'en' }, chat);
      if (current !== requestNumber) return;
      results.replaceChildren();
      if (!data.sources?.length) {
        results.append(paragraph(window.t('No resources were found. Try again later.')));
        return;
      }
      results.append(paragraph(data.summary || window.t('The agent overview is unavailable; these are the public search results.')));
      const list = document.createElement('ul');
      list.className = 'resource-list';
      for (const source of data.sources) {
        let url;
        try { url = new URL(source.url); } catch { continue; }
        if (url.protocol !== 'https:' || !['openlibrary.org', 'en.wikipedia.org'].includes(url.hostname)) continue;
        const item = document.createElement('li');
        const link = document.createElement('a');
        link.href = url.href;
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
        link.textContent = source.title;
        item.append(link);
        const labels = [window.t(source.kind === 'book' ? 'Book' : 'Article')];
        if (source.level === 'same') labels.push(window.t('Similar level'));
        if (source.level === 'next') labels.push(window.t('More advanced'));
        item.append(paragraph(labels.join(' · '), 'resource-detail'));
        if (source.detail) item.append(paragraph(source.detail, 'resource-detail'));
        if (source.reason) item.append(paragraph(source.reason));
        list.append(item);
      }
      results.append(list);
    } catch {
      if (current === requestNumber) results.replaceChildren(paragraph(window.t('Could not search for resources. Please try again.')));
    } finally {
      if (current === requestNumber) retry.disabled = false;
    }
  }

  open.addEventListener('click', () => { dialog.showModal(); void search(); });
  close.addEventListener('click', () => dialog.close());
  retry.addEventListener('click', () => { void search(); });
  dialog.addEventListener('close', () => { requestNumber += 1; retry.disabled = false; open.focus(); });
})();
