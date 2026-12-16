# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""机器分页界面只接受服务器本次展示的操作，库存变化后旧选项失效。"""

from random import getrandbits

from anvilcraft_scripts.common.drop_recipes import item_name
from anvilcraft_scripts.common.industry import CRATE, WIRE
from anvilcraft_scripts.common.logistics import DIRECTIONS, PORT_FACES, offset


class MachineMenu(object):
    def __init__(self, machines):
        self.machines = machines
        self.flow = machines.flow
        self.stations = machines.stations
        self.system = machines.system
        self.sessions = {}

    def valid(self, player, dim, pos, name):
        return ((dim, pos) not in self.stations.busy and self.stations.reachable(player, dim, pos)
                and self.stations.factory.CreateGame(self.stations.level).GetPlayerGameType(player) in (0, 1)
                and self.flow._name(dim, pos) == name)

    def use(self, args):
        name = args["blockName"]
        if args.get("cancel") or name not in (CRATE, WIRE):
            return False
        player, dim = args["playerId"], args["dimensionId"]
        pos = args["x"], args["y"], args["z"]
        if not self.valid(player, dim, pos, name):
            return True
        if name == WIRE:
            if item_name(self.stations.carried(player) or {}) != WIRE:
                return False
            args["cancel"] = True
            self.edit_wire(player, dim, pos, args)
            return True
        args["cancel"] = True
        if self.flow._used.get(player, 0) <= self.stations.tick:
            self.flow._used[player] = self.stations.tick + 10
            self.open(player, dim, pos, name)
        return True

    def edit_wire(self, player, dim, pos, args):
        if self.flow._used.get(player, 0) > self.stations.tick:
            return
        self.flow._used[player] = self.stations.tick + 8
        face = self.flow._facing(dim, pos)
        data = self.flow._forms.entity_data(dim, pos)
        if data is None:
            return
        if self.stations.factory.CreatePlayer(player).isSneaking():
            for step in range(1, 6):
                other = (face + step) % 6
                support = self.flow._name(dim, offset(pos, DIRECTIONS[other]))
                if support and support not in (WIRE, "minecraft:air", "minecraft:water"):
                    self.flow._forms.update(dim, pos, other)
                    return
            return
        hit = [args.get("click" + axis, 0.5) - 0.5 for axis in "XYZ"]
        side = max(PORT_FACES[face], key=lambda i: sum(a * b for a, b in zip(hit, DIRECTIONS[i])))
        data["disabled"] = (data["disabled"] or 0) ^ (1 << side)

    def open(self, player, dim, pos, name, page=0):
        record = self.flow._record(dim, pos)
        if record.get("transfer"):
            return
        stacks = record["items"]
        title = u"板条箱    %d / 2048" % sum(self.flow.volume(row) for row in stacks)
        rows = [(u"存入手持物品", "deposit", 0)]
        rows.extend((u"取出 %s × %d" % (item_name(row).split(":")[-1], row["count"]), "take", i)
                    for i, row in enumerate(stacks))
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
        if (until <= self.stations.tick or not 0 <= index < len(rows)
                or not self.valid(player, dim, pos, name)):
            return
        record = self.flow._record(dim, pos)
        _, action, value = rows[index]
        if action == "page":
            page = value
        elif record == previous:
            if action == "deposit":
                self.deposit(player, dim, pos, name, record)
            elif action == "take":
                self.flow._withdraw(player, dim, pos, record, value, True)
        if self.valid(player, dim, pos, name):
            self.open(player, dim, pos, name, page)

    def deposit(self, player, dim, pos, name, record):
        item = self.stations.carried(player)
        if not item or not item.get("count"):
            return
        contents, amount = self.flow._accept(record, name, item)
        if not amount:
            return
        key = dim, pos
        self.stations.busy.add(key)
        try:
            record.update(logistics=True, transfer={"op": "pull", "result": contents,
                          "reserved": [dict(item, count=amount)]})
            if self.stations.inventory.write(dim, pos, record):
                self.flow._recover(dim, pos, bool(self.stations.replace_carried(player, item, amount)))
        finally:
            self.stations.busy.remove(key)
            self.flow._orphan(dim, pos)
