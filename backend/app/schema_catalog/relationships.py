"""Permission-filtered, complete FK graph; never invent join predicates."""
from __future__ import annotations
from collections import deque


def relationship_groups(catalog, metadata):
    """Return complete declared groups only if every endpoint is visible."""
    columns = {name: set(item["columns"]) for name, item in metadata.items()}
    result = []
    for name in sorted(columns):
        info = catalog.table(name)
        if info is None:
            continue
        for group in info.foreign_key_groups or [[fk] for fk in info.foreign_keys]:
            if not group:
                continue
            target = group[0]["referenced_table"]
            if target not in columns or not all(
                fk["referenced_table"] == target and fk["column"] in columns[name]
                and fk["referenced_column"] in columns[target] for fk in group
            ):
                continue
            result.append((name, target, tuple((fk["column"], fk["referenced_column"]) for fk in group)))
    return result


def expand_paths(seeds, groups):
    """Connect unique shortest table paths; leave ambiguous alternatives to planning.

    Multiple FK groups between the same tables remain explicit alternatives.
    No graph path authorizes a join or establishes its business meaning.
    """
    neighbours = {}
    for left, right, _ in groups:
        if left != right:
            neighbours.setdefault(left, set()).add(right)
            neighbours.setdefault(right, set()).add(left)
    expanded = list(dict.fromkeys(seeds))
    for i, start in enumerate(seeds):
        for goal in seeds[i+1:]:
            queue = deque([start])
            distances = {start: 0}
            ways = {start: 1}
            parent = {}
            while queue:
                node = queue.popleft()
                for nxt in sorted(neighbours.get(node, ())):
                    distance = distances[node] + 1
                    if nxt not in distances:
                        distances[nxt] = distance
                        ways[nxt] = ways[node]
                        parent[nxt] = node
                        queue.append(nxt)
                    elif distances[nxt] == distance:
                        ways[nxt] = min(2, ways[nxt] + ways[node])
            if ways.get(goal) != 1:
                continue
            node = goal
            path = [node]
            while node != start:
                node = parent[node]
                path.append(node)
            for node in reversed(path):
                if node not in expanded:
                    expanded.append(node)
    return expanded
