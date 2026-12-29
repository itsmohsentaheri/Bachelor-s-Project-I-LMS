(() => {
  const cache = new Map();
  let engine;
  function hasCycle(nodes, edges) {
    const outgoing = new Map(nodes.map(node => [node.id, []]));
    for (const edge of edges) if (outgoing.has(edge.source) && outgoing.has(edge.target)) outgoing.get(edge.source).push(edge.target);
    const colors = new Map();
    for (const node of nodes) {
      if (colors.has(node.id)) continue;
      colors.set(node.id, 1);
      const stack = [{ id: node.id, index: 0 }];
      while (stack.length) {
        const frame = stack[stack.length - 1], targets = outgoing.get(frame.id);
        if (frame.index === targets.length) { colors.set(frame.id, 2); stack.pop(); continue; }
        const target = targets[frame.index++];
        if (colors.get(target) === 1) return true;
        if (!colors.has(target)) { colors.set(target, 1); stack.push({ id: target, index: 0 }); }
      }
    }
    return false;
  }
  function layout(graph, direction, mode = 'topic') {
    const signature = JSON.stringify([mode, direction, graph.nodes.map(node => [node.id, node.type]), graph.edges.map(edge => [edge.source, edge.target, edge.type])]);
    if (cache.has(signature)) return cache.get(signature);
    if (!engine) engine = typeof Worker === 'function' ? new ELK({ workerUrl: '/scripts/elk-worker.min.js' }) : new ELK();
    const topics = graph.nodes.filter(node => node.type === 'topic');
    const groups = new Map((mode === 'topic' ? topics : []).map(node => [node.id, { id: node.id, children: [], layoutOptions: { 'elk.padding': '[top=82,left=24,bottom=24,right=24]' } }]));
    const membership = new Map();
    for (const edge of graph.edges) if (edge.type === 'IN_TOPIC' && groups.has(edge.target) && !membership.has(edge.source)) membership.set(edge.source, edge.target);
    for (const edge of graph.edges) if (edge.type === 'RESOURCE_FOR' && membership.has(edge.target)) membership.set(edge.source, membership.get(edge.target));
    const children = [...groups.values()];
    for (const node of graph.nodes) {
      if (!['atom', 'resource'].includes(node.type)) continue;
      const shape = { id: node.id, width: 220, height: 86 };
      const group = groups.get(membership.get(node.id));
      if (group) group.children.push(shape); else children.push(shape);
    }
    for (const group of groups.values()) if (!group.children.length) { group.width = 268; group.height = 100; }
    const dependencies = graph.edges.map((edge, index) => ({ edge, index })).filter(item => item.edge.type !== 'IN_TOPIC' || membership.get(item.edge.source) !== item.edge.target);
    const input = { id: 'root', layoutOptions: {
      'elk.algorithm': 'layered', 'elk.direction': direction === 'rtl' ? 'LEFT' : 'RIGHT',
      'elk.edgeRouting': 'ORTHOGONAL', 'elk.hierarchyHandling': 'INCLUDE_CHILDREN',
      'elk.spacing.nodeNode': '32', 'elk.spacing.edgeNode': '20', 'elk.spacing.edgeEdge': '14',
      'elk.layered.spacing.nodeNodeBetweenLayers': '80', 'elk.layered.spacing.edgeNodeBetweenLayers': '24',
      'elk.layered.crossingMinimization.strategy': 'LAYER_SWEEP', 'elk.padding': '[top=28,left=28,bottom=28,right=28]',
    }, children, edges: dependencies.map(({ edge, index }) => ({ id: `edge-${index}`, sources: [edge.source], targets: [edge.target] })) };
    const result = engine.layout(input).then(output => {
      const positions = new Map(), boxes = new Map();
      for (const item of output.children || []) {
        if (groups.has(item.id)) {
          boxes.set(item.id, { x: item.x, y: item.y, width: item.width, height: item.height });
          positions.set(item.id, { x: item.x + 24, y: item.y + 8 });
          for (const child of item.children || []) positions.set(child.id, { x: item.x + child.x, y: item.y + child.y });
        } else positions.set(item.id, { x: item.x, y: item.y });
      }
      const routes = new Map();
      for (const edge of output.edges || []) {
        const index = Number(edge.id.slice(5));
        const relationship = graph.edges[index];
        const topic = membership.get(relationship.source);
        const offset = topic && topic === membership.get(relationship.target) ? boxes.get(topic) : null;
        const sections = (edge.sections || []).map(section => [section.startPoint, ...(section.bendPoints || []), section.endPoint]
          .map(point => ({ x: point.x + (offset?.x || 0), y: point.y + (offset?.y || 0) })));
        routes.set(index, sections);
      }
      return { width: output.width, height: output.height, positions, boxes, routes,
        cycle: hasCycle(graph.nodes, dependencies.filter(item => item.edge.type !== 'IN_TOPIC').map(item => item.edge)) };
    });
    cache.set(signature, result);
    if (cache.size > 4) cache.delete(cache.keys().next().value);
    result.catch(() => cache.delete(signature));
    return result;
  }
  window.knowledgeGraphLayout = { layout, hasCycle };
})();
