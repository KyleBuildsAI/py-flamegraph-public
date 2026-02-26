"""Generate self-contained interactive HTML flame graph.

Produces an HTML file with inline D3.js-based flame graph visualization.
Features:
- Click to zoom into any subtree
- Search/filter function names
- Hover tooltip with stats (function, time, percentage)
- Color coding: warm (orange/red) for user code, cool (blue) for stdlib,
  gray for third-party code
"""

from __future__ import annotations

import html
import json
from typing import Any

from py_flamegraph.folder import FoldedData, FoldedStack


def _build_tree(folded: FoldedData) -> dict[str, Any]:
    """Build a hierarchical tree structure from folded stacks.

    Each node has: name, value (time), count, origin, children.
    """
    root: dict[str, Any] = {
        "name": "root",
        "value": 0.0,
        "count": 0,
        "origin": "user",
        "children": [],
    }

    for entry in folded.entries:
        node = root
        for i, frame in enumerate(entry.frames):
            origin = entry.origins[i] if i < len(entry.origins) else "user"
            child = None
            for c in node["children"]:
                if c["name"] == frame:
                    child = c
                    break
            if child is None:
                child = {
                    "name": frame,
                    "value": 0.0,
                    "count": 0,
                    "origin": origin,
                    "children": [],
                }
                node["children"].append(child)
            node = child

        # Add time to the leaf node
        node["value"] += entry.time
        node["count"] += entry.count

    # Propagate values up: each parent's value is at least the sum of children
    def _propagate(n: dict[str, Any]) -> float:
        child_sum = sum(_propagate(c) for c in n["children"])
        n["value"] = max(n["value"], child_sum)
        return n["value"]

    _propagate(root)

    # Set root value to total time
    if folded.total_time > 0:
        root["value"] = folded.total_time

    return root


