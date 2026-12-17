# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""在落点处理掉落物，扣料失败时退回已收原料，保留未能生成的物品。"""

from math import floor
from collections import Counter

from anvilcraft_scripts.common.logistics import EJECTION_AREA
from anvilcraft_scripts.server.inventory import Inventories
from anvilcraft_scripts.server.transfer import ItemTransfer
from anvilcraft_scripts.common.drop_recipes import (
    CAULDRON, Drop, RECIPES, RESIN_COOKING, in_recipe_area, match_drops, products, usable_platform,
)


class DropDelivery(object):
    """把引擎暂时拒绝生成的余料、产物或退款保存在当前存档。"""

    KEY = "anvilcraft:pending_drops_v1"

    def __init__(self, system, factory, level, log, inventory=None):
        self._inventory = inventory
        self._cursor = 0
        self._issuing = False
        self._deferred = []
        self._system = system
        self._factory = factory
        self._level = level
        self._log = log
        self._store = None
        self.pending = []
        self._dirty = False

    def load(self):
        if self._store is None:
            store = self._factory.CreateExtraData(self._level)
            if self._inventory is not None:
                self._inventory.load()
                self.pending = list(self._inventory.outbox)
            else:
                self.pending = store.GetExtraData(self.KEY) or []
            self._store = store
            # 旧 ID 的西瓜片需要先迁移，再补发并写回存档。
            for row in self.pending:
                if row[-1] == "issuing":
                    self._log.error("[AnvilCraft] drop needs reconciliation row=%r", row)
                    continue
                item = row[2]
                if self._inventory is None and item.get("newItemName") == "minecraft:melon":
                    item["newItemName"] = "minecraft:melon_slice"
                    self._dirty = True

    def _save(self, records):
        if self._inventory is not None:
            return self._inventory.change([], records)
        saved = self._store.SetExtraData(self.KEY, records, True)
        if not saved:
            self._log.error("[AnvilCraft] could not save pending drops; count=%d", len(records))
        return saved

    def _spawn(self, row):
        dim, pos, item = row[:3]
        entity = self._system.CreateEngineItemEntity(item, dim, tuple(pos))
        if entity in (None, False, "", "-1", -1):
            return None
        if len(row) == 4 and not self._factory.CreateActorMotion(entity).SetMotion(tuple(row[3])):
            if self._system.DestroyEntity(entity):
                return None
            self._log.error("[AnvilCraft] ejected item could not be retracted after motion failure id=%s dim=%s pos=%s",
                            entity, dim, pos)
        return entity

    def send(self, dim, deliveries):
        for delivery in deliveries:
            pos, item = delivery[:2]
            row = [dim, list(pos), item]
            if len(delivery) == 3:
                row.append(list(delivery[2]))
            if not self._spawn(row):
                if self._issuing:
                    self._deferred.append(row)
                else:
                    self.pending.append(row)
                    self._dirty = True
                self._log.warning("[AnvilCraft] deferred item dim=%s pos=%s count=%s",
                                  dim, pos, item["count"])
        if not self._issuing:
            self.flush()

    def flush(self):
        if self._issuing:
            return False
        while self._dirty or self._deferred:
            self.pending.extend(self._deferred)
            self._deferred = []
            self._issuing = True
            try:
                self._dirty = not self._save(self.pending)
            finally:
                self._issuing = False
            if self._dirty:
                return False
        return True

    def commit(self, updates, dim, deliveries):
        """先保存库存和发放清单，再生成实体。机器拆除后仍可从同一清单补发。"""
        self.load()
        if self._issuing or not self.flush():
            return False
        rows = [[dim, list(entry[0]), entry[1]] + ([list(entry[2])] if len(entry) == 3 else [])
                for entry in deliveries]
        self._issuing = True
        try:
            pending = self.pending + rows
            if self._inventory is None:
                if rows and not self._save(pending):
                    return False
            elif not self._inventory.change(updates, pending):
                return False
            self.pending = pending
            for row in rows:
                self._issue(row)
        finally:
            self._issuing = False
            if self._deferred or self._dirty:
                self.flush()
        return True

    def retry(self):
        self.load()
        if self._issuing or not self.flush() or not self.pending:
            return
        chunks = self._factory.CreateChunkSource(self._level)
        for _ in range(len(self.pending)):
            self._cursor %= len(self.pending)
            row = self.pending[self._cursor]
            self._cursor += 1
            if row[-1] == "issuing":
                continue
            cell = tuple(int(floor(value)) for value in row[1])
            if chunks.CheckChunkState(row[0], cell):
                break
        else:
            return
        self._issuing = True
        try:
            self._issue(row)
        finally:
            self._issuing = False
            if self._deferred or self._dirty:
                self.flush()

    def _issue(self, row):
        # 实体生成和存档确认之间中断时，重载只保留待核对凭据，禁止自动重复生成。
        marked = [entry + ["issuing"] if entry is row else entry for entry in self.pending]
        if not self._save(marked):
            return
        entity = self._spawn(row)
        if entity is None:
            self._dirty = not self._save(self.pending)
            return
        rest = [entry for entry in self.pending if entry is not row]
        if self._save(rest):
            self.pending = rest
            return
        if self._system.DestroyEntity(entity):
            self._dirty = not self._save(self.pending)
        else:
            # 产物已生成且无法撤回，只重试保存，避免在本次会话重复发放。
            self.pending = rest
            self._dirty = True
            self._log.error("[AnvilCraft] spawned item could not be retracted id=%s record=%r",
                            entity, row)


