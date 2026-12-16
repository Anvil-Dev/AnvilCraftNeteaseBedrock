# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""按贴附面查找导线邻居，同一个连通分量使用最强输入。"""

from anvilcraft_scripts.common.industry import CONTROLS, PLATE, WIRE
from anvilcraft_scripts.common.logistics import DIRECTIONS, PORT_FACES, offset
from anvilcraft_scripts.common.magnets import STATE_EVENT


class Wires(object):
    def __init__(self, machines):
        self.m = machines
        self.seen = set()
        self.frame = -1

    def signal(self, dim, pos, toward):
        name = self.m.name(dim, pos)
        if name in CONTROLS:
            if self.m.flow._facing(dim, pos) != toward ^ 1:
                return 0
            data = self.m.forms.entity_data(dim, pos)
            return (data["power"] or 0) if data is not None else 0
        if name == PLATE:
            data = self.m.forms.entity_data(dim, pos)
            return (data["power"] or 0) if data is not None else 0
        if name == WIRE:
            data = self.m.forms.entity_data(dim, pos)
            if data is None or not ((data["ports"] or 0) & (1 << toward)):
                return 0
            face = self.m.flow._facing(dim, pos)
            if toward not in PORT_FACES[face] or self.connect(dim, pos, face, toward) is not None:
                return 0
            return data["power"] or 0
        if name is None or name == "minecraft:air":
            return 0
        return self.m.factory.CreateRedStone(self.m.level).GetStrength(pos, dim) or 0

    def connect(self, dim, pos, face, side):
        near = offset(pos, DIRECTIONS[side])
        # 拐过支撑块棱边时，对端端口沿本端贴附面的法线。
        for target, attachment, back in ((near, face, side ^ 1), (near, side ^ 1, face),
                                         (offset(near, DIRECTIONS[face]), side ^ 1, face ^ 1),
                                         (offset(near, DIRECTIONS[face ^ 1]), face, side ^ 1),
                                         (offset(near, DIRECTIONS[face]), face, side ^ 1)):
            if self.m.name(dim, target) != WIRE or self.m.flow._facing(dim, target) != attachment:
                continue
            data = self.m.forms.entity_data(dim, target)
            if data is not None and not ((data["disabled"] or 0) & (1 << back)):
                return target

    def tick(self, dim, pos):
        tick = self.m.stations.tick
        if self.frame != tick:
            self.frame = tick
            self.seen.clear()
        queue, nodes, power = [pos], [], 0
        while queue:
            cell = queue.pop()
            if (dim, cell) in self.seen or self.m.name(dim, cell) != WIRE:
                continue
            self.seen.add((dim, cell))
            face = self.m.flow._facing(dim, cell)
            support = offset(cell, DIRECTIONS[face])
            if self.m.name(dim, support) in ("minecraft:air", "minecraft:water", "minecraft:lava"):
                self.m.mine(dim, cell, WIRE, False)
                continue
            data = self.m.forms.entity_data(dim, cell)
            if data is None:
                continue
            mask, disabled = 0, data["disabled"] or 0
            power = max(power, self.signal(dim, support, face ^ 1))
            for side in PORT_FACES[face]:
                if disabled & (1 << side):
                    continue
                other = self.connect(dim, cell, face, side)
                if other is not None:
                    queue.append(other)
                    mask |= 1 << side
                else:
                    near = offset(cell, DIRECTIONS[side])
                    if self.m.name(dim, near) == WIRE:
                        continue
                    strength = self.signal(dim, near, side ^ 1)
                    if strength:
                        mask |= 1 << side
                        power = max(power, strength)
            if not mask:
                axis = data["axis"] if data["axis"] in PORT_FACES[face] else PORT_FACES[face][0]
                mask = 3 << (axis & ~1)
            elif not mask & (mask - 1):
                mask |= 1 << ((mask.bit_length() - 1) ^ 1)
            nodes.append((cell, data, mask & ~disabled))
        for cell, data, mask in nodes:
            if data["ports"] != mask or data["power"] != power:
                data["ports"], data["power"] = mask, power
                self.m.system.BroadcastToAllClient(STATE_EVENT, {
                    "dimensionId": dim, "pos": list(cell), "ports": mask, "lit": power > 0})