_FLAMEGRAPH_JS = r"""
(function() {
  var data = __DATA__;
  var totalTime = data.value || 1;
  var container = document.getElementById('flamegraph');
  var tooltip = document.getElementById('tooltip');
  var searchBox = document.getElementById('search');
  var breadcrumb = document.getElementById('breadcrumb');
  var currentRoot = data;
  var history = [];
  var searchTerm = '';
  var WIDTH = container.clientWidth || 1200;
  var ROW_HEIGHT = 20;
  var FONT_SIZE = 11;

  function originColor(origin, highlight) {
    if (highlight) {
      return '#ff69b4';
    }
    switch(origin) {
      case 'user': return '#ff6633';
      case 'stdlib': return '#3399cc';
      case 'thirdparty': return '#999999';
      default: return '#ff6633';
    }
  }

  function originColorHover(origin) {
    switch(origin) {
      case 'user': return '#ff8855';
      case 'stdlib': return '#55bbee';
      case 'thirdparty': return '#bbbbbb';
      default: return '#ff8855';
    }
  }

  function computeDepth(node) {
    if (!node.children || node.children.length === 0) return 1;
    var maxChild = 0;
    for (var i = 0; i < node.children.length; i++) {
      var d = computeDepth(node.children[i]);
      if (d > maxChild) maxChild = d;
    }
    return maxChild + 1;
  }

  function render(root) {
    container.innerHTML = '';
    var depth = computeDepth(root);
    var svgHeight = depth * ROW_HEIGHT + 10;
    container.style.height = svgHeight + 'px';

    var svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('width', WIDTH);
    svg.setAttribute('height', svgHeight);
    svg.style.display = 'block';
    container.appendChild(svg);

    var rootVal = root.value || 1;

    function drawNode(node, x, y, width) {
      if (width < 0.5) return;
      var matchesSearch = searchTerm && node.name.toLowerCase().indexOf(searchTerm) >= 0;
      var dimmed = searchTerm && !matchesSearch;

      var rect = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
      rect.setAttribute('x', x);
      rect.setAttribute('y', svgHeight - y - ROW_HEIGHT);
      rect.setAttribute('width', Math.max(width - 1, 0.5));
      rect.setAttribute('height', ROW_HEIGHT - 2);
      rect.setAttribute('rx', 2);

      var baseColor = originColor(node.origin, matchesSearch);
      var hoverColor = originColorHover(node.origin);
      rect.setAttribute('fill', baseColor);
      if (dimmed) rect.setAttribute('opacity', '0.4');

      rect.style.cursor = 'pointer';
      rect.addEventListener('mouseenter', function(e) {
        if (!dimmed) rect.setAttribute('fill', hoverColor);
        var pct = ((node.value / totalTime) * 100).toFixed(2);
        tooltip.innerHTML = '<b>' + escapeHtml(node.name) + '</b><br>' +
          'Time: ' + node.value.toFixed(4) + 's (' + pct + '%)<br>' +
          'Calls: ' + node.count;
        tooltip.style.display = 'block';
      });
      rect.addEventListener('mousemove', function(e) {
        tooltip.style.left = (e.pageX + 12) + 'px';
        tooltip.style.top = (e.pageY - 10) + 'px';
      });
      rect.addEventListener('mouseleave', function() {
        rect.setAttribute('fill', baseColor);
        tooltip.style.display = 'none';
      });
      rect.addEventListener('click', function() {
        if (node.children && node.children.length > 0) {
          history.push(currentRoot);
          currentRoot = node;
          render(currentRoot);
          updateBreadcrumb();
        }
      });
      svg.appendChild(rect);

      if (width > 40) {
        var text = document.createElementNS('http://www.w3.org/2000/svg', 'text');
        text.setAttribute('x', x + 3);
        text.setAttribute('y', svgHeight - y - ROW_HEIGHT + 14);
        text.setAttribute('font-size', FONT_SIZE);
        text.setAttribute('fill', '#fff');
        text.setAttribute('pointer-events', 'none');
        var label = node.name;
        var maxChars = Math.floor(width / 7);
        if (label.length > maxChars) label = label.substring(0, maxChars - 1) + '\u2026';
        text.textContent = label;
        if (dimmed) text.setAttribute('opacity', '0.4');
        svg.appendChild(text);
      }

      if (node.children && node.children.length > 0) {
        var childX = x;
        var sorted = node.children.slice().sort(function(a, b) { return b.value - a.value; });
        for (var i = 0; i < sorted.length; i++) {
          var child = sorted[i];
          var childWidth = (child.value / rootVal) * WIDTH;
          drawNode(child, childX, y + ROW_HEIGHT, childWidth);
          childX += childWidth;
        }
      }
    }

    drawNode(root, 0, 0, WIDTH);
  }

  function escapeHtml(s) {
    var d = document.createElement('div');
    d.textContent = s;
    return d.innerHTML;
  }

  function updateBreadcrumb() {
    var parts = [];
    var stack = history.concat([currentRoot]);
    for (var i = 0; i < stack.length; i++) {
      (function(idx) {
        var a = document.createElement('a');
        a.href = '#';
        a.textContent = stack[idx].name === 'root' ? 'all' : stack[idx].name;
        a.addEventListener('click', function(e) {
          e.preventDefault();
          currentRoot = stack[idx];
          history = stack.slice(0, idx);
          render(currentRoot);
          updateBreadcrumb();
        });
        parts.push(a);
      })(i);
    }
    breadcrumb.innerHTML = '';
    for (var i = 0; i < parts.length; i++) {
      if (i > 0) breadcrumb.appendChild(document.createTextNode(' > '));
      breadcrumb.appendChild(parts[i]);
    }
  }

  searchBox.addEventListener('input', function() {
    searchTerm = searchBox.value.toLowerCase().trim();
    render(currentRoot);
  });

  document.getElementById('reset-btn').addEventListener('click', function() {
    history = [];
    currentRoot = data;
    searchTerm = '';
    searchBox.value = '';
    render(currentRoot);
    updateBreadcrumb();
  });

  window.addEventListener('resize', function() {
    WIDTH = container.clientWidth || 1200;
    render(currentRoot);
  });

  render(currentRoot);
  updateBreadcrumb();
})();
"""


_HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>py-flamegraph: {title}</title>
<style>
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  body {{ font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; background: #1a1a2e; color: #e0e0e0; }}
  .header {{ background: #16213e; padding: 12px 20px; display: flex; align-items: center; gap: 16px; flex-wrap: wrap; }}
  .header h1 {{ font-size: 16px; color: #e94560; white-space: nowrap; }}
  .header .info {{ font-size: 12px; color: #888; }}
  .toolbar {{ padding: 8px 20px; background: #0f3460; display: flex; gap: 10px; align-items: center; }}
  .toolbar input {{ padding: 5px 10px; border: 1px solid #555; background: #1a1a2e; color: #e0e0e0; border-radius: 4px; font-size: 13px; width: 250px; }}
  .toolbar button {{ padding: 5px 14px; border: none; background: #e94560; color: #fff; border-radius: 4px; cursor: pointer; font-size: 13px; }}
  .toolbar button:hover {{ background: #c73650; }}
  #breadcrumb {{ padding: 6px 20px; font-size: 12px; background: #16213e; }}
  #breadcrumb a {{ color: #53a8b6; text-decoration: none; }}
  #breadcrumb a:hover {{ text-decoration: underline; }}
  #flamegraph {{ padding: 10px 20px; overflow-x: auto; }}
  #tooltip {{ position: absolute; display: none; background: rgba(22, 33, 62, 0.95); border: 1px solid #e94560; padding: 8px 12px; border-radius: 6px; font-size: 12px; pointer-events: none; z-index: 100; max-width: 400px; line-height: 1.5; }}
  .legend {{ padding: 10px 20px; font-size: 12px; display: flex; gap: 20px; }}
  .legend span {{ display: inline-flex; align-items: center; gap: 5px; }}
  .legend .swatch {{ width: 14px; height: 14px; border-radius: 3px; display: inline-block; }}
</style>
</head>
<body>
<div class="header">
  <h1>py-flamegraph</h1>
  <span class="info">{script} | mode: {mode} | total: {total_time:.4f}s | stacks: {stack_count}</span>
</div>
<div class="toolbar">
  <input type="text" id="search" placeholder="Search function names...">
  <button id="reset-btn">Reset Zoom</button>
</div>
<div id="breadcrumb"></div>
<div class="legend">
  <span><span class="swatch" style="background:#ff6633"></span> User code</span>
  <span><span class="swatch" style="background:#3399cc"></span> Standard library</span>
  <span><span class="swatch" style="background:#999999"></span> Third-party</span>
</div>
<div id="flamegraph"></div>
<div id="tooltip"></div>
<script>
{js_code}
</script>
</body>
</html>"""


def render_html(folded: FoldedData) -> str:
    """Generate a self-contained HTML flame graph from folded stack data.

    The output is a single HTML file with all JavaScript and CSS inlined.
    No external dependencies are required to view it.

    Args:
        folded: Folded stack data from the folder module.

    Returns:
        Complete HTML string.
    """
    tree = _build_tree(folded)
    tree_json = json.dumps(tree)
    js_code = _FLAMEGRAPH_JS.replace("__DATA__", tree_json)

    return _HTML_TEMPLATE.format(
        title=html.escape(folded.script or "profile"),
        script=html.escape(folded.script or "unknown"),
        mode=html.escape(folded.mode),
        total_time=folded.total_time,
        stack_count=len(folded.entries),
        js_code=js_code,
    )


def render_to_file(folded: FoldedData, output_path: str) -> str:
    """Render flame graph HTML and write to a file.

    Args:
        folded: Folded stack data.
        output_path: Destination file path.

    Returns:
        The absolute path of the written file.
    """
    import os
    content = render_html(folded)
    abs_path = os.path.abspath(output_path)
    with open(abs_path, "w", encoding="utf-8") as f:
        f.write(content)
    return abs_path
