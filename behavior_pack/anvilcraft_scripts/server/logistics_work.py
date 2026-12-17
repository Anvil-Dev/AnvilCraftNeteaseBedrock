# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""溜槽与磁力溜槽的收集、过滤、搬运和原版容器交换。"""

from copy import deepcopy

from anvilcraft_scripts.common.industry import CELLS, CHARGER, COLLECTOR, CRATE, EMPTY, FILTER, FULL, MACHINES, NO_INVENTORY
from anvilcraft_scripts.common.drop_recipes import TABLES, item_name
from anvilcraft_scripts.common.logistics import (
    CHUTES, COLLECTION_AREA, COOLDOWN_KEY, DIRECTIONS, EJECTION_AREA, LOGISTICS,
    MAGNETIC_CHUTES, ORDINARY_CHUTES, OVERFLOW, PIPES, PORT_FACES, SPLITTER,
    SIMPLE_CHUTES, SIMPLE_FORMS, SIMPLE_MAGNETIC_CHUTES,
    chute_item, offset, touches_chute,
)
from anvilcraft_scripts.common.magnets import STATE_EVENT
from anvilcraft_scripts.server.containers import ContainerAccess
from anvilcraft_scripts.server.device_placement import DevicePlacement


class LogisticsWork(object):
    """机器库存间一次保存，原版容器交换保存扣料前后快照以便恢复。"""

    def __init__(self, world, log, stations, drop_work, powered):
        self.world, self.powered = world, powered
        self._api, self._factory, self._level = world.api, world.factory, world.level
        self._name, self._facing = world.name, world.facing
        self._log, self._stations, self.drops = log, stations, drop_work
        self.inventory = stations.inventory
        self._busy = stations.busy
        self.containers = ContainerAccess(self._factory, self._level, self._name, stations.maximum,
                                          self.inventory, drop_work.transfer)
        self.used = {}
        self.transfer = drop_work.transfer
        self.forms = world.forms
        self._ticked = {}
        self.placement = DevicePlacement(world, stations, log, self.used)
        self._item_changes = set()
        self._reported_items = set()

    def _delay(self, dim, pos, value=None):
        data = self.forms.entity_data(dim, pos)
        if value is None:
            return (data[COOLDOWN_KEY] or 0) if data is not None else 0
        if data is not None:
            data[COOLDOWN_KEY] = value

    def _move(self, dim, source, target, limit=64):
        source_name, target_name = self._name(dim, source), self._name(dim, target)
        if source_name not in LOGISTICS or (dim, target) in self._busy:
            return 0
        if target_name in NO_INVENTORY:
            return 0
        if target_name in LOGISTICS:
            target_name = self.forms.update(dim, target)
            if target_name is None:
                self.orphan(dim, target)
                return 0
        record = self.inventory.get(dim, source)
        if record.get("transfer") or record.get("form_token") or not record["items"]:
            return 0
        target_record = self.inventory.get(dim, target) if self.containers.is_machine(target_name) else None
        if target_record is not None:
            if target_record.get("transfer"):
                return 0
            was_empty = not target_record["items"]
            for index, stack in enumerate(record["items"]):
                payload = dict(stack, count=min(stack["count"], limit))
                contents, take = self.containers.accept(target_record, target_name, payload)
                if take:
                    break
            else:
                return 0
            target_record["items"] = contents
            if target_name in SIMPLE_FORMS:
                target_record["simple_first"] = True
            if target_name in LOGISTICS:
                target_record["logistics"] = True
            self.containers.debit(record, source_name, index, take)
            keys = {(dim, source), (dim, target)}
            owned = keys - self._busy
            self._busy.update(owned)
            try:
                saved = self.inventory.change([(dim, source, record), (dim, target, target_record)])
                # 只有简易磁力溜槽会给下游的简易磁力节点设置接力冷却。
                delay_target = target_name not in SIMPLE_MAGNETIC_CHUTES or source_name in SIMPLE_MAGNETIC_CHUTES
                if saved and target_name in PIPES and was_empty and delay_target:
                    ticked = self._ticked.get((dim, target), -1) >= self._ticked.get(
                        (dim, source), self._stations.tick)
                    self._delay(dim, target, 8 - int(ticked))
                return take if saved else 0
            finally:
                self._busy.difference_update(owned)
        native = self.containers.native(dim, target)
        if not native:
            return 0
        items = native[1]
        for index, stack in enumerate(record["items"]):
            payload = dict(stack, count=min(stack["count"], limit))
            plan = self.containers.next_slot(items, payload)
            if not plan:
                continue
            slot, after, take = plan
            original = deepcopy(record["items"])
            receipt = {"op": "push", "original": original, "reserved": []}
            if source_name in SIMPLE_FORMS:
                receipt["simple_first"] = record.get("simple_first", bool(original))
            reserved = deepcopy(payload)
            reserved["count"] = take
            receipt["reserved"] = [reserved]
            self.containers.debit(record, source_name, index, take)
            self._busy.add((dim, target))
            try:
                saved = self.containers.exchange(
                    dim, source, target, native, slot, after, record, receipt)
                return take if saved else 0
            finally:
                self._busy.remove((dim, target))
        return 0

    def _pull(self, dim, pos, source):
        if (dim, source) in self._busy:
            return
        name = self._name(dim, source)
        if name in LOGISTICS:
            if name in CELLS:
                record = self.inventory.get(dim, source)
                output = FULL if name == CHARGER else EMPTY
                if record.get("progress") or not record["items"] or item_name(record["items"][0]) != output:
                    return
            elif name not in (CRATE, COLLECTOR):
                if name in (OVERFLOW, SPLITTER) + MACHINES:
                    return
                facing = self._facing(dim, source)
                if facing not in range(6) or offset(source, DIRECTIONS[facing]) != pos:
                    return
            self._busy.remove((dim, pos))
            try:
                return self._move(dim, source, pos)
            finally:
                self._busy.add((dim, pos))
        if name in TABLES or name is None:
            return
        if not self.containers.is_native(name):
            return self._collect(dim, pos, source)
        native = self.containers.native(dim, source)
        if native:
            record = self.inventory.get(dim, pos)
            for slot, item in enumerate(native[1]):
                if not item:
                    continue
                contents, take = self.containers.accept(record, self._name(dim, pos), item)
                if not take:
                    continue
                rest = deepcopy(item)
                rest["count"] -= take
                reserved = deepcopy(item)
                reserved["count"] = take
                self._busy.add((dim, source))
                try:
                    return self.containers.exchange(dim, pos, source, native, slot, rest if rest["count"] else None,
                                                 record, {"op": "pull", "result": contents, "reserved": [reserved]})
                finally:
                    self._busy.remove((dim, source))
            return

    def _collect(self, dim, pos, source):
        for drop in self.drops.snapshot(COLLECTION_AREA, dim, source):
            name = self._name(dim, pos)
            if (source == pos and name in LOGISTICS
                    and not touches_chute(name, self._facing(dim, pos), pos, drop.pos)):
                continue
            if self.capture(dim, pos, source, drop):
                return True

    def capture(self, dim, pos, source, drop):
        name = self._name(dim, pos)
        record = self.inventory.get(dim, pos)
        if record.get("transfer"):
            return
        payload = deepcopy(drop.item)
        payload["count"] = min(64, payload["count"])
        contents, take = self.containers.accept(record, name, payload)
        if not take:
            return False
        record["logistics"] = True
        return self.transfer.capture(dim, pos, record, drop, COLLECTION_AREA, source,
                                     self._stations.tick, contents, take, name in SIMPLE_FORMS)

    def clear_center(self, dim, pos):
        name = self._name(dim, pos)
        if name == "minecraft:air":
            return True
        if name is None:
            return False
        shape = self._factory.CreateBlockInfo(self._level).GetBlockCollision(pos, dim, True)
        if not shape or "collision" not in shape:
            return False
        boxes = shape["collision"]
        if isinstance(boxes, dict):
            boxes = [boxes]
        return not any(all(max(low, 0.375) < min(high, 0.625) for low, high in zip(box["min"], box["max"]))
                       for box in boxes)

    def send_share(self, dim, pos, target, share, name):
        remaining = share
        while remaining > 0 and self._name(dim, pos) == name:
            sent = self._move(dim, pos, target, remaining)
            if not sent:
                break
            remaining -= sent
        return share - remaining

    def _split_containers(self, dim, pos):
        total = sum(row["count"] for row in self.inventory.get(dim, pos)["items"])
        if not total:
            return
        direction = DIRECTIONS[self._facing(dim, pos)]
        targets, target = [], pos
        for _ in range(16):
            target = offset(target, direction)
            if self._name(dim, target) is None:
                return
            if not self.containers.contains(dim, target):
                break
            targets.append(target)
        if targets and total >= len(targets):
            for target in targets:
                self.send_share(dim, pos, target, total // len(targets), SPLITTER)

    def split_space(self, dim, pos, shares):
        """按原始份数计算每份，遮挡导致未落位的份额仍保存在分配器中。"""
        key = dim, pos
        if key in self._busy or shares <= 0 or self._name(dim, pos) != SPLITTER:
            return
        facing = self._facing(dim, pos)
        first = offset(pos, DIRECTIONS[facing])
        if facing == 1 or self._name(dim, first) is None or self.containers.contains(dim, first):
            return
        self._busy.add(key)
        try:
            if not self.transfer.recover(dim, pos):
                return
            record = self.inventory.get(dim, pos)
            share = sum(row["count"] for row in record["items"]) // shares
            if not share:
                return
            deliveries, target = [], pos
            for _ in range(16):
                target = offset(target, DIRECTIONS[facing])
                if self._name(dim, target) is None:
                    break
                if not self.clear_center(dim, target):
                    continue
                point = tuple(value + 0.5 for value in target)
                remaining = share
                while remaining:
                    stack = record["items"][0]
                    take = min(stack["count"], remaining)
                    deliveries.append((point, dict(stack, count=take), (0, 0, 0)))
                    self.containers.debit(record, SPLITTER, 0, take)
                    remaining -= take
                shares -= 1
                if not shares:
                    break
            if deliveries and self._name(dim, pos) == SPLITTER:
                self.drops.commit(dim, pos, record, deliveries)
        finally:
            self._busy.remove(key)
            self.orphan(dim, pos)

    def withdraw(self, player, dim, pos, record, index=0, whole=False):
        if record.get("progress") and self._name(dim, pos) in CELLS:
            return
        if not record["items"] or self._factory.CreateGame(self._level).GetPlayerGameType(player) not in (0, 1):
            return
        key = dim, pos
        self._busy.add(key)
        try:
            stack = record["items"][index]
            take = stack["count"] if whole or self._factory.CreatePlayer(player).isSneaking() else 1
            payload = dict(stack, count=take)
            self.containers.debit(record, SPLITTER, index, take)
            point = self._factory.CreatePos(player).GetFootPos()
            if point is None:
                return
            record["transfer"] = {"op": "withdraw", "point": list(point), "reserved": [payload]}
            if self.inventory.write(dim, pos, record):
                applied = self._factory.CreateItem(player).SpawnItemToPlayerInv(payload, player)
                self.transfer.recover(dim, pos, bool(applied))
        finally:
            self._busy.remove(key)
            self.orphan(dim, pos)

    def _overflow(self, dim, pos, facing):
        ports = self.forms.ports(dim, pos, facing)
        worked = False
        for index, face in enumerate(ports):
            record = self.inventory.get(dim, pos)
            if not record["items"] or record.get("transfer") or self._name(dim, pos) != OVERFLOW:
                break
            stack = record["items"][0]
            share = max(1, stack["count"] // (len(ports) - index))
            target = offset(pos, DIRECTIONS[face])
            if self.containers.contains(dim, target):
                if self.send_share(dim, pos, target, share, OVERFLOW):
                    worked = True
            elif self.clear_center(dim, target):
                point = tuple(value + 0.5 for value in target)
                self.containers.debit(record, OVERFLOW, 0, share)
                if self.drops.commit(dim, pos, record, [(point, dict(stack, count=share), (0, 0, 0))]):
                    worked = True
        return worked

    def _eject(self, dim, pos, target, direction, magnetic):
        record = self.inventory.get(dim, pos)
        if not record["items"] or record.get("transfer") or record.get("form_token"):
            return
        if self._name(dim, target) != "minecraft:air":
            if not magnetic or self.containers.contains(dim, target) or not self.clear_center(dim, target):
                return
        nearby = self.drops.snapshot(EJECTION_AREA if magnetic else COLLECTION_AREA, dim, target)
        for index, stack in enumerate(record["items"]):
            present = sum(drop.item["count"] for drop in nearby if item_name(drop.item) == item_name(stack))
            take = min(stack["count"], self._stations.maximum(stack) - present)
            if take > 0:
                break
        else:
            return
        payload = deepcopy(stack)
        self.containers.debit(record, self._name(dim, pos), index, take)
        payload["count"] = take
        point = tuple(value + 0.5 for value in target)
        motion = tuple(value * (0.25 if magnetic else 0) for value in direction)
        return self.drops.commit(dim, pos, record, [(point, payload, motion)])

    def inside(self, args):
        name = args["blockName"]
        if name not in PIPES:
            return
        entity = args["entityId"]
        kind = self._factory.CreateEngineType(entity)
        if kind is None or kind.GetEngineTypeStr() != "minecraft:item":
            return
        dimension = self._factory.CreateDimension(entity)
        if dimension is None:
            return
        dim = dimension.GetEntityDimensionId()
        pos = args["blockX"], args["blockY"], args["blockZ"]
        key = dim, pos
        if key in self._busy or self._name(dim, pos) != name:
            return
        name = self.forms.update(dim, pos)
        if name not in LOGISTICS:
            self.orphan(dim, pos)
            return
        if self._delay(dim, pos) > 0:
            return
        if name != OVERFLOW and name not in SIMPLE_FORMS and self.powered(dim, pos, -1):
            return
        self._busy.add(key)
        try:
            if self.transfer.recover(dim, pos) and self._collect(dim, pos, pos):
                self._delay(dim, pos, 9 if name in SIMPLE_CHUTES else 8)
        finally:
            self._busy.remove(key)
            self.orphan(dim, pos)

    def block_tick(self, args):
        name = args["blockName"]
        if name not in LOGISTICS or name in MACHINES:
            return
        dim, pos = args["dimension"], (args["posX"], args["posY"], args["posZ"])
        key = (dim, pos)
        if key in self._busy or self._name(dim, pos) != name:
            return
        self._busy.add(key)
        try:
            if not self.transfer.recover(dim, pos):
                return
        finally:
            self._busy.remove(key)
        name = self.forms.update(dim, pos)
        if name not in LOGISTICS:
            self.orphan(dim, pos)
            return
        # 原方块的最后一次更新不应让新磁力溜槽立即收回刚掉出的库存。
        if args["blockName"] in SIMPLE_MAGNETIC_CHUTES and name not in SIMPLE_MAGNETIC_CHUTES:
            return
        if self.forms.entity_data(dim, pos) is None:
            return
        if name == OVERFLOW:
            self._sync_ports(dim, pos, self._facing(dim, pos))
        self._ticked[key] = self._stations.tick
        self._delay(dim, pos, max(0, self._delay(dim, pos) - 1))
        if name in SIMPLE_FORMS:
            self._simple_tick(dim, pos, name in SIMPLE_MAGNETIC_CHUTES)
            return
        if self._delay(dim, pos):
            return
        self._busy.add(key)
        try:
            if not self.transfer.recover(dim, pos):
                return
            if name == SPLITTER:
                self._delay(dim, pos, 8)
                self._split_containers(dim, pos)
                return
            powered = self.powered(dim, pos, -1)
            if powered and name != OVERFLOW:
                return
            facing = self._facing(dim, pos)
            if facing not in range(6):
                return
            direction = DIRECTIONS[facing]
            target = offset(pos, direction)
            worked = not powered and self._move(dim, pos, target)
            if not worked and not powered:
                worked = self._eject(dim, pos, target, direction, name not in ORDINARY_CHUTES)
            if not worked and name == OVERFLOW:
                worked = self._overflow(dim, pos, facing)
            if not self.inventory.get(dim, pos).get("transfer") and self._name(dim, pos) == name:
                source = offset(pos, (0, 1, 0) if name in CHUTES else tuple(-n for n in direction))
                worked = self._pull(dim, pos, source) or worked
                # 掉落物可以落入槽体内部，Java 的碰撞收集独立于入口格吸取。
                if not self.inventory.get(dim, pos).get("transfer") and self._name(dim, pos) == name:
                    worked = self._collect(dim, pos, pos) or worked
            if worked:
                self._delay(dim, pos, 8)
        finally:
            self._busy.remove(key)
            self.orphan(dim, pos)

    def _simple_tick(self, dim, pos, magnetic):
        key = dim, pos
        self._busy.add(key)
        try:
            delay = self._delay(dim, pos)
            if magnetic:
                if delay or not self.inventory.get(dim, pos)["items"]:
                    return
            elif delay != 1:
                if not delay and self.inventory.get(dim, pos)["items"]:
                    self._delay(dim, pos, 9)
                return
            direction = DIRECTIONS[self._facing(dim, pos)]
            target = offset(pos, direction)
            worked = self._move(dim, pos, target) or self._eject(dim, pos, target, direction, magnetic)
            if magnetic and worked:
                self._delay(dim, pos, 8)
        finally:
            self._busy.remove(key)
            self.orphan(dim, pos)

    def orphan(self, dim, pos):
        name = self._name(dim, pos)
        if name is None or name in LOGISTICS:
            return
        self._ticked.pop((dim, pos), None)
        if self.inventory.get(dim, pos).get("logistics"):
            self._refund(dim, pos)

    def _refund(self, dim, pos):
        key = (dim, pos)
        if key in self._busy:
            return
        self._busy.add(key)
        try:
            self.refund_locked(dim, pos)
        finally:
            self._busy.remove(key)

    def refund_locked(self, dim, pos):
        record = self.inventory.get(dim, pos)
        if record.get("transfer") and not self.transfer.recover(dim, pos):
            # 保留有争议的转账凭据，先退还机器中无争议的其余库存。
            record = self.inventory.get(dim, pos)
            receipt = record["transfer"]
            if self.transfer.outcome(dim, pos, receipt) is not None:
                # 已确认的收取需要按原始余量结算，等待恢复扫描重试整笔写入。
                return
            items, record["items"] = record["items"], []
            if receipt["op"] == "capture":
                # 保留整叠争议物品后，不能再单独发放其中的余量。
                receipt["change"] = []
            receipt["original" if receipt["op"] in ("push", "place") else "result"] = receipt["reserved"]
            point = tuple(value + 0.5 for value in pos)
            items.extend(record.pop("remaining", []))
            self.drops.commit(dim, pos, record, [(point, stack) for stack in items])
            return
        record = self.inventory.get(dim, pos)
        remaining = dict(record, items=[]) if record.get("form_token") else None
        point = tuple(value + 0.5 for value in pos)
        # 旧存档会将放电中的电容器保存为满电，拆除前按处理槽产物结算。
        if record.get("progress") and record["items"] and item_name(record["items"][0]) == FULL:
            record["items"] = [dict(newItemName=EMPTY, newAuxValue=0, count=1)]
        items = record["items"] + record.get("remaining", [])
        self.drops.commit(dim, pos, remaining, [(point, item) for item in items])

    def advance(self, tick):
        self.placement.advance(tick)
        for _ in range(min(16, len(self.placement.changed))):
            dim, pos = self.placement.changed.pop()
            self.forms.update(dim, pos)
            self.orphan(dim, pos)
        for dim, pos in self.forms.advance():
            self.orphan(dim, pos)
        for _ in range(min(16, len(self._item_changes))):
            player, slot = self._item_changes.pop()
            items = self._factory.CreateItem(player)
            current = items.GetPlayerItem(
                self._api.GetMinecraftEnum().ItemPosType.INVENTORY, slot, True)
            key = player, slot
            if (not current or item_name(current) not in LOGISTICS
                    or item_name(current) == chute_item(item_name(current))):
                self._reported_items.discard(key)
                continue
            item = deepcopy(current)
            base = chute_item(item_name(current))
            item.update(newItemName=base, newAuxValue=0)
            if "itemName" in item:
                item["itemName"] = base
            if "auxValue" in item:
                item["auxValue"] = 0
            if items.SpawnItemToPlayerInv(item, player, slot):
                self._reported_items.discard(key)
            else:
                self._item_changes.add(key)
                if key not in self._reported_items:
                    self._log.warning(
                        "[AnvilCraft] could not normalize chute item player=%s slot=%s", player, slot)
                    self._reported_items.add(key)
        if tick % 30 == 0:
            for dim, pos, record in self.inventory.scan(16, "logistics"):
                if record.get("logistics") and (dim, pos) not in self._busy:
                    self.orphan(dim, pos)

    def remove(self, args):
        if args["fullName"] in LOGISTICS:
            # 保存失败和同步重入都由加载位置的恢复扫描补退库存。
            dim, pos = args["dimension"], (args["x"], args["y"], args["z"])
            self.placement.queue(dim, pos)
            if (dim, pos) not in self._busy:
                self._ticked.pop((dim, pos), None)
            self._refund(dim, pos)

    def changed(self, args):
        """排队检查放置及邻块变化，避免转换触发的同步事件递归扩散。"""
        if args["blockName"] in LOGISTICS:
            self.placement.queue(args.get("dimensionId", args.get("dimension")),
                        (args["posX"], args["posY"], args["posZ"]))

    def inventory_changed(self, args):
        """创造选取内部状态后延后核对实际槽位，归一为对应的溜槽物品。"""
        name = item_name(args.get("newItemDict") or {})
        if name in LOGISTICS and name != chute_item(name) and args["slot"] in range(36):
            # 该事件在原版写入前抛出，下一次脚本 Tick 再读取实际槽位，避免覆盖玩家后续操作。
            self._item_changes.add((args["playerId"], args["slot"]))

    def use(self, args):
        name = args["blockName"]
        if name not in LOGISTICS or name in MACHINES:
            return
        dim, pos = args["dimensionId"], (args["x"], args["y"], args["z"])
        name = self.forms.update(dim, pos)
        if name not in LOGISTICS:
            self.orphan(dim, pos)
            return
        item = self._stations.carried(args["playerId"])
        if name == OVERFLOW or (name == SPLITTER and item and item.get("count", 0)):
            return
        if item and item.get("count", 0) > 0 and item_name(item) in LOGISTICS:
            return
        args["cancel"] = True
        player, dim, face = args["playerId"], args["dimensionId"], args.get("face")
        pos = (args["x"], args["y"], args["z"])
        key = (dim, pos)
        tick = self._stations.tick
        if (key in self._busy or face not in range(6) or self.used.get(player, -1) > tick
                or not self._stations.reachable(player, dim, pos) or self._name(dim, pos) != name):
            return
        record = self.inventory.get(dim, pos)
        if record.get("transfer"):
            return
        self.used[player] = tick + 8
        if name == SPLITTER:
            self.withdraw(player, dim, pos, record)
            return
        if (self._factory.CreatePlayer(player).isSneaking()
                and not (item and item.get("count", 0))):
            if face != 1 or name in MAGNETIC_CHUTES:
                self._turn(dim, pos, face, chute_item(name))
            return
        if name in SIMPLE_FORMS:
            args["cancel"] = False
            return
        self._busy.add(key)
        try:
            record["logistics"] = True
            item = self._stations.carried(player)
            if self._factory.CreatePlayer(player).isSneaking():
                if item and item.get("count", 0):
                    wanted = [item_name(item), item.get("newAuxValue", item.get("auxValue", 0))]
                    if item_name(item) == FILTER:
                        wanted = item
                    record["filter"] = None if record.get("filter") == wanted else wanted
                    self.inventory.write(dim, pos, record)
                return
            if item and item.get("count", 0):
                contents, take = self.containers.accept(record, name, item)
                if take and self._stations.replace_carried(player, item, take):
                    record["items"] = contents
                    if not self.inventory.write(dim, pos, record):
                        refund = deepcopy(item)
                        refund["count"] = take
                        self._stations.send(dim, self._factory.CreatePos(player).GetFootPos(), [refund])
            elif record["items"]:
                items, record["items"] = record["items"], []
                point = (pos[0] + 1.25, pos[1] + 0.5, pos[2] + 0.5)
                self.drops.commit(dim, pos, record, [(point, item) for item in items])
        finally:
            self._busy.remove(key)
            self.orphan(dim, pos)

    def toggle_port(self, dim, pos, face):
        key = dim, pos
        if key in self._busy or self._name(dim, pos) != OVERFLOW:
            return
        facing = self._facing(dim, pos)
        if face not in PORT_FACES[facing]:
            return
        record = self.inventory.get(dim, pos)
        if record.get("transfer"):
            return
        mask = record.get("ports", 0) ^ (1 << face)
        if mask & (1 << face):
            neighbours = self.forms.neighbours(dim, pos)
            if neighbours is None or neighbours[face][1] == face ^ 1:
                return
        self._busy.add(key)
        try:
            record.update(ports=mask, logistics=True)
            if self.inventory.write(dim, pos, record):
                self._sync_ports(dim, pos, facing, True)
                self.placement.queue(dim, pos)
        finally:
            self._busy.remove(key)
            self.orphan(dim, pos)

    def _sync_ports(self, dim, pos, facing, force=False):
        record = self.inventory.get(dim, pos)
        mask = record.get("ports", 0)
        valid = mask & ~(3 << (facing & ~1))
        if valid != mask:
            record["ports"] = valid
            if record.get("transfer") or not self.inventory.write(dim, pos, record):
                return
            self.placement.queue(dim, pos)
        if force or valid != mask:
            self.world.system.BroadcastToAllClient(STATE_EVENT, {
                "dimensionId": dim, "pos": list(pos), "ports": valid})

    def turn(self, dim, pos, face):
        """锤击和方向轮盘共用溜槽的对冲及退款规则。"""
        name = self.forms.update(dim, pos)
        if name in LOGISTICS and (face != 1 or name not in ORDINARY_CHUTES):
            self._turn(dim, pos, face, chute_item(name))

    def _turn(self, dim, pos, face, item):
        neighbours = self.forms.neighbours(dim, pos)
        if neighbours is None or (dim, pos) in self._busy:
            return
        if item not in (SPLITTER,) + MACHINES and neighbours[face][1] == face ^ 1:
            if item == OVERFLOW:
                return
            key = dim, pos
            self._busy.add(key)
            try:
                if self._factory.CreateBlockInfo(self._level).SetBlockNew(
                        pos, {"name": "minecraft:air", "aux": 0}, 0, dim):
                    self._stations.send(dim, tuple(value + 0.5 for value in pos), [
                        {"newItemName": item, "newAuxValue": 0, "count": 1}])
            finally:
                self._busy.remove(key)
                self.orphan(dim, pos)
        else:
            if self.forms.update(dim, pos, face) == OVERFLOW:
                self._sync_ports(dim, pos, self._facing(dim, pos), True)
            self.placement.queue(dim, pos)

    def deposit(self, player, dim, pos, name, record, item):
        if not item or not item.get("count"):
            return
        contents, amount = self.containers.accept(record, name, item)
        if not amount:
            return
        key = dim, pos
        self._busy.add(key)
        try:
            record.update(logistics=True, transfer={"op": "pull", "result": contents,
                          "reserved": [dict(item, count=amount)]})
            if self.inventory.write(dim, pos, record):
                self.transfer.recover(dim, pos, bool(self._stations.replace_carried(player, item, amount)))
        finally:
            self._busy.remove(key)
            self.orphan(dim, pos)
