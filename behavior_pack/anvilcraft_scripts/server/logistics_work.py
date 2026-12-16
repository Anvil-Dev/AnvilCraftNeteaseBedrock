# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""溜槽与磁力溜槽的收集、过滤、搬运和原版容器交换。"""

from copy import deepcopy

from anvilcraft_scripts.common.industry import CELLS, CHARGER, COLLECTOR, CRATE, CUTTER, EMPTY, FILTER, FULL, MACHINES, NO_INVENTORY, POLE, WIRE
from anvilcraft_scripts.common.signals import matches
from anvilcraft_scripts.common.drop_recipes import TABLES, item_name
from anvilcraft_scripts.common.logistics import (
    CHUTES, COLLECTION_AREA, CONTAINERS, COOLDOWN_KEY, DIRECTIONS, EJECTION_AREA, LOGISTICS,
    MAGNETIC_CHUTES, ORDINARY_CHUTES, OVERFLOW, PIPES, PORT_FACES, SPLITTER,
    SIMPLE_CHUTES, SIMPLE_FORMS, SIMPLE_MAGNETIC_CHUTES,
    chute_form, chute_item, offset, placement_facing, touches_chute,
)
from anvilcraft_scripts.common.magnets import STATE_EVENT
from anvilcraft_scripts.server.chute_forms import ChuteForms
from anvilcraft_scripts.server.inventory import insert, stack_equal