class DropWork(object):
    """只读取落点所在维度的掉落物，并在同一服务端回调内完成一批加工。"""

    def __init__(self, api, system, log):
        self._factory = api.GetEngineCompFactory()
        self._level = api.GetLevelId()
        self._system = system
        self._log = log
        self.inventory = Inventories(self._factory, self._level, log)
        self.transfer = ItemTransfer(self, log)
        self._machines = DropDelivery(system, self._factory, self._level, log, self.inventory)
        self._delivery = DropDelivery(system, self._factory, self._level, log)
        self._claimed = {}
        self._busy = set()

    def load(self):
        self._delivery.load()

    def close(self):
        self._delivery.flush()
        self._machines.flush()

    def commit(self, dim, pos, remaining, deliveries):
        """将机器库存变化和对应的发放清单保存在同一笔世界数据中。"""
        return self._machines.commit([(dim, pos, remaining)], dim, deliveries)

    def flush(self):
        """确认暂存的掉落物已写入世界数据，供跨模块发放完成后确认凭据。"""
        self.load()
        return self._delivery.flush()

    def deliver(self, dim, deliveries):
        self.load()
        self._delivery.send(dim, deliveries)

    def snapshot(self, platform, dim, pos):
        return self._snapshot(platform, dim, pos)

    def take(self, drop, platform, dim, pos, tick):
        current = self._read(drop.entity, platform, dim, pos)
        if current is None or current.item != drop.item or drop.entity in self._claimed:
            return False
        self._claimed[drop.entity] = tick + 2
        if self._system.DestroyEntity(drop.entity):
            return True
        del self._claimed[drop.entity]
        return False

    def tick(self, tick):
        for entity, deadline in self._claimed.items():
            if tick >= deadline:
                del self._claimed[entity]
        if tick % 30 == 0:
            self._delivery.retry()
            self._machines.retry()

    def _read(self, entity, platform, dim, pos):
        kind = self._factory.CreateEngineType(entity)
        if kind is None or kind.GetEngineTypeStr() != "minecraft:item":
            return None
        dimension = self._factory.CreateDimension(entity)
        if dimension is None or dimension.GetEntityDimensionId() != dim:
            return None
        position = self._factory.CreatePos(entity)
        feet = position.GetFootPos() if position is not None else None
        if feet is None or not in_recipe_area(platform, pos, feet):
            return None
        item = self._factory.CreateItem(self._level).GetDroppedItem(entity, True)
        if not item or item.get("count", 0) <= 0:
            return None
        return Drop(entity, tuple(feet), item)

    def _snapshot(self, platform, dim, pos):
        x, y, z = pos
        game = self._factory.CreateGame(self._level)
        bottom = y - 1 if platform == EJECTION_AREA else y
        ids = game.GetEntitiesInSquareArea(None, (x - 1, bottom, z - 1), (x + 2, y + 2, z + 2), dim)
        drops = []
        for entity in sorted(set(ids or ())):
            if entity not in self._claimed:
                drop = self._read(entity, platform, dim, pos)
                if drop is not None:
                    drops.append(drop)
        return drops

    def _valid_platform(self, platform, dim, pos):
        block = self._factory.CreateBlockInfo(self._level).GetBlockNew(pos, dim) or {}
        if block.get("name") != platform:
            return False
        states = self._factory.CreateBlockState(self._level).GetBlockStates(pos, dim) or {}
        return usable_platform(platform, states)

    def process(self, platform, dim, pos, tick):
        key = (dim, pos)
        if platform not in RECIPES or key in self._busy:
            return
        if not self._valid_platform(platform, dim, pos):
            return
        self.load()
        self._busy.add(key)
        try:
            drops = self._snapshot(platform, dim, pos)
            batch = None
            if platform == CAULDRON:
                below = pos[0], pos[1] - 1, pos[2]
                block = self._factory.CreateBlockInfo(self._level).GetBlockNew(below, dim) or {}
                if block.get("name") == "minecraft:campfire":
                    states = self._factory.CreateBlockState(self._level).GetBlockStates(below, dim) or {}
                    if not states.get("extinguished", states.get("extinguished_bit", False)):
                        batch = match_drops(platform, drops, (RESIN_COOKING,))
            if not batch:
                batch = match_drops(platform, drops)
            if batch and self._valid_platform(platform, dim, pos):
                self._exchange(platform, dim, pos, tick, batch)
        finally:
            self._busy.remove(key)

    def _exchange(self, platform, dim, pos, tick, batch):
        removed = []
        change = []
        for drop, take in batch.debits:
            current = self._read(drop.entity, platform, dim, pos)
            available = current and current.item == drop.item and drop.entity not in self._claimed
            if available:
                # 先认领，再调用可能同步触发其他事件的引擎接口。
                self._claimed[drop.entity] = tick + 2
                available = self._system.DestroyEntity(drop.entity)
                if not available:
                    del self._claimed[drop.entity]
            if not available:
                self._delivery.send(dim, removed)
                self._log.warning("[AnvilCraft] item exchange interrupted dim=%s pos=%s", dim, pos)
                return
            removed.append((current.pos, current.item))
            if take < current.item["count"]:
                rest = dict(current.item)
                rest["count"] -= take
                change.append((current.pos, rest))
        if not self._valid_platform(platform, dim, pos):
            self._delivery.send(dim, removed)
            return
        x, y, z = pos
        output_pos = (x + 0.5, y + (0.25 if platform == CAULDRON else 0), z + 0.5)
        output = list(products(batch))
        change.extend((output_pos, item) for item in output)
        if not self._delivery.commit([], dim, change):
            self._delivery.send(dim, removed)
            return
        totals = Counter()
        for item in output:
            totals[item["newItemName"]] += item["count"]
        self._log.info("[AnvilCraft] item process dim=%s pos=%s recipe=%s batches=%d results=%s",
                       dim, pos, batch.recipe.source, batch.times, sorted(totals.items()))
