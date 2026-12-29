(() => {
  const dialog = document.getElementById('resource-discovery-dialog');
  const open = document.getElementById('resource-discovery-open');
  const close = document.getElementById('resource-discovery-close');
  const retry = document.getElementById('resource-discovery-retry');
  const results = document.getElementById('resource-discovery-results');
  let requestNumber = 0;
  let displayedData = null;
  let displayedKey = '';

  function paragraph(text, className = '') {
    const node = document.createElement('p');
    node.className = className;
    node.textContent = text;
    return node;
  }

  function render(data, chat) {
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
        const controls = document.createElement('div');
        controls.className = 'resource-attach';
        const label = document.createElement('label');
        label.textContent = window.t('Related atom');
        const select = document.createElement('select');
        const placeholder = document.createElement('option');
        placeholder.value = ''; placeholder.textContent = window.t('Choose an atom');
        select.append(placeholder);
        for (const atom of data.atoms || []) {
          const option = document.createElement('option');
          option.value = atom.node_id; option.textContent = atom.title; select.append(option);
        }
        if ((data.atoms || []).some(atom => atom.node_id === source.atom_id)) select.value = source.atom_id;
        label.append(select);
        const add = document.createElement('button');
        add.type = 'button'; add.className = 'btn'; add.textContent = window.t('Add to knowledge graph');
        add.disabled = !select.value;
        const status = document.createElement('span');
        status.setAttribute('role', 'status');
        select.addEventListener('change', () => { add.disabled = !select.value; status.textContent = ''; });
        add.addEventListener('click', async () => {
          add.disabled = true;
          try {
            const response = await roadmapRequest('add_graph_resource', { node_id: select.value,
              resource: { title: source.title, url: url.href, kind: source.kind, detail: source.detail } }, chat);
            status.textContent = window.t(response.added ? 'Added to the knowledge graph.' : 'Already added to this atom.');
          } catch (error) {
            status.textContent = window.t('Could not add this resource. Please try again.');
            add.disabled = false;
          }
        });
        controls.append(label, add, status); item.append(controls);
        list.append(item);
      }
      results.append(list);
  }

  async function search(force = false) {
    const chat = activeChat();
    if (!chat?.documentId) return;
    const key = JSON.stringify([chat.id, chat.documentId]);
    if (displayedKey !== key) displayedData = null;
    const previous = displayedData;
    const current = ++requestNumber;
    retry.disabled = true;
    results.replaceChildren(paragraph(window.t('Searching for resources…')));
    try {
      const data = await roadmapRequest('discover_resources', { language: window.uiLanguage || 'en', force }, chat);
      if (current !== requestNumber) return;
      displayedData = data;
      displayedKey = key;
      render(data, chat);
    } catch {
      if (current === requestNumber) {
        if (previous) {
          render(previous, chat);
          results.prepend(paragraph(window.t('Could not rework resources. The previous results were kept.')));
        } else {
          results.replaceChildren(paragraph(window.t('Could not search for resources. Please try again.')));
        }
      }
    } finally {
      if (current === requestNumber) retry.disabled = false;
    }
  }

  open.addEventListener('click', () => { dialog.showModal(); void search(); });
  close.addEventListener('click', () => dialog.close());
  retry.addEventListener('click', () => {
    if (window.confirm(window.t('Rework resources? The previous discovered resources will be replaced. Resources already added to the knowledge graph will be kept.'))) void search(true);
  });
  dialog.addEventListener('close', () => { requestNumber += 1; retry.disabled = false; open.focus(); });
})();
