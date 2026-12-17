# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""落砧破坏与工业机器的服务端交互。"""

from math import floor
from random import random

from anvilcraft_scripts.common.industry import (
    CHAIN, CONTROLS, CRATE, CRYSTAL, CUTTERS, DEVOURER, ELECTRIC, MACHINES, PLACER, PLATE, PRODUCTION, PROTECTED, SUPPRESSED, TRAP, WIRE, columns,
)
from anvilcraft_scripts.common.logistics import COLLECTION_AREA, DIRECTIONS, offset
from anvilcraft_scripts.common.magnets import STATE_EVENT
from anvilcraft_scripts.server.inventory import Inventories
from anvilcraft_scripts.server.wires import Wires
from anvilcraft_scripts.server.power_grid import Grid
from anvilcraft_scripts.server.production import Production
from anvilcraft_scripts.server.signals import control_tick
from anvilcraft_scripts.server.placement import fish, harvest, place


class Automation(object):
    def __init__(self, logistics):
        self.flow = logistics
        self.forms = logistics._forms
        self.stations = logistics._stations
        self.factory, self.level = self.stations.factory, self.stations.level
        self.blocks = self.factory.CreateBlockInfo(self.level)
        self.name = logistics._name
        self.busy = self.stations.busy
        self.system = self.stations._system
        self.wires = Wires(self)
        self.grid = Grid(self)
        self.production = Production(self)
        self.moves = Inventories(self.factory, self.level, self.stations._log, "anvilcraft:descend_v1")

    def active(self, dim, pos, value, variant=None):
        data = self.forms.entity_data(dim, pos)
        variant = int(value) if variant is None else variant
        if data is None or data["active"] == value and data["model"] == variant:
            return
        data["active"], data["model"] = value, variant
        self.system.BroadcastToAllClient(STATE_EVENT, {"pos": list(pos), "dimensionId": dim, "lit": variant})

    def powered(self, dim, pos, ignored):
        for index, side in enumerate(DIRECTIONS):
            target = offset(pos, side)
            if index != ignored and self.name(dim, target) in CONTROLS + (WIRE, PLATE) and self.wires.signal(dim, target, index ^ 1):
                return True
        redstone = self.factory.CreateRedStone(self.level)
        if not redstone.GetBlockPoweredState(pos, dim) and redstone.GetStrength(pos, dim) <= 0:
            return False
        if ignored == -1 or not redstone.GetStrength(offset(pos, DIRECTIONS[ignored]), dim):
            return True
        return any(redstone.GetStrength(offset(pos, side), dim) > 0
                   for index, side in enumerate(DIRECTIONS) if index != ignored)

    def random_tick(self, args):
        fish(self, args)

    def tick(self, args):
        name = args["blockName"]
        if name not in MACHINES:
            return
        dim = args["dimension"]
        pos = args["posX"], args["posY"], args["posZ"]
        if (dim, pos) in self.busy or self.name(dim, pos) != name:
            return
        data = self.forms.entity_data(dim, pos)
        if data is None:
            return
        self.busy.add((dim, pos))
        try:
            if not self.flow.transfer.recover(dim, pos):
                return
            if name == DEVOURER and self.flow._record(dim, pos)["items"]:
                self.flow._refund_locked(dim, pos)
        finally:
            self.busy.remove((dim, pos))
        if name == TRAP:
            return
        if name in PRODUCTION:
            self.production.tick(dim, pos, name, data)
            return
        if name in ELECTRIC:
            self.grid.tick(dim, pos, name, data)
            return
        if name == WIRE:
            self.wires.tick(dim, pos)
            return
        if name == CRATE:
            record = self.flow._record(dim, pos)
            dispose = any(self.name(dim, offset(pos, side)) == "anvilcraft:void_matter_block" for side in DIRECTIONS)
            if bool(record.get("dispose")) != dispose:
                record.update(dispose=dispose, logistics=True)
                self.stations.inventory.write(dim, pos, record)
            return
        facing = self.flow._facing(dim, pos)
        if name in CONTROLS:
            control_tick(self, name, dim, pos, facing, data)
            return
        signal = self.powered(dim, pos, facing)
        if data["hold"]:
            data["hold"] -= 1
            if data["hold"]:
                return
        rising = signal and not data["active"]
        self.active(dim, pos, signal)
        if rising and name == PLACER:
            place(self, dim, pos, facing, 1)
        if rising and name == DEVOURER:
            self.devour(dim, pos, facing, 1, False)

    def impact(self, dim, pos, expected, distance):
        name = self.stations._name(dim, pos)
        if not name or expected and expected != name:
            return False
        if self.stations._name(dim, offset(pos, DIRECTIONS[0])) in CUTTERS:
            if (dim, pos) not in self.busy:
                self.mine(dim, pos, name, False)
            return True
        if name == CRYSTAL:
            self.grid.crystal(dim, pos, distance)
            return True
        if name == TRAP:
            harvest(self, dim, pos, True)
            return True
        if name == PLACER:
            self.active(dim, pos, True)
            data = self.forms.entity_data(dim, pos)
            if data is not None:
                data["hold"] = 4
                place(self, dim, pos, self.flow._facing(dim, pos), min(5, distance + 2))
            return True
        if name == DEVOURER:
            self.devour(dim, pos, self.flow._facing(dim, pos), min(distance + 2, 4), True)
            return True
        return False

    def mine(self, dim, pos, name, suppress):
        if not name or name in PROTECTED or not name.startswith(("minecraft:", "anvilcraft:")):
            return False
        if self.name(dim, pos) != name or (dim, pos) in self.busy:
            return False
        # 销毁模式由引擎结算矿物、容器和关联方块的掉落，禁止再次手工生成方块物品。
        mode = 0 if suppress and name in SUPPRESSED and random() > 0.05 else 1
        return self.blocks.SetBlockNew(pos, {"name": "minecraft:air", "aux": 0}, mode, dim)

    def devour(self, dim, pos, facing, radius, falling):
        key = dim, pos
        if key in self.busy or self.name(dim, pos) != DEVOURER:
            return
        direction = DIRECTIONS[facing]
        output = offset(pos, DIRECTIONS[facing ^ 1])
        self.busy.add(key)
        try:
            self.active(dim, pos, True)
            if falling:
                self.forms.entity_data(dim, pos)["hold"] = 4
            targets = []
            for (x, y, z), count in columns(pos, direction, radius):
                top = y
                for step in range(1, 9):
                    if self.name(dim, (x, y + step, z)) not in CHAIN:
                        break
                    top += 1
                for h in range(top, y - count, -1):
                    cell = x, h, z
                    name = self.name(dim, cell)
                    if name and name not in PROTECTED and cell != pos:
                        targets.append((cell, name))
            for cell, name in targets:
                if self.name(dim, pos) != DEVOURER:
                    return
                if self.mine(dim, cell, name, True):
                    self.collect(dim, pos, cell, output)
            if falling and facing == 0:
                self.descend(dim, pos)
        finally:
            self.busy.remove(key)
            self.flow._orphan(dim, pos)

    def collect(self, dim, pos, cell, output):
        container = self.flow.containers.contains(dim, output)
        clear = self.flow._clear_center(dim, output)
        if not container and not clear:
            return
        for drop in self.flow._drops.snapshot(COLLECTION_AREA, dim, cell):
            if tuple(int(floor(v)) for v in drop.pos) != cell:
                continue
            entity = self.factory.CreatePos(drop.entity)
            if container:
                if not self.flow.capture(dim, pos, cell, drop):
                    continue
                self.flow._send_share(dim, pos, output, drop.item["count"], DEVOURER)
            elif entity:
                entity.SetFootPos(tuple(v + 0.5 for v in output))
            record = self.flow._record(dim, pos)
            if record["items"] and not record.get("transfer"):
                items, record["items"] = record["items"], []
                target = output if clear else cell
                self.flow._drops.commit(dim, pos, record, [(tuple(v + 0.5 for v in target), item) for item in items])

    def descend(self, dim, pos):
        below = offset(pos, DIRECTIONS[0])
        if (self.name(dim, below) != "minecraft:air" or self.name(dim, pos) != DEVOURER
                or self.flow._record(dim, pos).get("transfer")):
            return
        if self.moves.write(dim, pos, {"items": [], "target": list(below)}):
            if not self.blocks.SetBlockNew(pos, {"name": "minecraft:air", "aux": 0}, 0, dim):
                self.moves.write(dim, pos, None)
                return
            self.resume_move(dim, pos, below)

    def advance(self, tick):
        self.production.spawned_items()
        if tick % 15 == 0:
            for dim, pos, record in self.moves.scan(16):
                self.resume_move(dim, pos, tuple(record["target"]))

    def resume_move(self, dim, pos, below):
        original = self.name(dim, pos)
        target = self.name(dim, below)
        if original is None or target is None:
            return
        if original == DEVOURER:
            self.moves.write(dim, pos, None)
            return
        if target != DEVOURER:
            if target != "minecraft:air":
                if original != "minecraft:air":
                    return
                below = pos
            if not self.blocks.SetBlockNew(below, {"name": DEVOURER, "aux": 0}, 2, dim):
                return
        self.active(dim, below, True)
        data = self.forms.entity_data(dim, below)
        if data is not None:
            data["hold"] = 4
        self.moves.write(dim, pos, None)
