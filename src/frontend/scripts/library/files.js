function libraryLabel(key, fallback) {
  return window.t ? window.t(key) : fallback;
}

function libraryDownloadLink(label, href, downloadName) {
  const link = document.createElement('a');
  link.className = 'download';
  link.href = href || '#';
  link.download = downloadName || '';
  link.textContent = label;
  return link;
}

function libraryOpenCourseButton(docId, chatId) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'download';
  button.textContent = libraryLabel('Open course', 'Open course');
  button.addEventListener('click', () => window.lmsShell?.openCourseForDocument?.(docId, chatId));
  return button;
}

function librarySourceAction(item) {
  if (!item.sourceUrl && !item.id) return null;
  const link = libraryDownloadLink(libraryLabel('Download original', 'Download original'), item.sourceUrl || '#', item.file?.name || '');
  if (!item.sourceUrl) {
    link.addEventListener('click', async event => {
      event.preventDefault();
      try {
        const source = await restoreFile(`${item.id}:source`);
        if (!source) throw new Error(libraryLabel('The saved original is missing from this browser.', 'The saved original is missing from this browser.'));
        const temporary = URL.createObjectURL(source);
        const tempLink = document.createElement('a');
        tempLink.href = temporary;
        tempLink.download = item.file?.name || 'document.pdf';
        tempLink.click();
        setTimeout(() => URL.revokeObjectURL(temporary), 60000);
      } catch (error) { notice.textContent = error.message; errorNotification(error.message); }
    });
  }
  return link;
}

function libraryDeletePdfAction(item) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'download';
  button.textContent = libraryLabel('Delete PDF', 'Delete PDF');
  button.disabled = item.state === 'Processing';
  button.addEventListener('click', async () => {
    if (!window.confirm(libraryLabel('Delete this original PDF? The course and generated resources will be kept.', 'Delete this original PDF? The course and generated resources will be kept.'))) return;
    button.disabled = true;
    try {
      if (item.uploadPromise) await item.uploadPromise;
      await deleteStoredFile(`${item.id}:source`);
      const response = await fetch(`/api/file?id=${encodeURIComponent(item.id)}&kind=source`, { method: 'DELETE' });
      if (!response.ok) throw new Error((await response.json()).error || libraryLabel('Could not delete the PDF.', 'Could not delete the PDF.'));
      const sourceUrl = item.sourceUrl;
      item.sourceUrl = '';
      item.sourceDeleted = true;
      item.sourceUnavailable = true;
      item.file = { name: item.file.name, size: item.file.size, type: item.file.type, lastModified: item.file.lastModified };
      for (const doc of savedDocs) {
        if (sourceUrl && doc.sourceUrl === sourceUrl) doc.sourceUrl = '';
      }
      if (selected === item) {
        updateProcessButton();
        processButton.disabled = true;
      }
      saveWorkspace();
      renderFiles();
      window.lmsShell?.onActiveChatChanged?.();
    } catch (error) {
      button.disabled = false;
      renderFiles();
      window.lmsShell?.onActiveChatChanged?.();
      errorNotification(error.message || libraryLabel('Could not delete the PDF.', 'Could not delete the PDF.'));
    }
  });
  return button;
}

function libraryResultAction(item, label = libraryLabel('Download', 'Download')) {
  if (!item.result) return null;
  const link = libraryDownloadLink(label, item.result.url || '#', item.result.name);
  if (!item.result.url) {
    const downloadSavedResult = async event => {
      event.preventDefault();
      try {
        const result = item.id && await restoreFile(`${item.id}:result`);
        if (!result) throw new Error(libraryLabel('The saved CSV is missing. Process the source file again.', 'The saved CSV is missing. Process the source file again.'));
        item.result.url = URL.createObjectURL(result);
        link.href = item.result.url;
        link.removeEventListener('click', downloadSavedResult);
        link.click();
      } catch (error) {
        item.resultUnavailable = true;
        notice.textContent = error.message;
        errorNotification(error.message);
        renderFiles();
      }
    };
    link.addEventListener('click', downloadSavedResult);
  }
  return link;
}

