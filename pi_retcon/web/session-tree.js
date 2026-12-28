'use strict';

// Row IDs are original array indexes. The header slot is settings row 0 even
// when its draft is malformed. Without that slot, multiple body roots get a
// synthetic node/group 0 with no item or owner; a lone body root stays as-is.
// `roots` lists the resulting root IDs, shared by both the row and group trees.
// Supply the original entry at a removed index to stitch via its source links.
function buildSessionGraph(entries, removed = new Set(), keepRemovedUserTurns = false) {
  const header = entries[0];
  const hasHeader = Object.hasOwn(entries, 0) && !removed.has(0);
  // Only a recognizable v1 header selects linear mode; bad headers do not
  // flatten otherwise usable modern links.
  const legacy = header?.type === 'session' && (!Object.hasOwn(header, 'version') || header.version === 1);
  const settings = {index:0, parent:null, children:[], turn:0};
  const settingsTurn = {id:0, number:0, items:hasHeader ? [0] : []};
  const nodes = new Map([[0, settings]]);
  const turns = new Map([[0, settingsTurn]]);
  const bodyRoots = [];
  const survivingRowById = new Map();
  let number = 0;
  let active = null;
  let previous = null;

  for (let index = 1; index < entries.length; index++) {
    if (!Object.hasOwn(entries, index)) continue;
    const entry = entries[index];
    const validBody = entry !== null && typeof entry === 'object' && !Array.isArray(entry) &&
      typeof entry.type === 'string' && entry.type !== '' && entry.type !== 'session';
    // Only earlier, first-occurrence IDs are addressable. Storing the already
    // stitched parent of a removed row makes even long runs of removals cheap.
    const parent = legacy ? previous : validBody ? survivingRowById.get(entry.parentId) ?? null : null;
    const isRemoved = removed.has(index);
    const startsTurn = validBody && entry.type === 'message' && entry.message?.role === 'user';
    // With keepRemovedUserTurns, a deleted user message stays as a tombstone so
    // its turn is still shown; other removed rows are still stitched to ancestors.
    const keep = !isRemoved || (keepRemovedUserTurns && startsTurn);
    if (!legacy && validBody && typeof entry.id === 'string' && entry.id !== '' && !survivingRowById.has(entry.id)) {
      survivingRowById.set(entry.id, isRemoved && !keep ? parent : index);
    }
    if (!keep) continue;

    const turn = startsTurn ? index : nodes.get(parent)?.turn ?? 0;
    if (startsTurn) turns.set(turn, {id:turn, number:++number, items:[]});
    turns.get(turn).items.push(index);
    const node = {index, parent, children:[], turn};
    if (isRemoved) node.removed = true;
    nodes.set(index, node);
    if (parent === null) bodyRoots.push(index);
    else nodes.get(parent).children.push(index);
    previous = index;
    // Unparseable/non-body drafts stay visible, but only non-deleted body objects can be active.
    if (validBody && !isRemoved) active = index;
  }

  let roots = bodyRoots;
  if (hasHeader || bodyRoots.length > 1) {
    roots = [0];
    settings.children = bodyRoots;
    for (const index of bodyRoots) nodes.get(index).parent = 0;
  } else {
    nodes.delete(0);
    if (!settingsTurn.items.length) turns.delete(0);
  }

  const groups = new Map();
  const owners = new Map();
  // Parents precede children. Merge a row only across a same-turn edge
  // leaving a parent with exactly one surviving child.
  for (const node of nodes.values()) {
    const {index, parent, turn} = node;
    const parentGroup = parent === null ? null : groups.get(owners.get(parent));
    let group = parentGroup;
    if (!group || group.turn !== turn || nodes.get(parent).children.length !== 1) {
      group = {id:index, parent:parentGroup?.id ?? null, children:[], turn, items:[]};
      groups.set(index, group);
      if (parentGroup) parentGroup.children.push(index);
    }
    owners.set(index, group.id);
    if (index !== 0 || hasHeader) group.items.push(index);
  }
  if (!hasHeader) owners.delete(0);

  return {nodes, turns, groups, owners, active, roots};
}

// Visible preorder, physical sibling order. Lanes are zero-based; the first
// child continues its parent's lane, and every other child starts a new one.
// Coordinates are horizontal units with a 24-unit gap; widths default to 72
// and finite measurements are clamped to 48–320. `lanes` is the lane count.
function layoutSessionGraph(graph, collapsed = new Set(), size) {
  const boxes = new Map();
  const edges = [];
  const order = [];
  const pending = [];
  let width = 0;
  let lanes = 0;

  for (let i = graph.roots.length - 1; i >= 0; i--) {
    pending.push({id:graph.roots[i], parent:null, follow:false});
  }
  while (pending.length) {
    const {id, parent, follow} = pending.pop();
    const group = graph.groups.get(id);
    const parentBox = boxes.get(parent);
    const x = parentBox ? parentBox.x + parentBox.width + 24 : 0;
    const lane = follow ? parentBox.lane : lanes++;
    const measured = size?.(group);
    const span = Number.isFinite(measured) ? Math.max(48, Math.min(320, measured)) : 72;
    boxes.set(id, {x, lane, width:span});
    if (parentBox) edges.push([parent, id]);
    order.push(id);
    width = Math.max(width, x + span);

    if (!collapsed.has(id)) {
      for (let i = group.children.length - 1; i >= 0; i--) {
        pending.push({id:group.children[i], parent:id, follow:i === 0});
      }
    }
  }

  return {boxes, edges, width, lanes, order};
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = {buildSessionGraph, layoutSessionGraph};
}
