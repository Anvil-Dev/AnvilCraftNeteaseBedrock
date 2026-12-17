# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""电力节点随方块实体加载，输电杆只由顶节接入网络。"""

from anvilcraft_scripts.common.drop_recipes import item_name
from anvilcraft_scripts.common.industry import (
    CELLS, CHARGE, CHARGER, CRYSTAL, DISCHARGER, EMPTY, FULL, MID, PLATE, POLE, POLES, POWER, TOP,
)
from anvilcraft_scripts.common.power import Topology


def parts(pos, index=0):
    return [(pos[0], pos[1] + i - index, pos[2]) for i in range(3)]


class Grid(object):
    def __init__(self, world, powered, inventory):
        self.world, self.powered, self.inventory = world, powered, inventory
        self.net = Topology()
        self.changing = set()

    def remove(self, args):
        dim, pos = args["dimension"], (args["x"], args["y"], args["z"])
        name = args["fullName"]
        self.net.remove((dim, pos))
        if name not in POLES or (dim, pos) in self.changing:
            return
        cells = parts(pos, POLES.index(name))
        self.net.remove((dim, cells[2]))
        keys = [(dim, p) for p in cells]
        self.changing.update(keys)
        try:
            for p, kind in zip(cells, POLES):
                if p != pos and self.world.name(dim, p) == kind:
                    self.world.blocks.SetBlockNew(p, {"name": "minecraft:air", "aux": 0}, 0, dim)
        finally:
            self.changing.difference_update(keys)

    def pole(self, dim, pos, name, data):
        cells = parts(pos, POLES.index(name))
        if (dim, pos) in self.changing:
            return
        names = [self.world.name(dim, p) for p in cells]
        if None in names:
            return
        if name == POLE and not data["assembled"]:
            for p, kind, old in zip(cells[1:], POLES[1:], names[1:]):
                if old != kind and (old != "minecraft:air" or not self.world.blocks.SetBlockNew(
                        p, {"name": kind, "aux": 0}, 2, dim)):
                    self.world.mine(dim, pos, name, False)
                    return
            data["assembled"] = True
            return
        if tuple(names) != POLES:
            self.world.blocks.SetBlockNew(pos, {"name": "minecraft:air", "aux": 0}, 0, dim)
            return
        if name == TOP:
            if self.powered(dim, cells[0], -1):
                self.net.remove((dim, pos))
                self.world.active(dim, pos, True, 2)
            else:
                self.net.register((dim, pos), 8, 0)
                self.world.active(dim, pos, not self.net.working((dim, pos)))

    def crystal(self, dim, pos, distance):
        data = self.world.forms.entity_data(dim, pos)
        if data is None or data["recover"]:
            return
        data["recover"] = 4
        amount = 1 << min(3, distance)
        while amount and self.world.name(dim, pos) == CRYSTAL:
            candidates = []
            for _, cell in self.net.candidates(dim, pos, 2):
                delta = [a - b for a, b in zip(pos, cell)]
                if max(map(abs, delta)) <= 2 and self.world.name(dim, cell) == CHARGE:
                    candidates.append((sum(d * d for d in delta), cell))
            remaining = amount
            for _, cell in sorted(candidates):
                target = self.world.forms.entity_data(dim, cell)
                if target is None:
                    continue
                held = target["charge"] or 0
                take = min(128 - held, remaining)
                target["charge"] = held + take
                remaining -= take
                if not remaining:
                    break
            amount //= 2
            pos = pos[0], pos[1] - 1, pos[2]

    def tick(self, dim, pos, name, data):
        key = dim, pos
        if name in POLES:
            self.pole(dim, pos, name, data)
        elif name == CRYSTAL:
            if data["recover"]:
                data["recover"] -= 1
        elif name == POWER:
            config = self.inventory.get(dim, pos).get("config", {})
            self.net.register(key, 2, config.get("supply", 8192))
        elif name == CHARGE:
            frame = ((data["frame"] or 0) + 1) % 10
            data["frame"] = frame
            if frame % 2 == 0:
                history = list(data["history"] or [0] * 10)[1:] + [data["charge"] or 0]
                data["charge"], data["history"] = 0, history
                if not frame:
                    data["output"] = sum(history) // 10
            self.net.register(key, 2, data["output"] or 0)
        elif name == PLATE:
            end = tuple(v + 1 for v in pos)
            entities = self.world.factory.CreateGame(self.world.level).GetEntitiesInSquareArea(None, pos, end, dim)
            living = any(self.world.factory.CreateEngineType(e).GetEngineType() &
                         self.world.api.GetMinecraftEnum().EntityType.Mob for e in entities or ())
            data["duration"] = min(150, max(0, (data["duration"] or 0) + (1 if living else -1)))
            data["power"] = data["duration"] // 10
        elif name in CELLS:
            self.cell(dim, pos, name)

    def cell(self, dim, pos, name):
        key = dim, pos
        record = self.inventory.get(dim, pos)
        charging = name == CHARGER
        required = (EMPTY,) if charging else ((FULL, EMPTY) if record.get("progress") else (FULL,))
        paused = self.powered(dim, pos, -1)
        running = (not paused and not record.get("transfer") and record["items"]
                   and item_name(record["items"][0]) in required)
        self.net.register(key, 0, -70 if charging and running else 0)
        working = self.net.working(key)
        self.world.active(dim, pos, not working, 2 if paused else int(not working))
        if not running or charging and not working:
            return
        record["progress"] = record.get("progress", 0) + 1
        if not charging or record["progress"] >= 1200:
            record["items"] = [dict(newItemName=FULL if charging else EMPTY, newAuxValue=0, count=1)]
        if record["progress"] >= 1200:
            record["progress"] = 0
        if self.inventory.write(dim, pos, record):
            if not charging:
                self.net.register(key, 0, 64)
            elif not record["progress"]:
                self.net.register(key, 0, 0)
            self.world.active(dim, pos, not self.net.working(key))