function libraryLogAction(url) {
  if (!url) return null;
  return libraryDownloadLink(libraryLabel('Download process log', 'Download process log'), url, 'graph-generation.txt');
}

function libraryProcessingAction(item) {
  if (item.sourceUnavailable || !['Ready to process', 'Processing', 'Paused', 'Interrupted — process again', 'Failed'].includes(item.state)) return null;
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'btn';
  button.textContent = window.t({ 'Ready to process': 'Set up', Processing: 'Pause' }[item.state] || 'Resume');
  button.addEventListener('click', async () => {
    if (item.state === 'Processing') {
      button.disabled = true;
      try {
        const response = await fetch(`/api/process/pause?id=${encodeURIComponent(item.jobId || '')}`, { method: 'POST' });
        const body = await response.json();
        if (!response.ok) throw new Error(body.error);
      } catch (error) { button.disabled = false; errorNotification(error.message); }
      return;
    }
    activateChat(item.chatId);
    window.lmsShell?.openCreate?.();
    if (item.state !== 'Ready to process') processButton.click();
  });
  return button;
}

function libraryGraphAction(docId, chatId) {
  if (!docId) return null;
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'btn';
  button.textContent = window.t('Knowledge graph');
  button.addEventListener('click', () => window.lmsShell?.openGraph?.(docId, chatId));
  return button;
}

function libraryRow({ name, iconText, meta, state, category, actions = [], more = [] }) {
  const row = document.createElement('div');
  row.className = 'file-row library-item';
  row.dataset.category = category;
  row.dataset.search = `${name} ${meta} ${state || ''}`;
  const icon = document.createElement('span');
  icon.className = 'file-icon';
  icon.textContent = iconText;
  const info = document.createElement('div');
  info.className = 'file-info';
  const nameNode = document.createElement('div');
  nameNode.className = 'file-name';
  nameNode.textContent = name;
  nameNode.title = name;
  const metaNode = document.createElement('div');
  metaNode.className = 'file-meta';
  metaNode.textContent = meta;
  info.append(nameNode, metaNode);
  row.append(icon, info);
  if (state) {
    const stateNode = document.createElement('span');
    stateNode.className = 'file-state';
    stateNode.textContent = window.t ? window.t(state) : state;
    info.append(stateNode);
  }
  const actionWrap = document.createElement('div');
  actionWrap.className = 'file-actions';
  for (const action of actions) if (action) actionWrap.append(action);
  if (actionWrap.childElementCount) row.append(actionWrap);
  const secondary = more.filter(Boolean);
  if (secondary.length) {
    const details = document.createElement('details');
    details.className = 'file-more';
    const summary = document.createElement('summary');
    summary.textContent = libraryLabel('File actions', 'File actions');
    const links = document.createElement('div');
    links.className = 'file-actions';
    links.append(...secondary);
    details.append(summary, links);
    row.append(details);
  }
  return row;
}

