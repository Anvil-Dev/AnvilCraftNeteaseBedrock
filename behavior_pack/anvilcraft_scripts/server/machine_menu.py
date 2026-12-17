# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""机器分页界面只接受服务器本次展示的操作，库存变化后旧选项失效。"""

import json
from random import getrandbits

from anvilcraft_scripts.common.drop_recipes import item_name
from anvilcraft_scripts.common.industry import (
    BATCH, CELLS, CHARGER, COLLECTOR, COMPARE, CONTROLS, CRATE, CUTTER, FILTER, POWER, PRODUCTION, PULSE, TRAP, WIRE,
)
from anvilcraft_scripts.server.production import INTERVALS, RADII
from anvilcraft_scripts.server.placement import harvest
from anvilcraft_scripts.common.signals import content, sample
from anvilcraft_scripts.common.logistics import DIRECTIONS, PORT_FACES, offset


class MachineMenu(object):
    def __init__(self, machines):
        self.machines = machines
        self.flow = machines.flow
        self.stations = machines.stations
        self.system = machines.world.system
        self.sessions = {}

    def valid(self, player, dim, pos, name):
        return ((dim, pos) not in self.stations.busy and self.stations.reachable(player, dim, pos)
                and self.stations.factory.CreateGame(self.stations.level).GetPlayerGameType(player) in (0, 1)
                and self.flow.world.name(dim, pos) == name)

    def use(self, args):
        name = args["blockName"]
        if args.get("cancel") or name not in (CRATE, POWER, TRAP, WIRE) + CONTROLS + CELLS + PRODUCTION:
            return False
        player, dim = args["playerId"], args["dimensionId"]
        pos = args["x"], args["y"], args["z"]
        if not self.valid(player, dim, pos, name):
            return True
        if name == TRAP:
            if self.stations.carried(player):
                return False
            args["cancel"] = True
            harvest(self.machines, dim, pos, False)
            return True
        if name == WIRE:
            if item_name(self.stations.carried(player) or {}) != WIRE:
                return False
            args["cancel"] = True
            self.edit_wire(player, dim, pos, args)
            return True
        args["cancel"] = True
        if self.flow.used.get(player, 0) <= self.stations.tick:
            self.flow.used[player] = self.stations.tick + 10
            self.open(player, dim, pos, name)
        return True

    def edit_wire(self, player, dim, pos, args):
        if self.flow.used.get(player, 0) > self.stations.tick:
            return
        self.flow.used[player] = self.stations.tick + 8
        face = self.flow.world.facing(dim, pos)
        data = self.flow.forms.entity_data(dim, pos)
        if data is None:
            return
        if self.stations.factory.CreatePlayer(player).isSneaking():
            for step in range(1, 6):
                other = (face + step) % 6
                support = self.flow.world.name(dim, offset(pos, DIRECTIONS[other]))
                if support and support not in (WIRE, "minecraft:air", "minecraft:water"):
                    self.flow.forms.update(dim, pos, other)
                    return
            return
        hit = [args.get("click" + axis, 0.5) - 0.5 for axis in "XYZ"]
        side = max(PORT_FACES[face], key=lambda i: sum(a * b for a, b in zip(hit, DIRECTIONS[i])))
        data["disabled"] = (data["disabled"] or 0) ^ (1 << side)

    def open(self, player, dim, pos, name, page=0):
        record = self.flow.inventory.get(dim, pos)
        if record.get("transfer"):
            return
        if name in CONTROLS + (POWER,):
            title, rows = self.controls(player, name, record.get("config", {}))
            self.present(player, dim, pos, name, title, rows, page, record)
            return
        stacks = record["items"]
        title = u"板条箱    %d / 2048" % sum(self.flow.containers.volume(row) for row in stacks)
        rows = [(u"存入手持物品", "deposit", 0)]
        rows.extend((u"取出 %s × %d" % (item_name(row).split(":")[-1], row["count"]), "take", i)
                    for i, row in enumerate(stacks))
        if name == COLLECTOR:
            config = record.get("config", {})
            title = u"物品收集器"
            rows.insert(0, (u"范围 %d 格" % RADII[config.get("radius", 0)], "radius", 4))
            rows.insert(1, (u"间隔 %d 刻" % INTERVALS[config.get("interval", 1)], "interval", 4))
            rows.insert(2, (u"设置或清除手持过滤", "filter", self.stations.carried(player)))
        elif name in BATCH:
            title = u"批量切石机" if name == CUTTER else u"批量合成机"
            if record.get("dispatch"):
                rows = [(u"待发货，检查出口", "refresh", None)]
            else:
                plans = self.machines.production.plans(name, record)
                if name != CUTTER:
                    carried = self.stations.carried(player)
                    layout = record.get("layout", [None] * 9)
                    for slot, template in enumerate(layout):
                        label = item_name(template).split(":")[-1] if template else u"空"
                        rows.append((u"样板 %d 行 %d 列 · %s" % (slot // 3 + 1, slot % 3 + 1, label),
                                     "template", (slot, carried)))
                for i, (_, products) in enumerate(plans):
                    label = item_name(products[0]).split(":")[-1]
                    selected = i == record.get("recipe", 0) % len(plans)
                    rows.append(((u"✓ " if selected else u"") + label + u" ×%d" % products[0]["count"], "recipe", i))
        if name in CELLS:
            title = (u"充电器" if name == CHARGER else u"放电器") + u"  %d / 1200" % record.get("progress", 0)
            if record.get("progress"):
                rows = []
        self.present(player, dim, pos, name, title, rows, page, record)

    def present(self, player, dim, pos, name, title, rows, page, snapshot):
        last = max(0, (len(rows) - 1) // 6)
        page = min(page, last)
        actions = list(rows[page * 6:page * 6 + 6])
        if page:
            actions.append((u"上一页", "page", page - 1))
        if page < last:
            actions.append((u"下一页", "page", page + 1))
        token = "%032x" % getrandbits(128)
        self.sessions[player] = (token, self.stations.tick + 900, dim, pos, name, actions, snapshot, page)
        self.system.NotifyToClient(player, "MachinePanel", dict(token=token, title=title,
                                   labels=[row[0] for row in actions]))

    def choose(self, args):
        player, index = args.get("playerId"), args.get("index")
        if not isinstance(player, basestring) or type(index) not in (int, long):
            return
        session = self.sessions.get(player)
        if not session or session[0] != args.get("token"):
            return
        token, until, dim, pos, name, rows, previous, page = self.sessions.pop(player)
        if name == FILTER:
            if until > self.stations.tick and 0 <= index < len(rows) and self.stations.carried(player) == previous:
                self.edit_filter(player, previous, rows[index], page)
            return
        if (until <= self.stations.tick or not 0 <= index < len(rows)
                or not self.valid(player, dim, pos, name)):
            return
        record = self.flow.inventory.get(dim, pos)
        _, action, value = rows[index]
        if action == "page":
            page = value
        elif record == previous:
            if action == "template":
                slot, item = value
                layout = record.setdefault("layout", [None] * 9)
                layout[slot] = dict(item, count=1) if item and item.get("count") else None
                if not any(layout):
                    del record["layout"]
                record.update(logistics=True, recipe=0)
                self.stations.inventory.write(dim, pos, record)
            elif action == "recipe":
                record["recipe"] = value
                self.stations.inventory.write(dim, pos, record)
            elif action == "filter":
                record.update(logistics=True, filter=value or None)
                self.stations.inventory.write(dim, pos, record)
            elif action in ("interval", "radius") or name in CONTROLS + (POWER,):
                self.configure(dim, pos, record, action, value)
            elif action == "deposit":
                self.deposit(player, dim, pos, name, record)
            elif action == "take":
                self.flow.withdraw(player, dim, pos, record, value, True)
        if self.valid(player, dim, pos, name):
            self.open(player, dim, pos, name, page)

    def samples(self, player):
        inventory = self.stations.factory.CreateItem(player)
        kind = self.flow.world.api.GetMinecraftEnum().ItemPosType.INVENTORY
        for slot in range(36):
            item = inventory.GetPlayerItem(kind, slot, True)
            if item and item.get("count", 0) > 0:
                yield item

    def controls(self, player, name, config):
        if name == POWER:
            return u"创造发电机   %d" % config.get("supply", 8192), [
                (u"调整功率 %+d" % value, "supply", value) for value in (-1, 1, -64, 64, -8192, 8192)]
        if name == COMPARE:
            return u"方块比较器", [(u"精确比较" if config.get("precise") else u"仅比较类型", "precise", None),
                                      (u"切换比较轴", "axis", None)]
        if name == PULSE:
            rows = [((u"上升沿", u"下降沿", u"循环")[config.get("mode", 0)], "mode", 3),
                    (u"反相输出" if config.get("invert") else u"正常输出", "invert", None)]
            for key, label in (("delay", u"等待"), ("duration", u"持续")):
                for delta in (-1, 1, -20, 20, -1000, 1000):
                    rows.append((u"%s %d  %+d" % (label, config.get(key, 2), delta), key, delta))
            return u"脉冲发生器 · 游戏刻", rows
        rows = [(u"范围 %d 格" % config.get("range", 1), "range", 8),
                (u"全部满足" if config.get("all") else u"任意满足", "all", None),
                ((u"正常输出", u"反向输出", u"强度取反")[config.get("output", 0)], "output", 3)]
        tests = config.get("samples", [])
        for index, rule in enumerate(tests):
            rows.append((u"移除 %s ×%d" % (item_name(rule).split(":")[-1], rule["count"]), "remove", index))
        if len(tests) < 9:
            for item in self.samples(player):
                rows.append((u"添加 %s ×%d" % (item_name(item).split(":")[-1], item["count"]), "add", item))
        return u"物品探测器", rows

    def configure(self, dim, pos, record, key, value):
        config = record.setdefault("config", {})
        if key == "supply":
            config[key] = max(-65536, min(65536, config.get(key, 8192) + value))
        elif key == "remove":
            config["samples"].pop(value)
        elif key == "add":
            config.setdefault("samples", []).append(value)
        elif key in ("delay", "duration"):
            other = "duration" if key == "delay" else "delay"
            config[key] = min(24000, max(0, config.get(key, 2) + value))
            if not config[key] and not config.get(other, 2):
                config[other] = 1
        elif key == "interval":
            config[key] = (config.get(key, 1) + 1) % value
        elif key == "range":
            config[key] = config.get(key, 1) % value + 1
        elif value is None:
            config[key] = not config.get(key)
        else:
            config[key] = (config.get(key, 0) + 1) % value
        record["logistics"] = True
        self.stations.inventory.write(dim, pos, record)

    def use_filter(self, args):
        if item_name(args.get("itemDict") or {}) != FILTER:
            return
        player = args.get("playerId") or args.get("entityId")
        item = self.stations.carried(player)
        if item_name(item or {}) == FILTER:
            args["cancel"] = True
            self.edit_filter(player, item, (None, None, None), 0)

    def edit_filter(self, player, item, row, page):
        config = content(item)
        entries = config.setdefault("entries", [])
        _, key, value = row
        if key == "page":
            page = value
        elif key:
            if key == "remove":
                entries.pop(value)
            elif key == "add" and len(entries) < 18:
                entries.append(value)
            else:
                config[key] = not config.get(key)
            item = dict(item, extraId="acf:" + json.dumps(config, separators=(",", ":")))
            if not self.stations.factory.CreateItem(player).SpawnItemToPlayerCarried(item, player):
                return
        rows = [(u"拒绝列表" if config.get("deny") else u"允许列表", "deny", None),
                (u"匹配附加数据" if config.get("precise") else u"仅匹配种类", "precise", None)]
        rows.extend((u"移除 " + rule[0].split(":")[-1], "remove", i) for i, rule in enumerate(entries))
        if len(entries) < 18:
            rows.extend((u"添加 " + item_name(s).split(":")[-1], "add", sample(s))
                        for s in self.samples(player) if item_name(s) != FILTER)
        self.present(player, None, None, FILTER, u"过滤器  %d / 18" % len(entries), rows, page, item)

    def deposit(self, player, dim, pos, name, record):
        item = self.stations.carried(player)
        if not item or not item.get("count"):
            return
        contents, amount = self.flow.containers.accept(record, name, item)
        if not amount:
            return
        key = dim, pos
        self.stations.busy.add(key)
        try:
            record.update(logistics=True, transfer={"op": "pull", "result": contents,
                          "reserved": [dict(item, count=amount)]})
            if self.stations.inventory.write(dim, pos, record):
                self.flow.transfer.recover(dim, pos, bool(self.stations.replace_carried(player, item, amount)))
        finally:
            self.stations.busy.remove(key)
            self.flow.orphan(dim, pos)
