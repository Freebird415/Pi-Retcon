'use strict';

const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const test = require('node:test');
const {runInNewContext} = require('node:vm');
const helper = require.resolve('../pi_retcon/web/session-tree.js');

const entry = (id, parentId, role) => role === undefined
  ? {id, parentId, type:'custom'}
  : {id, parentId, type:'message', message:{role}};
const header = {type:'session', version:3, id:'file-id'};
const forkedEntries = [
  header,
  entry('setup', null),
  entry('user', 'setup', 'user'),
  entry('assistant', 'user', 'assistant'),
  entry('left', 'assistant', 'toolResult'),
  entry('left-user', 'left', 'user'),
  entry('right', 'assistant', 'assistant'),
  entry('right-tail', 'right'),
  entry('third-user', 'assistant', 'user'),
  entry('left-reply', 'left-user', 'assistant'),
  entry('third-reply', 'third-user', 'assistant'),
];

const {buildSessionGraph, layoutSessionGraph} = require(helper);

test('session-tree.js exposes the helpers as a standalone classic script', () => {
  const globals = {};
  runInNewContext(readFileSync(helper, 'utf8'), globals);
  assert.equal(typeof globals.buildSessionGraph, 'function');
  assert.equal(typeof globals.layoutSessionGraph, 'function');
});

test('buildSessionGraph splits groups at a mid-turn fork and assigns turns by ancestry', () => {
  const graph = buildSessionGraph(forkedEntries);
  assert.deepEqual(graph.roots, [0]);
  assert.equal(graph.active, 10);
  assert.deepEqual([...graph.nodes.keys()], forkedEntries.map((_, index) => index));
  assert.deepEqual(graph.nodes.get(0), {index:0, parent:null, children:[1], turn:0});
  assert.deepEqual(graph.nodes.get(3), {index:3, parent:2, children:[4, 6, 8], turn:2});
  assert.deepEqual(graph.nodes.get(9), {index:9, parent:5, children:[], turn:5});

  assert.deepEqual([...graph.turns.values()], [
    {id:0, number:0, items:[0, 1]},
    {id:2, number:1, items:[2, 3, 4, 6, 7]},
    {id:5, number:2, items:[5, 9]},
    {id:8, number:3, items:[8, 10]},
  ]);
  assert.deepEqual([...graph.groups.values()], [
    {id:0, parent:null, children:[2], turn:0, items:[0, 1]},
    {id:2, parent:0, children:[4, 6, 8], turn:2, items:[2, 3]},
    {id:4, parent:2, children:[5], turn:2, items:[4]},
    {id:5, parent:4, children:[], turn:5, items:[5, 9]},
    {id:6, parent:2, children:[], turn:2, items:[6, 7]},
    {id:8, parent:2, children:[], turn:8, items:[8, 10]},
  ]);
  assert.deepEqual([...graph.owners.values()], [0, 0, 2, 2, 4, 5, 6, 6, 8, 5, 8]);
});

test('buildSessionGraph numbers branch turns in file order, independently of layout order', () => {
  const graph = buildSessionGraph([
    header,
    entry('start', null, 'user'),
    entry('first', 'start'),
    entry('alternate-user', 'start', 'user'),
    entry('first-user', 'first', 'user'),
    entry('first-reply', 'first-user', 'assistant'),
    entry('alternate-reply', 'alternate-user', 'assistant'),
  ]);
  assert.deepEqual([...graph.turns.values()], [
    {id:0, number:0, items:[0]},
    {id:1, number:1, items:[1, 2]},
    {id:3, number:2, items:[3, 6]},
    {id:4, number:3, items:[4, 5]},
  ]);
  assert.equal(graph.active, 6);
  assert.deepEqual(layoutSessionGraph(graph).order, [0, 1, 2, 4, 3]);
});

test('buildSessionGraph stitches sparse deletions to surviving ancestors before assigning groups', () => {
  const entries = [
    {...header, version:2},
    entry('first', null, 'user'),
    entry('bridge', 'first', 'assistant'),
    entry('removed-user', 'bridge', 'user'),
    entry('reply', 'removed-user', 'assistant'),
    entry('sibling', 'bridge', 'assistant'),
    entry('removed-root', null),
    entry('second', 'removed-root', 'user'),
    entry('later-bridge', 'reply'),
    entry('third', 'later-bridge', 'user'),
    entry('removed-tail', 'third'),
  ];
  const removed = new Set([2, 3, 6, 8, 10]);
  const graph = buildSessionGraph(entries, removed);
  assert.deepEqual([...removed], [2, 3, 6, 8, 10]);
  assert.equal(entries[4].parentId, 'removed-user');
  assert.deepEqual([...graph.nodes.keys()], [0, 1, 4, 5, 7, 9]);
  assert.deepEqual([...graph.owners.keys()], [0, 1, 4, 5, 7, 9]);
  assert.deepEqual(graph.nodes.get(0).children, [1, 7]);
  assert.deepEqual(graph.nodes.get(1).children, [4, 5]);
  assert.deepEqual(graph.nodes.get(4), {index:4, parent:1, children:[9], turn:1});
  assert.deepEqual(graph.groups.get(4).children, [9]);
  assert.deepEqual([...graph.turns.values()], [
    {id:0, number:0, items:[0]},
    {id:1, number:1, items:[1, 4, 5]},
    {id:7, number:2, items:[7]},
    {id:9, number:3, items:[9]},
  ]);
  assert.equal(graph.active, 9);
});

