# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""电网按区块检索相交的供电范围，节点变化时只拆分受影响的连通分量。"""

from collections import defaultdict


class Topology(object):
    def __init__(self):
        self.chunks = defaultdict(set)
        self.edges = {}
        self.radii = {}
        self.groups = {}
        self.power = {}
        self.balances = {}

    def candidates(self, dim, pos, reach):
        x, _, z = pos
        for cx in range((x - reach) // 16, (x + reach) // 16 + 1):
            for cz in range((z - reach) // 16, (z + reach) // 16 + 1):
                for key in self.chunks.get((dim, cx, cz), ()):
                    yield key

    def register(self, key, radius, power):
        if self.radii.get(key) == radius:
            if self.power[key] != power:
                self.balances[self.groups[key]] += power - self.power[key]
                self.power[key] = power
            return
        self.remove(key)
        dim, pos = key
        edges = set()
        for other in self.candidates(dim, pos, radius + 8):
            if max(abs(a - b) for a, b in zip(pos, other[1])) <= radius + self.radii[other]:
                edges.add(other)
                self.edges[other].add(key)
        self.chunks[dim, pos[0] // 16, pos[2] // 16].add(key)
        self.edges[key], self.radii[key], self.power[key] = edges, radius, power
        self.rebuild(set([key]))

    def remove(self, key):
        if key not in self.edges:
            return
        dim, (x, y, z) = key
        chunk = dim, x // 16, z // 16
        self.chunks[chunk].remove(key)
        if not self.chunks[chunk]:
            del self.chunks[chunk]
        edges = self.edges.pop(key)
        for other in edges:
            self.edges[other].remove(key)
        del self.radii[key], self.power[key]
        self.balances.pop(self.groups.pop(key), None)
        self.rebuild(edges)

    def rebuild(self, seeds):
        while seeds:
            root = seeds.pop()
            pending, visited, total = [root], set(), 0
            while pending:
                node = pending.pop()
                if node in visited:
                    continue
                visited.add(node)
                self.balances.pop(self.groups.get(node), None)
                self.groups[node] = root
                total += self.power[node]
                pending.extend(self.edges[node] - visited)
            self.balances[root] = total
            seeds.difference_update(visited)

    def working(self, key):
        return key in self.groups and self.balances[self.groups[key]] >= 0

    def unload(self, dim, x, z):
        for key in list(self.chunks.get((dim, x, z), ())):
            self.remove(key)