function renderFiles() {
  const uploadsList = Array.isArray(uploads) ? uploads : [];
  const docsList = Array.isArray(savedDocs) ? savedDocs : [];
  const chatsList = Array.isArray(chats) ? chats : [];
  const representedDocs = new Set();
  const addedReports = new Set();
  const rows = [];
  const addReport = (url, meta) => {
    if (!url || addedReports.has(url)) return;
    addedReports.add(url);
    rows.push(libraryRow({
      name: 'quiz.md',
      iconText: 'MD',
      meta,
      category: 'generated',
      actions: [libraryDownloadLink(libraryLabel('Download', 'Download'), url, 'quiz.md')],
    }));
  };
  for (const item of uploadsList) {
    const chat = chatsList.find(entry => entry.id === item.chatId) || null;
    const docId = item.result?.documentId || '';
    const hasPdf = Boolean(!item.sourceDeleted && item.file?.name?.toLowerCase().endsWith('.pdf'));
    if (docId) representedDocs.add(docId);
    if (hasPdf || item.result) {
      const linear = item.result?.mode === 'linear';
      const state = item.sourceUnavailable && !item.result ? 'Source file unavailable'
        : item.resultUnavailable ? 'Result file unavailable'
          : ['Ready to download', 'Graph imported', 'Ready to process'].includes(item.state) ? '' : item.state;
      rows.push(libraryRow({
        name: item.file?.name || item.result?.name || libraryLabel('Document', 'Document'),
        iconText: hasPdf ? 'PDF' : 'CSV',
        meta: hasPdf
          ? `${window.t(chat?.documentKind === 'lecture_notes' ? 'Lecture notes' : 'Textbook')} · ${formatSize(item.file.size || 0)}`
          : window.t(linear ? 'Linear reading path' : 'Knowledge graph'),
        state,
        category: [hasPdf && 'pdf', item.result && 'processed'].filter(Boolean).join(' '),
        actions: [hasPdf && libraryProcessingAction(item), docId && libraryOpenCourseButton(docId, item.chatId), !linear && libraryGraphAction(docId, item.chatId)],
        more: [!item.sourceDeleted && !item.sourceUnavailable && librarySourceAction(item), libraryResultAction(item), libraryLogAction(item.graphLogUrl), hasPdf && libraryDeletePdfAction(item)],
      }));
    }
    addReport(item.quizReport, libraryLabel('Learner assessment · quiz report', 'Learner assessment · quiz report'));
  }
  for (const doc of docsList) {
    if (!representedDocs.has(doc.id)) {
      const isGraph = Boolean(doc.graphDownloadUrl);
      const linear = doc.mode === 'linear';
      const more = [
        doc.sourceUrl ? libraryDownloadLink(libraryLabel('Download original', 'Download original'), doc.sourceUrl, doc.name) : null,
        doc.graphDownloadUrl ? libraryDownloadLink(libraryLabel('Download', 'Download'), doc.graphDownloadUrl, 'imported-graph.csv') : null,
        libraryLogAction(doc.graphLogUrl),
      ];
      rows.push(libraryRow({
        name: doc.name || libraryLabel('Document', 'Document'),
        iconText: isGraph ? 'CSV' : 'PDF',
        meta: window.t(linear ? 'Linear reading path' : 'Knowledge graph'),
        category: 'processed',
        actions: [libraryOpenCourseButton(doc.id, ''), !linear && libraryGraphAction(doc.id, '')],
        more,
      }));
      representedDocs.add(doc.id);
    }
    addReport(doc.quizReport, libraryLabel('Learner assessment · quiz report', 'Learner assessment · quiz report'));
  }
  for (const chat of chatsList) {
    addReport(chat.quizReport, libraryLabel('Learner assessment · quiz report', 'Learner assessment · quiz report'));
    addReport(chat.finalQuizReport, libraryLabel('Final course assessment', 'Final course assessment'));
    if (chat.documentId) {
      const url = `/api/agent/learning-progress?chat_id=${encodeURIComponent(chat.id)}&document_id=${encodeURIComponent(chat.documentId)}`;
      rows.push(libraryRow({ name: 'learning-progress.json', iconText: 'JSON',
        meta: `${libraryLabel('Learning progress', 'Learning progress')} · ${chat.courseName || chat.title || ''}`,
        category: 'generated', actions: [libraryDownloadLink(libraryLabel('Download', 'Download'), url, 'learning-progress.json')] }));
    }
  }
  const total = rows.length;
  count.textContent = window.t ? window.t('{count} files', { count: total }) : `${total} ${total === 1 ? 'file' : 'files'}`;
  fileList.replaceChildren(...rows);
  if (!total) {
    const empty = document.createElement('div');
    empty.className = 'empty-state library-empty';
    empty.textContent = libraryLabel('Your library is empty', 'Your library is empty');
    fileList.append(empty);
  }
  window.lmsShell?.applyLibraryFilter?.();
}
