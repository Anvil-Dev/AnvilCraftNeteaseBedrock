# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""按供电和红石边沿执行批量加工，产物在发出前与扣料一起保存。"""

from math import floor

from anvilcraft_scripts.common.batch import aux, recipe_plan
from anvilcraft_scripts.common.drop_recipes import TABLES, item_name
from anvilcraft_scripts.common.industry import COLLECTOR, CUTTER
from anvilcraft_scripts.common.logistics import COLLECTION_AREA, DIRECTIONS, LOGISTICS, SIMPLE_FORMS, offset
from anvilcraft_scripts.server.inventory import insert

RADII = (1, 2, 4, 8)
INTERVALS = (0, 2, 10, 60)
POWER_COST = ((8, 12, 20, 32), (5, 8, 12, 20), (3, 5, 8, 12), (2, 3, 5, 8))


class Production(object):
    def __init__(self, machines):
        self.m = machines
        self.flow = machines.flow
        self.net = machines.grid.net
        self.cache = {}
        self.spawned = set()

    def tick(self, dim, pos, name, data):
        key = dim, pos
        signal = self.m.powered(dim, pos, -1)
        record = self.flow._record(dim, pos)
        config = record.get("config", {})
        cost = 4
        if name == COLLECTOR:
            cost = 0 if signal else POWER_COST[config.get("interval", 1)][config.get("radius", 0)]
        self.net.register(key, 0, -cost)
        working = self.net.working(key)
        model = int(not working)
        if name == COLLECTOR and working and signal:
            model = 2
        elif name != COLLECTOR:
            model += {0: 2, 1: 4}.get(self.flow._facing(dim, pos), 0)
        self.m.active(dim, pos, not working, model)
        self.m.busy.add(key)
        try:
            if name == COLLECTOR:
                interval = INTERVALS[config.get("interval", 1)] or 5
                if signal or not working:
                    data["cd"] = interval
                elif (data["cd"] or 0) > 1:
                    data["cd"] -= 1
                else:
                    data["cd"] = interval
                    self.collect(dim, pos, RADII[config.get("radius", 0)])
                return
            rising = signal and not data["high"]
            data["high"] = signal
            data["cd"] = max(0, (data["cd"] or 0) - 1)
            if record.get("dispatch"):
                self.dispatch(dim, pos, record)
            elif working and rising and not data["cd"] and self.craft(dim, pos, name, record):
                data["cd"] = 8
        finally:
            self.m.busy.remove(key)
            self.flow._orphan(dim, pos)

    def collect(self, dim, pos, radius):
        minimum = tuple(v - radius for v in pos)
        maximum = tuple(v + radius + 1 for v in pos)
        game = self.m.factory.CreateGame(self.m.level)
        for entity in sorted(set(game.GetEntitiesInSquareArea(None, minimum, maximum, dim) or ())):
            self.capture(dim, pos, radius, entity)

    def capture(self, dim, pos, radius, entity):
        kind = self.m.factory.CreateEngineType(entity)
        if not kind or kind.GetEngineTypeStr() != "minecraft:item":
            return
        feet = self.m.factory.CreatePos(entity).GetFootPos()
        if not feet or any(abs(a - b - 0.5) > radius + 0.5 for a, b in zip(feet, pos)):
            return
        cell = tuple(int(floor(v)) for v in feet)
        drop = self.flow._drops._read(entity, COLLECTION_AREA, dim, cell)
        if drop and self.m.name(dim, pos) == COLLECTOR:
            self.flow.capture(dim, pos, cell, drop)

    def spawned_items(self):
        spawned, self.spawned = self.spawned, set()
        for dim, cell, entity in spawned:
            for key in self.net.candidates(dim, cell, 8):
                _, pos = key
                if (key in self.m.busy or self.m.name(dim, pos) != COLLECTOR or not self.net.working(key)
                        or self.m.powered(dim, pos, -1)):
                    continue
                config = self.flow._record(dim, pos).get("config", {})
                if config.get("interval", 1) != 0:
                    continue
                self.m.busy.add(key)
                try:
                    self.capture(dim, pos, RADII[config.get("radius", 0)], entity)
                finally:
                    self.m.busy.remove(key)
                    self.flow._orphan(dim, pos)

    def plans(self, name, record):
        stacks = record["items"]
        if not stacks or record.get("dispatch"):
            return []
        tag = "stonecutter" if name == CUTTER else "crafting_table"
        key = item_name(stacks[0]), tag, aux(stacks[0])
        if key not in self.cache:
            if len(self.cache) >= 128:
                self.cache.clear()
            api = self.m.factory.CreateRecipe(self.m.level)
            self.cache[key] = api.GetRecipesByInput(*key) or []
        items = self.m.factory.CreateItem(self.m.level)
        tags = lambda s: items.GetItemTags(item_name(s), aux(s)) or []
        plans = []
        for recipe in self.cache[key]:
            plan = recipe_plan(recipe, stacks, tags, name == CUTTER, record.get("layout"))
            if plan and plan not in plans:
                plans.append(plan)
        return plans

    def craft(self, dim, pos, name, record):
        plans = self.plans(name, record)
        if not plans:
            return False
        uses, outputs = plans[record.get("recipe", 0) % len(plans)]
        direction = DIRECTIONS[self.flow._facing(dim, pos)]
        target = offset(pos, direction)
        if (dim, target) in self.m.busy or self.m.name(dim, target) is None:
            return False
        stacks = []
        for output in outputs:
            maximum = self.m.stations.maximum(output)
            for i in range(0, output["count"], maximum):
                stacks.append(dict(output, count=min(maximum, output["count"] - i)))
        remaining = [dict(s, count=s["count"] - n) for s, n in zip(record["items"], uses) if s["count"] > n]
        if self.flow._container_at(dim, target):
            native = self.flow._native(dim, target)
            dest = self.flow._record(dim, target)
            dest_name = self.m.name(dim, target)
            if not native and dest_name not in TABLES + LOGISTICS:
                return False
            if native:
                dest["items"] = [s for s in native[1] if s]
            for stack in stacks:
                if native:
                    contents, take = insert(dest["items"], stack, len(native[1]), self.m.stations.maximum(stack))
                else:
                    if dest.get("transfer") or dest.get("dispatch"):
                        return False
                    contents, take = self.flow._accept(dest, dest_name, stack)
                if take != stack["count"]:
                    return False
                dest["items"] = contents
                if dest_name in SIMPLE_FORMS:
                    dest["simple_first"] = True
            record.update(items=stacks, dispatch=list(target), remaining=remaining)
            if not self.m.stations.inventory.write(dim, pos, record):
                return False
            self.dispatch(dim, pos, record)
            return True
        if not self.flow._clear_center(dim, target):
            return False
        record["items"] = remaining
        point = tuple(v + 0.5 for v in target)
        motion = tuple(v * 0.25 for v in direction)
        return self.flow._drops.commit(dim, pos, record, [(point, s, motion) for s in stacks])

    def dispatch(self, dim, pos, record):
        target = tuple(record["dispatch"])
        if record["items"]:
            self.flow._send_share(dim, pos, target, sum(s["count"] for s in record["items"]), self.m.name(dim, pos))
        current = self.flow._record(dim, pos)
        if not current["items"] and not current.get("transfer") and current.get("dispatch"):
            current["items"] = current.pop("remaining")
            del current["dispatch"]
            self.m.stations.inventory.write(dim, pos, current)
