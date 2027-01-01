function createKnowledgeGraphViewer(hostId, captionId, dialogId) {
  const fa = {
    'Search nodes': 'جستجوی گره‌ها', 'All types': 'همه انواع', 'Topics': 'موضوع‌ها', 'Atoms': 'اتم‌ها',
    'All statuses': 'همه وضعیت‌ها', 'Not started': 'شروع نشده', 'In progress': 'در حال یادگیری',
    'Complete': 'تکمیل شده', 'Needs review': 'نیازمند مرور', 'Full graph': 'کل گراف',
    'Topic subgraph': 'زیرگراف موضوع', 'Atom connections': 'ارتباطات اتم',
    'Topic structure': 'ساختار موضوعی', 'Dependency layout': 'چیدمان پیش‌نیازها', 'Focused atom': 'نمای متمرکز اتم',
    'Prerequisites': 'پیش‌نیازها', 'Candidate prerequisites': 'پیش‌نیازهای پیشنهادی',
    'Containment': 'عضویت در موضوع', 'Zoom in': 'بزرگ‌نمایی', 'Zoom out': 'کوچک‌نمایی',
    'Fit': 'نمایش کامل', 'Center selected': 'تمرکز روی انتخاب', 'Show more': 'نمایش بیشتر',
    'Selected': 'انتخاب‌شده', 'Direct prerequisite': 'پیش‌نیاز مستقیم', 'Direct dependent': 'وابسته مستقیم',
    'Topic': 'موضوع', 'Atom': 'اتم', 'Select a node to see its details.': 'برای مشاهده جزئیات، یک گره را انتخاب کنید.',
    'Resource': 'منبع', 'Resources': 'منابع', 'Related resources': 'منابع مرتبط', 'Open resource': 'باز کردن منبع',
    'Learning objective': 'هدف یادگیری', 'Chapter in learning plan': 'فصل در برنامه یادگیری',
    'Status': 'وضعیت', 'Assessment score': 'نمره ارزیابی', 'Mastery': 'تسلط', 'Not available': 'در دسترس نیست',
    'Availability': 'دسترسی', 'Available': 'در دسترس', 'Outside the learning plan': 'خارج از برنامه یادگیری',
    'Locked by course progression or onboarding': 'به دلیل روند دوره یا آغاز دوره قفل است',
    'Complete the active placement step first': 'ابتدا مرحله ارزیابی سطح را تکمیل کنید',
    'Direct prerequisites': 'پیش‌نیازهای مستقیم', 'Direct dependents': 'وابسته‌های مستقیم',
    'None': 'ندارد', 'Source references': 'ارجاع‌های منبع', 'Show prerequisite chain': 'نمایش زنجیره پیش‌نیاز',
    'Open lesson': 'باز کردن درس', 'Return to course': 'بازگشت به دوره',
    'Candidate': 'پیشنهادی', 'Active in learning path': 'فعال در مسیر یادگیری',
    'Unmet active prerequisites': 'پیش‌نیازهای فعال تکمیل‌نشده',
    'Prerequisites are informative; course locks follow the learning plan.': 'پیش‌نیازها اطلاعاتی هستند؛ قفل‌ها از برنامه یادگیری پیروی می‌کنند.',
    'No matching nodes.': 'گره منطبق یافت نشد.', 'Loading knowledge graph…': 'در حال بارگذاری گراف دانش…',
    'The graph could not be loaded.': 'گراف بارگذاری نشد.', 'Retry': 'تلاش دوباره',
    'Drag to pan; scroll to zoom.': 'برای جابه‌جایی بکشید و برای تغییر بزرگ‌نمایی پیمایش کنید.',
    'Choose a processed document first.': 'ابتدا یک سند پردازش‌شده انتخاب کنید.',
    'Graph controls': 'کنترل‌های گراف',
    'Choose a topic or atom first.': 'ابتدا یک موضوع یا اتم انتخاب کنید.',
    'Showing {shown} of {total} nodes': 'نمایش {shown} از {total} گره',
    'Not assessed': 'ارزیابی نشده', 'Unspecified': 'نامشخص', 'Loading…': 'در حال بارگذاری…',
    'Taught': 'آموزش دیده', 'Testing': 'در حال ارزیابی', 'Mastered': 'فراگرفته‌شده', 'Developing': 'در حال پیشرفت',
    'This graph contains a dependency cycle.': 'این گراف دارای چرخه پیش‌نیاز است.',
    'Some relationships have invalid endpoints and cannot be displayed.': 'برخی ارتباطات به گره‌های نامعتبر متصل‌اند و قابل نمایش نیستند.',
    'Layout could not be calculated.': 'چیدمان گراف محاسبه نشد.',
    'Some links could not be routed safely.': 'مسیر برخی ارتباطات به‌خوبی قابل ترسیم نیست.',
  };
  const tr = (key, vars = {}) => {
    let value = document.documentElement.lang === 'fa' ? (fa[key] || key) : key;
    for (const [name, replacement] of Object.entries(vars)) value = value.replace(`{${name}}`, replacement);
    return value;
  };
  const state = { graph: null, key: '', selected: null, mode: 'full', query: '', type: 'all', status: 'all',
    relations: new Set(['IN_TOPIC', 'PREREQUISITE_OF', 'CANDIDATE_PREREQUISITE_OF', 'RESOURCE_FOR']), chain: false, limit: 80, zoom: 1, serial: 0 };
  const ns = 'http://www.w3.org/2000/svg';
  const element = (tag, className, value) => {
    const item = document.createElement(tag);
    if (className) item.className = className;
    if (value != null) item.textContent = value;
    return item;
  };
  const svgElement = (tag, attrs = {}) => {
    const item = document.createElementNS(ns, tag);
    for (const [key, value] of Object.entries(attrs)) item.setAttribute(key, String(value));
    return item;
  };
  function button(label, action) {
    const item = element('button', 'btn', tr(label));
    item.type = 'button'; item.addEventListener('click', action); return item;
  }
  const controlIcons = {
    'Zoom in': 'M5 12h14M12 5v14',
    'Zoom out': 'M5 12h14',
    'Fit': 'M8 4H4v4m12-4h4v4M4 16v4h4m12-4v4h-4',
    'Center selected': 'M12 3v4m0 10v4M3 12h4m10 0h4m-5 0a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z',
    'Return to course': 'M12 6v14M3 5h5c2 0 4 1 4 3 0-2 2-3 4-3h5v13h-5c-2 0-4 1-4 2 0-1-2-2-4-2H3Z',
    'Show more': 'M5 6h14M5 12h9M5 18h9m4-3v6m-3-3h6'
  };
  function iconButton(label, action) {
    const item = element('button', 'icon-button kg-control');
    item.type = 'button';
    item.title = tr(label);
    item.setAttribute('aria-label', item.title);
    const icon = svgElement('svg', { viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor',
      'stroke-width': 1.7, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true' });
    icon.append(svgElement('path', { d: controlIcons[label] }));
    item.append(icon);
    item.addEventListener('click', action);
    return item;
  }
  function validGraph(graph) {
    if (!graph || !Array.isArray(graph.nodes) || !Array.isArray(graph.edges)) throw new Error(tr('The graph could not be loaded.'));
    const seen = new Set();
    const nodes = graph.nodes.filter(node => node && typeof node.id === 'string' && node.id &&
      typeof node.title === 'string' && ['topic', 'atom', 'resource'].includes(node.type) && !seen.has(node.id) && seen.add(node.id));
    const edges = graph.edges.filter(edge => edge && seen.has(edge.source) && seen.has(edge.target) &&
      ['IN_TOPIC', 'PREREQUISITE_OF', 'CANDIDATE_PREREQUISITE_OF', 'RESOURCE_FOR'].includes(edge.type));
    return { ...graph, nodes, edges, invalidEdges: graph.edges.length - edges.length };
  }
  function reset() {
    state.serial += 1;
    state.graph = null;
    state.key = '';
    state.chat = null;
    document.getElementById(hostId)?.replaceChildren();
    const caption = document.getElementById(captionId);
    if (caption) caption.textContent = '';
  }
  async function load(showErrors = true, selectedId = null, chat = activeChat()) {
    const host = document.getElementById(hostId);
    const caption = document.getElementById(captionId);
    if (!host || !caption) return;
    if (!chat?.documentId) {
      reset();
      host.append(element('p', 'empty-state', tr('Choose a processed document first.')));
      return;
    }
    const key = `${chat.id}:${chat.documentId}`;
    if (state.key !== key) {
      state.key = key; state.graph = null; state.selected = null; state.mode = 'full'; state.limit = 80;
      state.query = ''; state.type = 'all'; state.status = 'all'; state.chain = false; state.fitKey = '';
    }
    state.chat = { id: chat.id, documentId: chat.documentId };
    if (selectedId) state.selected = selectedId;
    const serial = ++state.serial;
    if (!state.graph) {
      caption.textContent = '';
      const status = element('p', 'inline-loading', tr('Loading knowledge graph…'));
      status.setAttribute('role', 'status');
      status.prepend(element('span', 'message-spinner'));
      host.replaceChildren(status);
    }
    try {
      const result = await roadmapRequest('graph_view', {}, chat);
      if (serial !== state.serial || activeChat()?.id !== state.chat.id ||
          (!dialogId && activeChat()?.documentId !== state.chat.documentId)) return;
      state.graph = validGraph(result.graph);
      render();
    } catch (error) {
      if (serial !== state.serial) return;
      state.graph = null;
      host.replaceChildren(element('p', 'empty-state', showErrors ? error.message : tr('The graph could not be loaded.')),
        button('Retry', () => load(true, selectedId, chat)));
    }
  }
  function neighbors(graph, selected) {
    const prereqs = new Set(), dependents = new Set();
    for (const edge of graph.edges) {
      if (edge.type === 'IN_TOPIC' || edge.type === 'RESOURCE_FOR') continue;
      if (edge.target === selected) prereqs.add(edge.source);
      if (edge.source === selected) dependents.add(edge.target);
    }
    return { prereqs, dependents };
  }
  function prerequisiteChain(graph, selected) {
    const visited = new Set(), pending = [selected];
    const incoming = new Map();
    for (const edge of graph.edges) {
      if (edge.type === 'IN_TOPIC' || edge.type === 'RESOURCE_FOR') continue;
      if (!incoming.has(edge.target)) incoming.set(edge.target, []);
      incoming.get(edge.target).push(edge.source);
    }
    while (pending.length) {
      for (const id of incoming.get(pending.pop()) || []) if (!visited.has(id) && id !== selected) {
        visited.add(id); pending.push(id);
      }
    }
    return visited;
  }
  function filteredNodes(graph) {
    let nodes = graph.nodes;
    const selected = graph.nodes.find(node => node.id === state.selected);
    const selectedAtomId = selected?.type === 'resource' ? graph.edges.find(edge => edge.type === 'RESOURCE_FOR' && edge.source === selected.id)?.target : selected?.id;
    if (state.mode === 'topic') {
      const topicId = selected?.type === 'topic' ? selected.id : graph.edges.find(edge => edge.type === 'IN_TOPIC' && edge.source === selectedAtomId)?.target;
      const ids = new Set(graph.edges.filter(edge => edge.type === 'IN_TOPIC' && edge.target === topicId).map(edge => edge.source));
      for (const edge of graph.edges) if (edge.type === 'RESOURCE_FOR' && ids.has(edge.target)) ids.add(edge.source);
      if (topicId) ids.add(topicId);
      nodes = nodes.filter(node => ids.has(node.id));
    } else if (state.mode === 'connections') {
      const related = neighbors(graph, selectedAtomId);
      const ids = new Set([state.selected, selectedAtomId, ...related.prereqs, ...related.dependents, ...prerequisiteChain(graph, selectedAtomId)]);
      for (const edge of graph.edges) if (edge.type === 'RESOURCE_FOR' && ids.has(edge.target)) ids.add(edge.source);
      nodes = nodes.filter(node => ids.has(node.id));
    } else if (state.mode === 'dependency') {
      nodes = nodes.filter(node => node.type === 'atom' || node.type === 'resource');
    }
    const normalize = window.normalizeSearchText || (value => value.trim().toLowerCase());
    const query = normalize(state.query);
    return nodes.filter(node => (!query || normalize(node.title).includes(query)) &&
      (state.type === 'all' || node.type === state.type) &&
      (state.status === 'all' || (node.type === 'atom' && (node.status === state.status || (state.status === 'in_progress' && ['taught', 'testing'].includes(node.status))))));
  }
  function appendRelatedResources(host, resources, linkedResources = []) {
    const list = element('ul', 'kg-related');
    const seen = new Set();
    for (const resource of resources) {
      if (!resource || typeof resource.title !== 'string' || !resource.title.trim() || typeof resource.url !== 'string') continue;
      let url;
      try { url = new URL(resource.url); } catch { continue; }
      if (!['http:', 'https:'].includes(url.protocol) || seen.has(url.href)) continue;
      seen.add(url.href);
      const item = element('li');
      const link = element('a', '', resource.title);
      link.href = url.href; link.target = '_blank'; link.rel = 'noopener noreferrer'; item.append(link);
      if (typeof resource.detail === 'string' && resource.detail.trim()) item.append(element('small', '', resource.detail));
      list.append(item);
    }
    for (const resource of linkedResources) {
      if (seen.has(resource.url)) continue;
      const item = element('li');
      item.append(button(resource.title, () => { state.selected = resource.id; render(); }));
      list.append(item);
    }
    if (list.childNodes.length) host.append(element('h4', '', tr('Related resources')), list);
  }
  function detail(graph, host) {
    const node = graph.nodes.find(item => item.id === state.selected);
    host.replaceChildren();
    if (!node) { host.append(element('p', '', tr('Select a node to see its details.'))); return; }
    host.append(element('div', 'kg-kind', tr(node.type === 'atom' ? 'Atom' : node.type === 'resource' ? 'Resource' : 'Topic')), element('h3', '', node.title));
    if (node.type === 'resource') {
      if (node.detail) host.append(element('p', 'kg-note', node.detail));
      try {
        const url = new URL(node.url);
        if (url.protocol === 'https:' && ['openlibrary.org', 'en.wikipedia.org'].includes(url.hostname)) {
          const link = element('a', 'btn', tr('Open resource'));
          link.href = url.href; link.target = '_blank'; link.rel = 'noopener noreferrer'; host.append(link);
        }
      } catch (error) { /* Invalid resource links are not opened. */ }
      const parent = graph.edges.find(edge => edge.type === 'RESOURCE_FOR' && edge.source === node.id);
      const atom = graph.nodes.find(item => item.id === parent?.target);
      if (atom) host.append(button(atom.title, () => { state.selected = atom.id; render(); }));
      return;
    }
    if (node.type === 'topic') {
      const atomIds = new Set(graph.edges.filter(edge => edge.type === 'IN_TOPIC' && edge.target === node.id).map(edge => edge.source));
      appendRelatedResources(host, graph.nodes.filter(item => atomIds.has(item.id))
        .flatMap(item => Array.isArray(item.related_resources) ? item.related_resources : []));
      return;
    }
    if (node.type !== 'atom') return;
    const line = (label, value) => {
      const row = element('p', 'kg-detail-row');
      row.append(element('strong', '', `${tr(label)}: `), document.createTextNode(value || tr('Unspecified'))); host.append(row);
    };
    line('Learning objective', window.displayLearningObjective(node.objective, document.documentElement.lang));
    line('Topic', node.topic);
    if (node.chapter) line('Chapter in learning plan', node.chapter);
    const labels = { not_started: 'Not started', in_progress: 'In progress', taught: 'Taught', testing: 'Testing', complete: 'Complete', needs_review: 'Needs review' };
    line('Status', tr(labels[node.status] || 'Unspecified'));
    line('Assessment score', typeof node.score === 'number' ? `${node.score}%` : tr('Not assessed'));
    const masteryLabels = { mastered: 'Mastered', developing: 'Developing', needs_review: 'Needs review', unassessed: 'Not assessed' };
    line('Mastery', tr(masteryLabels[node.mastery] || 'Not available'));
    line('Availability', tr(node.available ? 'Available' : (!node.in_plan ? 'Outside the learning plan' : node.placement_blocked ? 'Complete the active placement step first' : 'Locked by course progression or onboarding')));
    if (node.excluded_reason) host.append(element('p', 'kg-note', node.excluded_reason));
    const byId = new Map(graph.nodes.map(item => [item.id, item]));
    for (const [label, direction] of [['Direct prerequisites', 'incoming'], ['Direct dependents', 'outgoing']]) {
      const edges = graph.edges.filter(edge => !['IN_TOPIC', 'RESOURCE_FOR'].includes(edge.type) && (direction === 'incoming' ? edge.target : edge.source) === node.id);
      host.append(element('h4', '', tr(label)));
      if (!edges.length) { host.append(element('p', 'kg-note', tr('None'))); continue; }
      const list = element('ul', 'kg-related');
      for (const edge of edges) {
        const other = byId.get(direction === 'incoming' ? edge.source : edge.target);
        if (!other) continue;
        const li = element('li');
        const link = button(other.title, () => { state.selected = other.id; render(); });
        li.append(link, element('small', '', tr(edge.active ? 'Active in learning path' : edge.type === 'CANDIDATE_PREREQUISITE_OF' ? 'Candidate' : 'Prerequisites')));
        list.append(li);
      }
      host.append(list);
    }
    const unmet = graph.edges.filter(edge => !['IN_TOPIC', 'RESOURCE_FOR'].includes(edge.type) && edge.active && edge.target === node.id && byId.get(edge.source)?.status !== 'complete').length;
    line('Unmet active prerequisites', String(unmet));
    host.append(element('p', 'kg-note', tr('Prerequisites are informative; course locks follow the learning plan.')));
    if (Array.isArray(node.source_refs) && node.source_refs.length) line('Source references', node.source_refs.join(', '));
    const resources = graph.edges.filter(edge => edge.type === 'RESOURCE_FOR' && edge.target === node.id).map(edge => byId.get(edge.source)).filter(Boolean);
    appendRelatedResources(host, Array.isArray(node.related_resources) ? node.related_resources : [], resources);
    const actions = element('div', 'kg-detail-actions');
    const chain = button('Show prerequisite chain', () => { state.chain = !state.chain; render(); });
    chain.setAttribute('aria-pressed', String(state.chain)); actions.append(chain);
    const open = button('Open lesson', async () => {
      const chat = activeChat();
      if (chat?.id !== state.chat?.id || chat?.documentId !== state.chat?.documentId) return;
      if (!roadmap || roadmap.document_id !== chat?.documentId) {
        try { rememberRoadmap(chat, await roadmapRequest('roadmap', {}, chat)); }
        catch (error) { errorNotification(error.message); return; }
      }
      if (activeChat()?.id !== chat.id || activeChat()?.documentId !== chat.documentId ||
          !roadmap?.atoms.some(atom => atom.node_id === node.id && !atom.locked)) return;
      if (dialogId) document.getElementById(dialogId)?.close();
      selectAtom(node.id); window.lmsShell?.setView?.('course'); saveChatView();
    });
    open.classList.add('primary');
    if (activeChat()?.documentId === state.chat?.documentId) {
      open.disabled = !node.available;
      actions.append(open);
    }
    host.append(actions);
  }
  function render() {
    const host = document.getElementById(hostId);
    const caption = document.getElementById(captionId);
    if (!host || !caption || !state.graph) return;
    const graph = state.graph;
    caption.textContent = `${graph.course || tr('Topic')} · ${graph.version}`;
    const toolbar = element('div', 'kg-toolbar');
    const search = element('input', 'kg-search'); search.type = 'search'; search.placeholder = tr('Search nodes'); search.setAttribute('aria-label', tr('Search nodes')); search.value = state.query;
    search.addEventListener('input', () => { state.query = search.value; state.limit = 80; draw(); }); toolbar.append(search);
    function select(options, current, change, label) {
      const input = element('select'); input.setAttribute('aria-label', tr(label));
      for (const [value, title] of options) { const option = element('option', '', tr(title)); option.value = value; input.append(option); }
      input.value = current; input.addEventListener('change', () => { change(input.value); state.limit = 80; draw(); }); toolbar.append(input);
    }
    select([['full', 'Topic structure'], ['dependency', 'Dependency layout'], ['connections', 'Focused atom'], ['topic', 'Topic subgraph']], state.mode, value => { state.mode = value; }, 'Full graph');
    select([['all', 'All types'], ['topic', 'Topics'], ['atom', 'Atoms'], ['resource', 'Resources']], state.type, value => { state.type = value; }, 'All types');
    select([['all', 'All statuses'], ['not_started', 'Not started'], ['in_progress', 'In progress'], ['complete', 'Complete'], ['needs_review', 'Needs review']], state.status, value => { state.status = value; }, 'All statuses');
    const switches = element('div', 'kg-switches');
    for (const [type, label] of [['PREREQUISITE_OF', 'Prerequisites'], ['CANDIDATE_PREREQUISITE_OF', 'Candidate prerequisites'], ['IN_TOPIC', 'Containment']]) {
      const wrapper = element('label'); const input = element('input'); input.type = 'checkbox'; input.checked = state.relations.has(type);
      input.addEventListener('change', () => { if (input.checked) state.relations.add(type); else state.relations.delete(type); draw(); });
      wrapper.append(input, document.createTextNode(tr(label))); switches.append(wrapper);
    }
    const tools = element('div', 'kg-controls');
    tools.setAttribute('role', 'group');
    tools.setAttribute('aria-label', tr('Graph controls'));
    const canvas = element('div', 'kg-canvas'); canvas.tabIndex = 0; canvas.setAttribute('aria-label', tr('Drag to pan; scroll to zoom.'));
    const details = element('aside', 'kg-details');
    const count = element('span', 'kg-count');
    const more = iconButton('Show more', () => { state.limit += 80; draw(); });
    const applyZoom = () => { const svg = canvas.querySelector('svg'); if (svg) { svg.style.width = `${Number(svg.dataset.width) * state.zoom}px`; svg.style.height = `${Number(svg.dataset.height) * state.zoom}px`; } };
    function zoomBy(factor, point) {
      const svg = canvas.querySelector('svg');
      if (!svg) return;
      const previous = state.zoom;
      const next = Math.max(.05, Math.min(3, previous * factor));
      if (next === previous) return;
      const bounds = canvas.getBoundingClientRect();
      const clientX = point?.clientX ?? bounds.left + canvas.clientWidth / 2;
      const clientY = point?.clientY ?? bounds.top + canvas.clientHeight / 2;
      const before = svg.getBoundingClientRect();
      state.zoom = next;
      applyZoom();
      const after = svg.getBoundingClientRect();
      canvas.scrollLeft += after.left + (clientX - before.left) * next / previous - clientX;
      canvas.scrollTop += after.top + (clientY - before.top) * next / previous - clientY;
    }
    const fit = () => { const svg = canvas.querySelector('svg'); if (!svg) return; state.zoom = Math.max(.05, Math.min(1, (canvas.clientWidth || 800) / Number(svg.dataset.width), (canvas.clientHeight || 600) / Number(svg.dataset.height))); applyZoom(); canvas.scrollTo?.(0, 0); };
    const centerSelected = () => { const selected = canvas.querySelector('[data-selected="true"]'); if (!selected) return; const nodeRect = selected.getBoundingClientRect(), canvasRect = canvas.getBoundingClientRect(); canvas.scrollTo?.({ left: canvas.scrollLeft + nodeRect.left + nodeRect.width / 2 - canvasRect.left - canvasRect.width / 2, top: canvas.scrollTop + nodeRect.top + nodeRect.height / 2 - canvasRect.top - canvasRect.height / 2 }); };
    tools.append(iconButton('Zoom in', () => zoomBy(1.25)),
      iconButton('Zoom out', () => zoomBy(1 / 1.25)),
      iconButton('Fit', fit),
      iconButton('Center selected', () => { state.zoom = Math.max(1, state.zoom); applyZoom(); centerSelected(); }),
      iconButton('Return to course', () => {
        if (dialogId) document.getElementById(dialogId)?.close();
        else window.lmsShell?.setView?.('course');
      }), more);
    canvas.addEventListener('wheel', event => {
      const unit = event.deltaMode;
      if (event.ctrlKey || !event.deltaY || !canvas.querySelector('svg')) return;
      event.preventDefault();
      const pixels = event.deltaY * (unit === 1 ? 16 : unit === 2 ? canvas.clientHeight : 1);
      zoomBy(Math.exp(-Math.max(-200, Math.min(200, pixels)) * .0025), event);
    }, { passive: false });
    const legend = element('div', 'kg-legend');
    for (const [kind, label] of [['topic', 'Topic'], ['atom', 'Atom'], ['resource', 'Resource'], ['selected', 'Selected'], ['prerequisite', 'Direct prerequisite'], ['dependent', 'Direct dependent'], ['complete', 'Complete'], ['prereq-edge', 'Prerequisites'], ['candidate-edge', 'Candidate prerequisites'], ['containment-edge', 'Containment']]) {
      const item = element('span', `kg-legend-${kind}`, tr(label)); legend.append(item);
    }
    const map = element('div', 'kg-map'); map.append(tools, canvas, legend);
    const layout = element('div', 'kg-layout'); layout.append(map, details);
    const warning = element('p', 'kg-warning'); warning.setAttribute('role', 'status');
    host.replaceChildren(toolbar, switches, warning, count, layout);
    let drag = null;
    canvas.addEventListener('pointerdown', event => { if (event.target.closest?.('[data-node-id]')) return; drag = { x: event.clientX, y: event.clientY, left: canvas.scrollLeft, top: canvas.scrollTop }; canvas.setPointerCapture?.(event.pointerId); });
    canvas.addEventListener('pointermove', event => { if (drag) { canvas.scrollLeft = drag.left - (event.clientX - drag.x); canvas.scrollTop = drag.top - (event.clientY - drag.y); } });
    canvas.addEventListener('pointerup', () => { drag = null; }); canvas.addEventListener('pointercancel', () => { drag = null; });
    let drawRevision = 0;
    async function draw() {
      const revision = ++drawRevision;
      const matched = filteredNodes(graph), shown = matched.slice(0, state.limit);
      const selected = matched.find(node => node.id === state.selected);
      if (selected && !shown.includes(selected) && shown.length) shown[shown.length - 1] = selected;
      count.textContent = tr('Showing {shown} of {total} nodes', { shown: shown.length, total: matched.length }); more.hidden = shown.length >= matched.length;
      detail(graph, details);
      if (!shown.length) { canvas.replaceChildren(element('p', 'empty-state', tr(state.mode !== 'full' && !state.selected ? 'Choose a topic or atom first.' : 'No matching nodes.'))); return; }
      let calculated;
      const layoutNodes = state.mode === 'full' ? graph.nodes : state.mode === 'dependency' ? graph.nodes.filter(node => node.type === 'atom' || node.type === 'resource') : matched;
      const layoutIds = new Set(layoutNodes.map(node => node.id));
      const layoutEdges = graph.edges.filter(edge => layoutIds.has(edge.source) && layoutIds.has(edge.target) && (state.mode !== 'dependency' && state.mode !== 'connections' || edge.type !== 'IN_TOPIC'));
      const layoutGraph = { nodes: layoutNodes, edges: layoutEdges };
      try { calculated = await window.knowledgeGraphLayout.layout(layoutGraph, document.documentElement.dir || 'ltr', state.mode === 'full' || state.mode === 'topic' ? 'topic' : 'dependency'); }
      catch (error) { if (revision === drawRevision) canvas.replaceChildren(element('p', 'empty-state', tr('Layout could not be calculated.'))); return; }
      if (revision !== drawRevision || !host.isConnected) return;
      const left = canvas.scrollLeft, top = canvas.scrollTop;
      canvas.replaceChildren();
      let unrouted = false;
      const cycle = window.knowledgeGraphLayout.hasCycle(graph.nodes, graph.edges.filter(edge => !['IN_TOPIC', 'RESOURCE_FOR'].includes(edge.type)));
      warning.textContent = [cycle ? tr('This graph contains a dependency cycle.') : '', graph.invalidEdges ? tr('Some relationships have invalid endpoints and cannot be displayed.') : ''].filter(Boolean).join(' ');
      warning.hidden = !warning.textContent;
      const width = calculated.width, height = calculated.height;
      const svg = svgElement('svg', { viewBox: `0 0 ${width} ${height}`, role: 'img', 'aria-label': tr('Full graph') });
      svg.dataset.width = width; svg.dataset.height = height;
      const defs = svgElement('defs');
      for (const name of ['prereq', 'candidate', 'containment', 'resource']) {
        const marker = svgElement('marker', { id: `${hostId}-arrow-${name}`, markerWidth: 8, markerHeight: 8, refX: 7, refY: 4, orient: 'auto', markerUnits: 'userSpaceOnUse' });
        marker.append(svgElement('path', { d: 'M0,0 L8,4 L0,8 Z', class: `kg-arrow-${name}` })); defs.append(marker);
      }
      svg.append(defs);
      const positions = calculated.positions, visibleIds = new Set(shown.map(node => node.id));
      const related = neighbors(graph, state.selected), chain = state.chain || state.mode === 'connections' ? prerequisiteChain(graph, state.selected) : new Set();
      const highlighted = new Set([state.selected, ...related.prereqs, ...related.dependents, ...chain]);
      if (state.relations.has('IN_TOPIC')) for (const node of shown) {
        const box = calculated.boxes.get(node.id);
        if (box) svg.append(svgElement('rect', { x: box.x, y: box.y, width: box.width, height: box.height, rx: 12, class: 'kg-topic-group' }));
      }
      for (const [index, edge] of layoutEdges.entries()) {
        if (edge.type === 'IN_TOPIC' && !calculated.routes.has(index)) continue;
        const from = positions.get(edge.source), to = positions.get(edge.target);
        if (!from || !to || !visibleIds.has(edge.source) || !visibleIds.has(edge.target) || !state.relations.has(edge.type)) continue;
        const kind = edge.type === 'PREREQUISITE_OF' ? 'prereq' : edge.type === 'IN_TOPIC' ? 'containment' : edge.type === 'RESOURCE_FOR' ? 'resource' : 'candidate';
        let sections = calculated.routes.get(index) || [];
        if (!sections.length) {
          unrouted = true;
          sections = [[{ x: from.x + 110, y: from.y + 43 }, { x: to.x + 110, y: to.y + 43 }]];
        }
        for (const [sectionIndex, points] of sections.entries()) {
          if (points.length < 2) continue;
          const path = svgElement('path', { d: points.map((point, pointIndex) => `${pointIndex ? 'L' : 'M'} ${point.x} ${point.y}`).join(' '), class: `kg-edge kg-edge-${kind}${state.selected && !(highlighted.has(edge.source) && highlighted.has(edge.target)) ? ' is-muted' : ''}`, ...(sectionIndex === sections.length - 1 ? { 'marker-end': `url(#${hostId}-arrow-${kind})` } : {}) });
          const title = svgElement('title'); title.textContent = `${edge.source} → ${edge.target}`; path.append(title); svg.append(path);
        }
      }
      if (unrouted) { warning.textContent += `${warning.textContent ? ' ' : ''}${tr('Some links could not be routed safely.')}`; warning.hidden = false; }
      const byId = new Map(graph.nodes.map(node => [node.id, node]));
      const unmetIds = new Set(graph.edges.filter(edge => edge.active && byId.get(edge.source)?.status !== 'complete').map(edge => edge.target));
      for (const node of shown) {
        const position = positions.get(node.id);
        if (!position) continue;
        const classes = ['kg-node', `kg-node-${node.type}`, node.status === 'complete' ? 'is-complete' : '', node.id === state.selected ? 'is-selected' : '', related.prereqs.has(node.id) || chain.has(node.id) ? 'is-prerequisite' : '', related.dependents.has(node.id) ? 'is-dependent' : '', state.selected && node.type === 'atom' && !highlighted.has(node.id) ? 'is-muted' : ''].filter(Boolean).join(' ');
        const group = svgElement('g', { transform: `translate(${position.x},${position.y})`, class: classes, tabindex: 0, role: 'button', 'data-node-id': node.id, 'data-selected': String(node.id === state.selected), 'aria-label': node.title });
        group.append(svgElement('rect', { width: 220, height: node.type === 'topic' ? 60 : 86, rx: node.type === 'topic' ? 6 : 10 }));
        const title = svgElement('title'); title.textContent = node.title; group.append(title);
        const name = svgElement('text', { x: 12, y: 25, class: 'kg-node-title', direction: document.documentElement.dir || 'ltr', 'text-anchor': 'start' });
        if (document.documentElement.dir === 'rtl') name.setAttribute('x', '208');
        name.textContent = node.title.length > 29 ? `${node.title.slice(0, 28)}…` : node.title; group.append(name);
        const status = svgElement('text', { x: document.documentElement.dir === 'rtl' ? 208 : 12, y: 55, class: 'kg-node-status', direction: document.documentElement.dir || 'ltr', 'text-anchor': 'start' });
        const statusNames = { complete: 'Complete', not_started: 'Not started', in_progress: 'In progress', taught: 'Taught', testing: 'Testing', needs_review: 'Needs review' };
        const unmet = node.type === 'atom' && unmetIds.has(node.id);
        status.textContent = tr(node.type === 'topic' ? 'Topic' : node.type === 'resource' ? 'Resource' : (statusNames[node.status] || 'Unspecified')) + (unmet ? ' ⚠' : ''); group.append(status);
        if (node.type === 'atom' && node.mastery) {
          const masteryNames = { mastered: 'Mastered', developing: 'Developing', needs_review: 'Needs review', unassessed: 'Not assessed' };
          const mastery = svgElement('text', { x: document.documentElement.dir === 'rtl' ? 208 : 12, y: 70, class: 'kg-node-status', direction: document.documentElement.dir || 'ltr', 'text-anchor': 'start' });
          mastery.textContent = `${tr('Mastery')}: ${tr(masteryNames[node.mastery] || 'Not available')}`; group.append(mastery);
        }
        const choose = () => { state.selected = node.id; draw(); };
        group.addEventListener('click', choose); group.addEventListener('keydown', event => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); choose(); } }); svg.append(group);
      }
      canvas.append(svg);
      const fitKey = `${state.key}:${document.documentElement.dir || 'ltr'}:${state.mode}:${state.mode === 'connections' || state.mode === 'topic' ? state.selected : ''}`;
      if (state.fitKey !== fitKey) {
        state.fitKey = fitKey; state.zoom = 1; applyZoom();
        canvas.scrollTo?.(document.documentElement.dir === 'rtl' ? canvas.scrollWidth : 0, 0);
        if (state.mode === 'connections') centerSelected();
      }
      else { applyZoom(); canvas.scrollLeft = left; canvas.scrollTop = top; }
    }
    draw();
  }
  document.addEventListener('uilanguagechange', () => { if (state.graph) render(); });
  return { load, render, reset };
}

window.knowledgeGraph = createKnowledgeGraphViewer('graph-content', 'graph-caption');
window.learningGraph = createKnowledgeGraphViewer('learning-graph-content', 'learning-graph-caption', 'learning-graph-dialog');