class LogisticsWork(object):
    """机器库存间一次保存，原版容器交换保存扣料前后快照以便恢复。"""

    def __init__(self, api, log, stations, drop_work):
        self._api = api
        self._factory, self._level = api.GetEngineCompFactory(), api.GetLevelId()
        self._log, self._stations, self._drops = log, stations, drop_work
        self._inventory = stations.inventory
        self._busy = stations.busy
        self._used = {}
        self._reported = set()
        self._decisions = {}
        self._forms = ChuteForms(api, log, stations, drop_work)
        self._ticked = {}
        self._changed = set()
        self.wire_axes = {}
        self._item_changes = set()
        self._reported_items = set()

    def load(self):
        whitelist = self._factory.CreateBlockUseEventWhiteList(self._level)
        for name in sorted(CONTAINERS):
            if not whitelist.AddBlockItemListenForUseEvent(name):
                self._log.warning("[AnvilCraft] could not register chute placement on %s", name)

    def _name(self, dim, pos):
        if not self._factory.CreateChunkSource(self._level).CheckChunkState(dim, pos):
            return None
        block = self._factory.CreateBlockInfo(self._level).GetBlockNew(pos, dim) or {}
        return block.get("name")

    def _record(self, dim, pos):
        return self._inventory.get(dim, pos)

    def _facing(self, dim, pos):
        return self._forms.facing(dim, pos, self._name(dim, pos))

    def _delay(self, dim, pos, value=None):
        data = self._forms.entity_data(dim, pos)
        if value is None:
            return (data[COOLDOWN_KEY] or 0) if data is not None else 0
        if data is not None:
            data[COOLDOWN_KEY] = value

    def place(self, args):
        name = args["fullName"]
        if name not in LOGISTICS or args.get("cancel"):
            return
        face = args["face"]
        if face not in range(6):
            return
        dim, pos = args["dimensionId"], (args["x"], args["y"], args["z"])
        player = args["entityId"]
        sneaking = self._factory.CreatePlayer(player).isSneaking()
        look = self._api.GetDirFromRot(self._factory.CreateRot(player).GetRot()) if name not in ORDINARY_CHUTES else None
        neighbours = self._forms.neighbours(dim, pos)
        if neighbours is None:
            args["cancel"] = True
            return
        facing = placement_facing(name, face, sneaking, look, neighbours)
        if name == POLE and any(self._name(dim, (pos[0], pos[1] + h, pos[2])) != "minecraft:air" for h in (1, 2)):
            args["cancel"] = True
            return
        if name == WIRE:
            if neighbours[facing][0] in (WIRE, "minecraft:air", "minecraft:water", "minecraft:lava"):
                args["cancel"] = True
                return
            axis = max(PORT_FACES[facing], key=lambda i: sum(a * b for a, b in zip(look, DIRECTIONS[i])))
            self.wire_axes[dim, pos] = self._stations.tick + 10, axis
        desired = chute_form(chute_item(name), facing, neighbours) if facing is not None else None
        if desired is None:
            args["cancel"] = True
        else:
            args["fullName"], args["auxData"] = desired

    def attach(self, args):
        """手持溜槽点击容器时先放置，防止容器界面截走方块物品操作。"""
        if args.get("cancel") or (args["blockName"] not in CONTAINERS and args["blockName"] not in TABLES):
            return False
        player, dim, face = args["playerId"], args["dimensionId"], args.get("face")
        item = self._stations.carried(player)
        if not item or not item.get("count", 0) or item_name(item) not in LOGISTICS:
            return False
        args["cancel"] = True
        clicked = args["x"], args["y"], args["z"]
        if face not in range(6) or not self._stations.reachable(player, dim, clicked):
            return True
        target = offset(clicked, DIRECTIONS[face])
        key = dim, target
        if key in self._busy or self._used.get(player, -1) > self._stations.tick:
            return True
        game_type = self._factory.CreateGame(self._level).GetPlayerGameType(player)
        if game_type not in (0, 1):
            return True
        original = self._forms.block(dim, target)
        if not original or original["name"] not in (
                "minecraft:air", "minecraft:water", "minecraft:flowing_water",
                "minecraft:lava", "minecraft:flowing_lava"):
            return True
        name = item_name(item)
        placement = dict(fullName=name, auxData=0, face=face, entityId=player, dimensionId=dim,
                         x=target[0], y=target[1], z=target[2])
        self.place(placement)
        if placement.get("cancel"):
            return True
        aux = item.get("newAuxValue", item.get("auxValue", 0))
        if not self._factory.CreateItem(player).MayPlaceOn(name, aux, clicked, face):
            return True
        self._used[player] = self._stations.tick + 8
        self._busy.add(key)
        try:
            if self._forms.block(dim, target) != original or self._stations.carried(player) != item:
                return True
            if game_type == 0 and not self._stations.replace_carried(player, item, 1):
                return True
            placed = False
            if self._forms.block(dim, target) == original:
                target_name = placement["fullName"]
                placed = self._factory.CreateBlockInfo(self._level).SetBlockNew(
                    target, {"name": target_name, "aux": placement["auxData"]}, 0, dim)
                placed = placed or self._name(dim, target) == target_name
                if placed:
                    if (target_name in SIMPLE_FORMS and original["name"] == "minecraft:water"
                            and self._name(dim, target) == target_name):
                        self._forms.waterlog(dim, target, original)
                    self._queue(dim, target)
            if not placed and game_type == 0:
                refund = deepcopy(item)
                refund["count"] = 1
                self._stations.send(dim, self._factory.CreatePos(player).GetFootPos(), [refund])
        finally:
            self._busy.remove(key)
        return True

    def _native(self, dim, pos):
        name = self._name(dim, pos)
        if name not in CONTAINERS and not (name and name.endswith("_shulker_box")):
            return None
        items = self._factory.CreateItem(self._level)
        count = items.GetContainerSize(pos, dim)
        if not 0 < count <= 108:
            return None
        contents = []
        for slot in range(count):
            item = items.GetContainerItem(pos, slot, dim, True)
            contents.append(item if item and item.get("count", 0) > 0 else None)
        return name, contents

    def volume(self, item):
        maximum = self._stations.maximum(item)
        return ((63 + maximum) // maximum) * item["count"]

    def _accept(self, record, name, item):
        if record.get("form_token") or record.get("dispatch"):
            return record["items"], 0
        if record.get("layout"):
            allowed = [s for s in record["layout"] if s and item_name(s) == item_name(item)
                       and s.get("newAuxValue", 0) == item.get("newAuxValue", 0)]
            if not allowed:
                return record["items"], 0
        if name == CUTTER:
            return insert(record["items"], item, 1, self._stations.maximum(item))
        if name in SIMPLE_FORMS:
            if record.get("simple_first", bool(record["items"])) or len(record["items"]) >= 9:
                return record["items"], 0
            payload = deepcopy(item)
            payload["count"] = min(item["count"], self._stations.maximum(item))
            return [payload] + record["items"], payload["count"]
        if name in CELLS:
            if record["items"] or item_name(item) != (EMPTY if name == CHARGER else FULL):
                return record["items"], 0
            return [dict(item, count=1)], 1
        if name == CRATE:
            maximum = self._stations.maximum(item)
            used = sum(self.volume(row) for row in record["items"])
            fit = max(0, (2048 - used) // ((63 + maximum) // maximum))
            contents, taken = insert(record["items"], dict(item, count=min(item["count"], fit)), 2048, maximum)
            if record.get("dispose") and not item.get("eternal"):
                taken = item["count"]
            return contents, taken
        if name in (OVERFLOW, SPLITTER):
            return insert(record["items"], item, 1 if name == OVERFLOW else 16, self._stations.maximum(item))
        wanted = record.get("filter")
        variant = item.get("newAuxValue", item.get("auxValue", 0))
        if isinstance(wanted, dict):
            if not matches(wanted, item):
                return record["items"], 0
        elif wanted and wanted != [item_name(item), variant]:
            return record["items"], 0
        return insert(record["items"], item, 8 if name in TABLES else 9,
                      self._stations.maximum(item), name in TABLES)

    def _recover(self, dim, pos, applied=None):
        record = self._record(dim, pos)
        receipt = record.get("transfer")
        if not receipt:
            return True
        key = (dim, pos)
        if applied is None:
            applied = receipt.get("outcome", self._decisions.get(key))
        if applied is None and receipt["op"] == "place":
            current = self._forms.block(dim, tuple(receipt["target"]))
            if current == receipt["after"]:
                applied = True
            elif current == receipt["before"]:
                applied = False
        if applied is None:
            if key not in self._reported:
                self._log.error("[AnvilCraft] transfer needs reconciliation dim=%s pos=%s receipt=%r",
                                dim, pos, receipt)
                self._reported.add(key)
            return False
        self._decisions[key] = applied
        if "outcome" not in receipt:
            receipt["outcome"] = applied
            if not self._inventory.write(dim, pos, record):
                return False
        if applied and receipt["op"] in ("pull", "capture"):
            record["items"] = receipt["result"]
        elif not applied and receipt["op"] in ("push", "place"):
            record["items"] = receipt["original"]
            if "simple_first" in receipt:
                record["simple_first"] = receipt["simple_first"]
        del record["transfer"]
        if applied and receipt["op"] == "place" and receipt.get("bucket"):
            empty = dict(newItemName="minecraft:bucket", newAuxValue=0, count=1)
            saved = self._drops.commit(dim, pos, record, [(tuple(receipt["point"]), empty)])
        elif applied and receipt["op"] == "capture":
            saved = self._drops.commit(dim, pos, record, [(tuple(receipt["point"]), stack)
                                                         for stack in receipt["change"]])
        elif not applied and receipt["op"] == "withdraw":
            saved = self._drops.commit(dim, pos, record, [(tuple(receipt["point"]), receipt["reserved"][0])])
        else:
            saved = self._inventory.write(dim, pos, record)
        if saved:
            self._decisions.pop(key, None)
            self._reported.discard(key)
        return saved

    def _native_exchange(self, dim, pos, native_pos, snapshot, slot, after, record, receipt):
        name, items = snapshot
        receipt.update(native=list(native_pos), name=name, slot=slot, before=items[slot], after=after)
        record["transfer"] = receipt
        record["logistics"] = True
        if not self._inventory.write(dim, pos, record):
            return False
        current = self._native(dim, native_pos)
        if current != snapshot:
            self._recover(dim, pos, False)
            return False
        component = self._factory.CreateItem(self._level)
        success = component.SpawnItemToContainer(after or {}, slot, native_pos, dim)
        applied = True if success else None
        if not success:
            current = self._native(dim, native_pos)
            if current == snapshot:
                applied = False
        self._recover(dim, pos, applied)
        return applied is True

    def _move(self, dim, source, target, limit=64):
        source_name, target_name = self._name(dim, source), self._name(dim, target)
        if source_name not in LOGISTICS or (dim, target) in self._busy:
            return 0
        if target_name in NO_INVENTORY:
            return 0
        if target_name in LOGISTICS:
            target_name = self._forms.update(dim, target)
            if target_name is None:
                self._orphan(dim, target)
                return 0
        record = self._record(dim, source)
        if record.get("transfer") or record.get("form_token") or not record["items"]:
            return 0
        target_record = self._record(dim, target) if target_name in TABLES + LOGISTICS else None
        if target_record is not None:
            if target_record.get("transfer"):
                return 0
            was_empty = not target_record["items"]
            for index, stack in enumerate(record["items"]):
                payload = dict(stack, count=min(stack["count"], limit))
                contents, take = self._accept(target_record, target_name, payload)
                if take:
                    break
            else:
                return 0
            target_record["items"] = contents
            if target_name in SIMPLE_FORMS:
                target_record["simple_first"] = True
            if target_name in LOGISTICS:
                target_record["logistics"] = True
            self._debit(record, source_name, index, take)
            keys = {(dim, source), (dim, target)}
            owned = keys - self._busy
            self._busy.update(owned)
            try:
                saved = self._inventory.change([(dim, source, record), (dim, target, target_record)])
                # 只有简易磁力溜槽会给下游的简易磁力节点设置接力冷却。
                delay_target = target_name not in SIMPLE_MAGNETIC_CHUTES or source_name in SIMPLE_MAGNETIC_CHUTES
                if saved and target_name in PIPES and was_empty and delay_target:
                    ticked = self._ticked.get((dim, target), -1) >= self._ticked.get(
                        (dim, source), self._stations.tick)
                    self._delay(dim, target, 8 - int(ticked))
                return take if saved else 0
            finally:
                self._busy.difference_update(owned)
        native = self._native(dim, target)
        if not native:
            return 0
        items = native[1]
        for index, stack in enumerate(record["items"]):
            payload = dict(stack, count=min(stack["count"], limit))
            for slot, existing in enumerate(items):
                if existing is not None and not stack_equal(existing, payload):
                    continue
                maximum = self._stations.maximum(payload)
                take = min(payload["count"], maximum - (existing["count"] if existing else 0))
                if take <= 0:
                    continue
                after = deepcopy(existing or payload)
                after["count"] = (existing["count"] if existing else 0) + take
                original = deepcopy(record["items"])
                receipt = {"op": "push", "original": original, "reserved": []}
                if source_name in SIMPLE_FORMS:
                    receipt["simple_first"] = record.get("simple_first", bool(original))
                reserved = deepcopy(payload)
                reserved["count"] = take
                receipt["reserved"] = [reserved]
                self._debit(record, source_name, index, take)
                self._busy.add((dim, target))
                try:
                    saved = self._native_exchange(
                        dim, source, target, native, slot, after, record, receipt)
                    return take if saved else 0
                finally:
                    self._busy.remove((dim, target))
        return 0

    def _debit(self, record, name, index, take):
        record["items"][index]["count"] -= take
        if index == 0 and record["items"][index]["count"] == 0 and name in SIMPLE_FORMS:
            record["simple_first"] = False
        record["items"] = [item for item in record["items"] if item["count"]]

    def _pull(self, dim, pos, source):
        if (dim, source) in self._busy:
            return
        name = self._name(dim, source)
        if name in CELLS:
            record = self._record(dim, source)
            if not record["items"] or item_name(record["items"][0]) != (FULL if name == CHARGER else EMPTY):
                return
        if name in CELLS + (CRATE, COLLECTOR):
            self._busy.remove((dim, pos))
            try:
                return self._move(dim, source, pos)
            finally:
                self._busy.add((dim, pos))
        if name in (OVERFLOW, SPLITTER) + MACHINES:
            # 由上游主动分配，禁止下游抢走本应分给其他出口的份额。
            return
        if name in LOGISTICS:
            facing = self._facing(dim, source)
            if facing not in range(6) or offset(source, DIRECTIONS[facing]) != pos:
                return
            # 当前节点已持有位置锁，暂时让出给同一次服务端交换。
            self._busy.remove((dim, pos))
            try:
                return self._move(dim, source, pos)
            finally:
                self._busy.add((dim, pos))
        if name in TABLES:
            return
        native = self._native(dim, source)
        if native:
            record = self._record(dim, pos)
            for slot, item in enumerate(native[1]):
                if not item:
                    continue
                contents, take = self._accept(record, self._name(dim, pos), item)
                if not take:
                    continue
                rest = deepcopy(item)
                rest["count"] -= take
                reserved = deepcopy(item)
                reserved["count"] = take
                self._busy.add((dim, source))
                try:
                    return self._native_exchange(dim, pos, source, native, slot, rest if rest["count"] else None,
                                                 record, {"op": "pull", "result": contents, "reserved": [reserved]})
                finally:
                    self._busy.remove((dim, source))
            return
        if name is None:
            return
        return self._collect(dim, pos, source)

    def _collect(self, dim, pos, source):
        for drop in self._drops.snapshot(COLLECTION_AREA, dim, source):
            name = self._name(dim, pos)
            if (source == pos and name in LOGISTICS
                    and not touches_chute(name, self._facing(dim, pos), pos, drop.pos)):
                continue
            if self.capture(dim, pos, source, drop):
                return True

    def capture(self, dim, pos, source, drop):
        name = self._name(dim, pos)
        record = self._record(dim, pos)
        if record.get("transfer"):
            return
        payload = deepcopy(drop.item)
        payload["count"] = min(64, payload["count"])
        contents, take = self._accept(record, name, payload)
        if not take:
            return False
        if name in MACHINES:
            rest = dict(drop.item, count=drop.item["count"] - take)
            record.update(logistics=True, transfer={"op": "capture", "point": list(drop.pos),
                          "result": contents, "reserved": [drop.item], "change": [rest] if rest["count"] else []})
            if not self._inventory.write(dim, pos, record):
                return False
            taken = self._drops.take(drop, COLLECTION_AREA, dim, source, self._stations.tick)
            return self._recover(dim, pos, taken) and taken
        if not self._drops.take(drop, COLLECTION_AREA, dim, source, self._stations.tick):
            return False
        record["items"], record["logistics"] = contents, True
        if name in SIMPLE_FORMS:
            record["simple_first"] = True
        remaining = deepcopy(drop.item)
        remaining["count"] -= take
        saved = self._inventory.write(dim, pos, record)
        if not saved:
            remaining = drop.item
        if remaining["count"]:
            self._stations.send(dim, drop.pos, [remaining])
        return saved

    def _container_at(self, dim, pos):
        name = self._name(dim, pos)
        return (name in TABLES + LOGISTICS and name not in NO_INVENTORY or name in CONTAINERS
                or bool(name and name.endswith("_shulker_box")))

    def _clear_center(self, dim, pos):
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

    def _send_share(self, dim, pos, target, share, name):
        remaining = share
        while remaining > 0 and self._name(dim, pos) == name:
            sent = self._move(dim, pos, target, remaining)
            if not sent:
                break
            remaining -= sent
        return share - remaining

    def _split_containers(self, dim, pos):
        total = sum(row["count"] for row in self._record(dim, pos)["items"])
        if not total:
            return
        direction = DIRECTIONS[self._facing(dim, pos)]
        targets, target = [], pos
        for _ in range(16):
            target = offset(target, direction)
            if self._name(dim, target) is None:
                return
            if not self._container_at(dim, target):
                break
            targets.append(target)
        if targets and total >= len(targets):
            for target in targets:
                self._send_share(dim, pos, target, total // len(targets), SPLITTER)

    def split_space(self, dim, pos, shares):
        """按原始份数计算每份，遮挡导致未落位的份额仍保存在分配器中。"""
        key = dim, pos
        if key in self._busy or shares <= 0 or self._name(dim, pos) != SPLITTER:
            return
        facing = self._facing(dim, pos)
        first = offset(pos, DIRECTIONS[facing])
        if facing == 1 or self._name(dim, first) is None or self._container_at(dim, first):
            return
        self._busy.add(key)
        try:
            if not self._recover(dim, pos):
                return
            record = self._record(dim, pos)
            share = sum(row["count"] for row in record["items"]) // shares
            if not share:
                return
            deliveries, target = [], pos
            for _ in range(16):
                target = offset(target, DIRECTIONS[facing])
                if self._name(dim, target) is None:
                    break
                if not self._clear_center(dim, target):
                    continue
                point = tuple(value + 0.5 for value in target)
                remaining = share
                while remaining:
                    stack = record["items"][0]
                    take = min(stack["count"], remaining)
                    deliveries.append((point, dict(stack, count=take), (0, 0, 0)))
                    self._debit(record, SPLITTER, 0, take)
                    remaining -= take
                shares -= 1
                if not shares:
                    break
            if deliveries and self._name(dim, pos) == SPLITTER:
                self._drops.commit(dim, pos, record, deliveries)
        finally:
            self._busy.remove(key)
            self._orphan(dim, pos)

    def _withdraw(self, player, dim, pos, record, index=0, whole=False):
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
            self._debit(record, SPLITTER, index, take)
            point = self._factory.CreatePos(player).GetFootPos()
            if point is None:
                return
            record["transfer"] = {"op": "withdraw", "point": list(point), "reserved": [payload]}
            if self._inventory.write(dim, pos, record):
                applied = self._factory.CreateItem(player).SpawnItemToPlayerInv(payload, player)
                self._recover(dim, pos, bool(applied))
        finally:
            self._busy.remove(key)
            self._orphan(dim, pos)

    def _overflow(self, dim, pos, facing):
        ports = self._forms.ports(dim, pos, facing)
        worked = False
        for index, face in enumerate(ports):
            record = self._record(dim, pos)
            if not record["items"] or record.get("transfer") or self._name(dim, pos) != OVERFLOW:
                break
            stack = record["items"][0]
            share = max(1, stack["count"] // (len(ports) - index))
            target = offset(pos, DIRECTIONS[face])
            if self._container_at(dim, target):
                if self._send_share(dim, pos, target, share, OVERFLOW):
                    worked = True
            elif self._clear_center(dim, target):
                point = tuple(value + 0.5 for value in target)
                self._debit(record, OVERFLOW, 0, share)
                if self._drops.commit(dim, pos, record, [(point, dict(stack, count=share), (0, 0, 0))]):
                    worked = True
        return worked

    def _eject(self, dim, pos, target, direction, magnetic):
        record = self._record(dim, pos)
        if not record["items"] or record.get("transfer") or record.get("form_token"):
            return
        if self._name(dim, target) != "minecraft:air":
            if not magnetic or self._container_at(dim, target) or not self._clear_center(dim, target):
                return
        nearby = self._drops.snapshot(EJECTION_AREA if magnetic else COLLECTION_AREA, dim, target)
        for index, stack in enumerate(record["items"]):
            present = sum(drop.item["count"] for drop in nearby if item_name(drop.item) == item_name(stack))
            take = min(stack["count"], self._stations.maximum(stack) - present)
            if take > 0:
                break
        else:
            return
        payload = deepcopy(stack)
        self._debit(record, self._name(dim, pos), index, take)
        payload["count"] = take
        point = tuple(value + 0.5 for value in target)
        motion = tuple(value * (0.25 if magnetic else 0) for value in direction)
        return self._drops.commit(dim, pos, record, [(point, payload, motion)])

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
        name = self._forms.update(dim, pos)
        if name not in LOGISTICS:
            self._orphan(dim, pos)
            return
        if self._delay(dim, pos) > 0:
            return
        if name != OVERFLOW and name not in SIMPLE_FORMS and self._stations.control_power(dim, pos, -1):
            return
        self._busy.add(key)
        try:
            if self._recover(dim, pos) and self._collect(dim, pos, pos):
                self._delay(dim, pos, 9 if name in SIMPLE_CHUTES else 8)
        finally:
            self._busy.remove(key)
            self._orphan(dim, pos)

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
            if not self._recover(dim, pos):
                return
        finally:
            self._busy.remove(key)
        name = self._forms.update(dim, pos)
        if name not in LOGISTICS:
            self._orphan(dim, pos)
            return
        # 原方块的最后一次更新不应让新磁力溜槽立即收回刚掉出的库存。
        if args["blockName"] in SIMPLE_MAGNETIC_CHUTES and name not in SIMPLE_MAGNETIC_CHUTES:
            return
        if self._forms.entity_data(dim, pos) is None:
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
            if not self._recover(dim, pos):
                return
            if name == SPLITTER:
                self._delay(dim, pos, 8)
                self._split_containers(dim, pos)
                return
            powered = self._stations.control_power(dim, pos, -1)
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
            if not self._record(dim, pos).get("transfer") and self._name(dim, pos) == name:
                source = offset(pos, (0, 1, 0) if name in CHUTES else tuple(-n for n in direction))
                worked = self._pull(dim, pos, source) or worked
                # 掉落物可以落入槽体内部，Java 的碰撞收集独立于入口格吸取。
                if not self._record(dim, pos).get("transfer") and self._name(dim, pos) == name:
                    worked = self._collect(dim, pos, pos) or worked
            if worked:
                self._delay(dim, pos, 8)
        finally:
            self._busy.remove(key)
            self._orphan(dim, pos)

    def _simple_tick(self, dim, pos, magnetic):
        key = dim, pos
        self._busy.add(key)
        try:
            delay = self._delay(dim, pos)
            if magnetic:
                if delay or not self._record(dim, pos)["items"]:
                    return
            elif delay != 1:
                if not delay and self._record(dim, pos)["items"]:
                    self._delay(dim, pos, 9)
                return
            direction = DIRECTIONS[self._facing(dim, pos)]
            target = offset(pos, direction)
            worked = self._move(dim, pos, target) or self._eject(dim, pos, target, direction, magnetic)
            if magnetic and worked:
                self._delay(dim, pos, 8)
        finally:
            self._busy.remove(key)
            self._orphan(dim, pos)

    def _orphan(self, dim, pos):
        name = self._name(dim, pos)
        if name is None or name in LOGISTICS:
            return
        self._ticked.pop((dim, pos), None)
        if self._record(dim, pos).get("logistics"):
            self._refund(dim, pos)

    def _refund(self, dim, pos):
        key = (dim, pos)
        if key in self._busy:
            return
        self._busy.add(key)
        try:
            self._refund_locked(dim, pos)
        finally:
            self._busy.remove(key)

    def _refund_locked(self, dim, pos):
        record = self._record(dim, pos)
        if record.get("transfer") and not self._recover(dim, pos):
            # 保留有争议的转账凭据，先退还机器中无争议的其余库存。
            record = self._record(dim, pos)
            items, record["items"] = record["items"], []
            receipt = record["transfer"]
            receipt["original" if receipt["op"] in ("push", "place") else "result"] = receipt["reserved"]
            point = tuple(value + 0.5 for value in pos)
            items.extend(record.pop("remaining", []))
            self._drops.commit(dim, pos, record, [(point, stack) for stack in items])
            return
        record = self._record(dim, pos)
        remaining = dict(record, items=[]) if record.get("form_token") else None
        point = tuple(value + 0.5 for value in pos)
        items = record["items"] + record.get("remaining", [])
        self._drops.commit(dim, pos, remaining, [(point, item) for item in items])

    def advance(self, tick):
        for key, (expiry, axis) in self.wire_axes.items():
            if self._name(*key) == WIRE:
                data = self._forms.entity_data(*key)
                if data is not None:
                    data["axis"] = axis
                    del self.wire_axes[key]
                    continue
            if expiry < tick:
                del self.wire_axes[key]
        for _ in range(min(16, len(self._changed))):
            dim, pos = self._changed.pop()
            self._forms.update(dim, pos)
            self._orphan(dim, pos)
        for dim, pos in self._forms.advance():
            self._orphan(dim, pos)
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
            for dim, pos, record in self._inventory.scan(16, "logistics"):
                if record.get("logistics") and (dim, pos) not in self._busy:
                    self._orphan(dim, pos)

    def remove(self, args):
        if args["fullName"] in LOGISTICS:
            # 保存失败和同步重入都由加载位置的恢复扫描补退库存。
            dim, pos = args["dimension"], (args["x"], args["y"], args["z"])
            self._queue(dim, pos)
            if (dim, pos) not in self._busy:
                self._ticked.pop((dim, pos), None)
            self._refund(dim, pos)

    def _queue(self, dim, pos):
        self._changed.add((dim, pos))
        self._changed.update((dim, offset(pos, direction)) for direction in DIRECTIONS)

    def changed(self, args):
        """排队检查放置及邻块变化，避免转换触发的同步事件递归扩散。"""
        if args["blockName"] in LOGISTICS:
            self._queue(args.get("dimensionId", args.get("dimension")),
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
        name = self._forms.update(dim, pos)
        if name not in LOGISTICS:
            self._orphan(dim, pos)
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
        if (key in self._busy or face not in range(6) or self._used.get(player, -1) > tick
                or not self._stations.reachable(player, dim, pos) or self._name(dim, pos) != name):
            return
        record = self._record(dim, pos)
        if record.get("transfer"):
            return
        self._used[player] = tick + 8
        if name == SPLITTER:
            self._withdraw(player, dim, pos, record)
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
                    self._inventory.write(dim, pos, record)
                return
            if item and item.get("count", 0):
                contents, take = self._accept(record, name, item)
                if take and self._stations.replace_carried(player, item, take):
                    record["items"] = contents
                    if not self._inventory.write(dim, pos, record):
                        refund = deepcopy(item)
                        refund["count"] = take
                        self._stations.send(dim, self._factory.CreatePos(player).GetFootPos(), [refund])
            elif record["items"]:
                items, record["items"] = record["items"], []
                point = (pos[0] + 1.25, pos[1] + 0.5, pos[2] + 0.5)
                self._drops.commit(dim, pos, record, [(point, item) for item in items])
        finally:
            self._busy.remove(key)
            self._orphan(dim, pos)

    def toggle_port(self, dim, pos, face):
        key = dim, pos
        if key in self._busy or self._name(dim, pos) != OVERFLOW:
            return
        facing = self._facing(dim, pos)
        if face not in PORT_FACES[facing]:
            return
        record = self._record(dim, pos)
        if record.get("transfer"):
            return
        mask = record.get("ports", 0) ^ (1 << face)
        if mask & (1 << face):
            neighbours = self._forms.neighbours(dim, pos)
            if neighbours is None or neighbours[face][1] == face ^ 1:
                return
        self._busy.add(key)
        try:
            record.update(ports=mask, logistics=True)
            if self._inventory.write(dim, pos, record):
                self._sync_ports(dim, pos, facing, True)
                self._queue(dim, pos)
        finally:
            self._busy.remove(key)
            self._orphan(dim, pos)

    def _sync_ports(self, dim, pos, facing, force=False):
        record = self._record(dim, pos)
        mask = record.get("ports", 0)
        valid = mask & ~(3 << (facing & ~1))
        if valid != mask:
            record["ports"] = valid
            if record.get("transfer") or not self._inventory.write(dim, pos, record):
                return
            self._queue(dim, pos)
        if force or valid != mask:
            self._stations._system.BroadcastToAllClient(STATE_EVENT, {
                "dimensionId": dim, "pos": list(pos), "ports": valid})

    def turn(self, dim, pos, face):
        """锤击和方向轮盘共用溜槽的对冲及退款规则。"""
        name = self._forms.update(dim, pos)
        if name in LOGISTICS and (face != 1 or name not in ORDINARY_CHUTES):
            self._turn(dim, pos, face, chute_item(name))

    def _turn(self, dim, pos, face, item):
        neighbours = self._forms.neighbours(dim, pos)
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
                self._orphan(dim, pos)
        else:
            if self._forms.update(dim, pos, face) == OVERFLOW:
                self._sync_ports(dim, pos, self._facing(dim, pos), True)
            self._queue(dim, pos)