test('buildSessionGraph handles v1 as a physical chain even with modern-looking IDs', () => {
  for (const legacyHeader of [{type:'session'}, {type:'session', version:1}]) {
    const graph = buildSessionGraph([
      legacyHeader,
      entry('setup', null),
      entry('user', null, 'user'),
      entry('removed', 'setup'),
      entry('reply', 'setup', 'assistant'),
      entry('later', 'user', 'user'),
    ], new Set([3]));
    assert.deepEqual([...graph.nodes.values()].map(node => node.parent), [null, 0, 1, 2, 4]);
    assert.deepEqual([...graph.groups.values()].map(group => group.items), [[0, 1], [2, 4], [5]]);
    assert.equal(graph.active, 5);
  }
});

test('buildSessionGraph keeps malformed rows repairable without following malformed links', () => {
  const graph = buildSessionGraph([
    null,
    entry('self', 'self'),
    entry('x', 'forward'),
    entry('forward', 'self'),
    entry('x', 'self'),
    entry('follows-first-x', 'x'),
    {type:'custom', parentId:'x'},
    {id:'missing-parent', type:'custom'},
    null,
    {id:'body-header', type:'session', parentId:'forward'},
    {id:'empty-type', type:'', parentId:'forward'},
  ]);
  assert.deepEqual(graph.roots, [0]);
  assert.deepEqual(graph.nodes.get(0).children, [1, 2, 7, 8, 9, 10]);
  assert.deepEqual(graph.nodes.get(1).children, [3, 4]);
  assert.deepEqual(graph.nodes.get(2).children, [5, 6]);
  assert.equal(graph.owners.get(8), 8);
  assert.equal(graph.owners.get(9), 9);
  assert.equal(graph.active, 7);
  assert.deepEqual(graph.turns.get(0).items, [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10]);
});

test('buildSessionGraph supplies a display root only for a header or multiple body roots', () => {
  for (const graph of [buildSessionGraph([]), buildSessionGraph([header], new Set([0]))]) {
    assert.deepEqual(graph.roots, []);
    assert.equal(graph.active, null);
    for (const key of ['nodes', 'turns', 'groups', 'owners']) assert.equal(graph[key].size, 0);
  }

  const headerOnly = buildSessionGraph([null]);
  assert.deepEqual(headerOnly.roots, [0]);
  assert.equal(headerOnly.active, null);
  assert.deepEqual(headerOnly.groups.get(0).items, [0]);

  const single = buildSessionGraph([header, entry('settings', 'file-id')], new Set([0]));
  assert.deepEqual(single.roots, [1]);
  assert.deepEqual(single.nodes.get(1), {index:1, parent:null, children:[], turn:0});
  assert.deepEqual(single.turns.get(0).items, [1]);
  assert.equal(single.groups.get(1).parent, null);

  const entries = [header, entry('first', null, 'user'), entry('second', 'file-id', 'user')];
  const synthetic = buildSessionGraph(entries, new Set([0]));
  assert.deepEqual(synthetic.roots, [0]);
  assert.deepEqual(synthetic.nodes.get(0), {index:0, parent:null, children:[1, 2], turn:0});
  assert.deepEqual(synthetic.groups.get(0), {id:0, parent:null, children:[1, 2], turn:0, items:[]});
  assert.equal(synthetic.owners.has(0), false);
  assert.deepEqual(synthetic.turns.get(0), {id:0, number:0, items:[]});
  assert.equal(synthetic.active, 2);
});

test('buildSessionGraph keeps a deleted user turn as a tombstone when requested', () => {
  const rows = [
    header,
    entry('first-user', null, 'user'),
    entry('first-reply', 'first-user', 'assistant'),
    entry('second-user', 'first-reply', 'user'),
    entry('second-reply', 'second-user', 'assistant'),
    entry('third-user', 'second-reply', 'user'),
  ];
  const graph = buildSessionGraph(rows, new Set([3, 5]), true);
  assert.equal(graph.nodes.get(3).removed, true);
  assert.equal(graph.nodes.get(3).parent, 2);
  assert.equal(graph.nodes.has(5), true);
  assert.equal(graph.nodes.get(5).removed, true);
  assert.equal(graph.nodes.get(5).parent, 4);
  assert.equal(graph.nodes.get(4).parent, 3);
  assert.deepEqual([...graph.turns.values()].map(turn => [turn.number, turn.items]), [
    [0, [0]], [1, [1, 2]], [2, [3, 4]], [3, [5]],
  ]);
  // Removed rows never become the active resume leaf.
  assert.equal(graph.active, 4);
  // Deleted non-user rows are still stitched away.
  const stitched = buildSessionGraph(rows, new Set([2, 3]), true);
  assert.equal(stitched.nodes.has(2), false);
  assert.equal(stitched.nodes.has(3), true);
  assert.equal(stitched.nodes.get(4).parent, 3);
});

