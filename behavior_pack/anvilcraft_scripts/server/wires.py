# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""按贴附面查找导线邻居，同一个连通分量使用最强输入。"""

from anvilcraft_scripts.common.industry import CONTROLS, PLATE, WIRE
from anvilcraft_scripts.common.logistics import DIRECTIONS, PORT_FACES, offset
from anvilcraft_scripts.common.magnets import STATE_EVENT


class Wires(object):
    def __init__(self, world, stations):
        self.world = world
        self.stations = stations
        self.seen = set()
        self.frame = -1

    def powered(self, dim, pos, ignored):
        for index, side in enumerate(DIRECTIONS):
            target = offset(pos, side)
            if index != ignored and self.world.name(dim, target) in CONTROLS + (WIRE, PLATE) and self.signal(dim, target, index ^ 1):
                return True
        redstone = self.world.factory.CreateRedStone(self.world.level)
        if not redstone.GetBlockPoweredState(pos, dim) and redstone.GetStrength(pos, dim) <= 0:
            return False
        if ignored == -1 or not redstone.GetStrength(offset(pos, DIRECTIONS[ignored]), dim):
            return True
        return any(redstone.GetStrength(offset(pos, side), dim) > 0
                   for index, side in enumerate(DIRECTIONS) if index != ignored)

    def signal(self, dim, pos, toward):
        name = self.world.name(dim, pos)
        if name in CONTROLS:
            if self.world.facing(dim, pos) != toward ^ 1:
                return 0
            data = self.world.forms.entity_data(dim, pos)
            return (data["power"] or 0) if data is not None else 0
        if name == PLATE:
            data = self.world.forms.entity_data(dim, pos)
            return (data["power"] or 0) if data is not None else 0
        if name == WIRE:
            data = self.world.forms.entity_data(dim, pos)
            if data is None or not ((data["ports"] or 0) & (1 << toward)):
                return 0
            face = self.world.facing(dim, pos)
            if toward not in PORT_FACES[face] or self.connect(dim, pos, face, toward) is not None:
                return 0
            return data["power"] or 0
        if name is None or name == "minecraft:air":
            return 0
        return self.world.factory.CreateRedStone(self.world.level).GetStrength(pos, dim) or 0

    def connect(self, dim, pos, face, side):
        near = offset(pos, DIRECTIONS[side])
        # 拐过支撑块棱边时，对端端口沿本端贴附面的法线。
        for target, attachment, back in ((near, face, side ^ 1), (near, side ^ 1, face),
                                         (offset(near, DIRECTIONS[face]), side ^ 1, face ^ 1),
                                         (offset(near, DIRECTIONS[face ^ 1]), face, side ^ 1),
                                         (offset(near, DIRECTIONS[face]), face, side ^ 1)):
            if self.world.name(dim, target) != WIRE or self.world.facing(dim, target) != attachment:
                continue
            data = self.world.forms.entity_data(dim, target)
            if data is not None and not ((data["disabled"] or 0) & (1 << back)):
                return target

    def tick(self, dim, pos):
        tick = self.stations.tick
        if self.frame != tick:
            self.frame = tick
            self.seen.clear()
        queue, nodes, power = [pos], [], 0
        while queue:
            cell = queue.pop()
            if (dim, cell) in self.seen or self.world.name(dim, cell) != WIRE:
                continue
            self.seen.add((dim, cell))
            face = self.world.facing(dim, cell)
            support = offset(cell, DIRECTIONS[face])
            if self.world.name(dim, support) in ("minecraft:air", "minecraft:water", "minecraft:lava"):
                self.world.mine(dim, cell, WIRE, False)
                continue
            data = self.world.forms.entity_data(dim, cell)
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
                    if self.world.name(dim, near) == WIRE:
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
                self.world.system.BroadcastToAllClient(STATE_EVENT, {
                    "dimensionId": dim, "pos": list(cell), "ports": mask, "lit": power > 0})

    def edit(self, player, dim, pos, args):
        face = self.world.facing(dim, pos)
        data = self.world.forms.entity_data(dim, pos)
        if data is None:
            return
        if self.stations.factory.CreatePlayer(player).isSneaking():
            for step in range(1, 6):
                other = (face + step) % 6
                support = self.world.name(dim, offset(pos, DIRECTIONS[other]))
                if support and support not in (WIRE, "minecraft:air", "minecraft:water"):
                    self.world.forms.update(dim, pos, other)
                    return
            return
        hit = [args.get("click" + axis, 0.5) - 0.5 for axis in "XYZ"]
        side = max(PORT_FACES[face], key=lambda i: sum(a * b for a, b in zip(hit, DIRECTIONS[i])))
        data["disabled"] = (data["disabled"] or 0) ^ (1 << side)