test('layoutSessionGraph lays out the shared trunk once, with bounded widths and unique branch lanes', () => {
  const graph = buildSessionGraph(forkedEntries);
  const widths = new Map([[0, 60], [2, 75], [4, -8], [5, 500], [6, 52], [8, NaN]]);
  const size = group => widths.get(group.id);
  const layout = layoutSessionGraph(graph, new Set(), size);
  assert.deepEqual(layout, layoutSessionGraph(graph, new Set(), size));
  assert.deepEqual(layout.order, [0, 2, 4, 5, 6, 8]);
  assert.deepEqual(layout.edges, [[0, 2], [2, 4], [4, 5], [2, 6], [2, 8]]);
  assert.deepEqual([...layout.boxes], [
    [0, {x:0, lane:0, width:60}],
    [2, {x:84, lane:0, width:75}],
    [4, {x:183, lane:0, width:48}],
    [5, {x:255, lane:0, width:320}],
    [6, {x:183, lane:1, width:52}],
    [8, {x:183, lane:2, width:72}],
  ]);
  assert.equal(layout.width, 575);
  assert.equal(layout.lanes, 3);
});

test('layoutSessionGraph never reuses a lane for another alternate branch', () => {
  const graph = buildSessionGraph([
    header,
    entry('start', null, 'user'),
    entry('first', 'start'),
    entry('alternate', 'start'),
    entry('first-first', 'first'),
    entry('first-alternate', 'first'),
    entry('alternate-first', 'alternate'),
    entry('alternate-alternate', 'alternate'),
  ]);
  const {boxes, order, lanes} = layoutSessionGraph(graph);
  assert.deepEqual(order, [0, 1, 2, 4, 5, 3, 6, 7]);
  assert.deepEqual(order.map(id => boxes.get(id).lane), [0, 0, 0, 0, 1, 2, 2, 3]);
  assert.equal(lanes, 4);
  const laneEnds = [];
  for (const {x, lane, width} of boxes.values()) {
    assert.ok(x >= (laneEnds[lane] ?? 0));
    laneEnds[lane] = x + width;
  }
});

test('layoutSessionGraph keeps collapsed groups but never visits or measures their descendants', () => {
  const graph = buildSessionGraph(forkedEntries);
  const calls = [];
  const size = group => { calls.push(group.id); return 60; };
  const collapsed = new Set([4, 8]);
  const layout = layoutSessionGraph(graph, collapsed, size);
  assert.deepEqual(calls, [0, 2, 4, 6, 8]);
  assert.deepEqual(layout.order, calls);
  assert.deepEqual([...layout.boxes.keys()], calls);
  assert.deepEqual(layout.edges, [[0, 2], [2, 4], [2, 6], [2, 8]]);
  assert.deepEqual([...collapsed], [4, 8]);
  assert.deepEqual(graph.groups.get(4).children, [5]);

  const trunk = layoutSessionGraph(graph, new Set([0]));
  assert.deepEqual(trunk.order, [0]);
  assert.deepEqual(trunk.edges, []);
  assert.equal(trunk.lanes, 1);
  assert.deepEqual(layoutSessionGraph(buildSessionGraph([])), {
    boxes:new Map(), edges:[], width:0, lanes:0, order:[],
  });
});

test('buildSessionGraph and layoutSessionGraph are iterative on deep histories', () => {
  const count = 30_000;
  const entries = [header];
  for (let i = 1; i <= count; i++) {
    entries.push(entry(String(i), i === 1 ? null : String(i - 1), i % 2 ? 'user' : 'assistant'));
  }
  const graph = buildSessionGraph(entries);
  const layout = layoutSessionGraph(graph);
  assert.equal(graph.active, count);
  assert.equal(layout.order.length, count / 2 + 1);
  assert.equal(layout.order.at(-1), count - 1);
  assert.equal(layout.lanes, 1);

  const removed = new Set();
  for (let i = 2; i < count; i++) removed.add(i);
  const stitched = buildSessionGraph(entries, removed);
  assert.equal(stitched.nodes.get(count).parent, 1);
  assert.deepEqual(stitched.groups.get(1).items, [1, count]);
});
