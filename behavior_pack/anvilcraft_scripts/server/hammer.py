# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""铁砧锤的敲击、机器拆卸和方向轮盘。"""

from random import getrandbits

from anvilcraft_scripts.common.drop_recipes import ATTACHMENTS, STAMP, TABLES, item_name
from anvilcraft_scripts.common.logistics import LOGISTICS, ORDINARY_CHUTES, OVERFLOW, SPLITTER, chute_item
from anvilcraft_scripts.common.magnets import MAGNETS
from anvilcraft_scripts.common.industry import CELLS, COMPARE, CRYSTAL, DEVOURER, FIXED, HORIZONTAL, PLACER, TRAP
from anvilcraft_scripts.server.hand_magnet import wear
from anvilcraft_scripts.server.inventory import Inventories
from anvilcraft_scripts.server.drop_work import DropDelivery

HAMMER = "anvilcraft:anvil_hammer"
ORDER = (0, 2, 5, 3, 4, 1)


class Hammer(object):
    """服务端记录按下时的目标，客户端只能选择本次允许的方向。"""

    def __init__(self, api, system, stations, logistics, strike):
        self._api, self._system = api, system
        self._stations, self._logistics = stations, logistics
        self._factory, self._level = api.GetEngineCompFactory(), api.GetLevelId()
        self._strike = strike
        self._returns = Inventories(self._factory, self._level, stations._log, "anvilcraft:hammer_returns_v1")
        self._refunds = DropDelivery(system, self._factory, self._level, stations._log, self._returns)
        self._press, self._menus, self._until = {}, {}, {}

    def _valid(self, player, dim, pos):
        return (self._stations.reachable(player, dim, pos)
                and self._factory.CreateGame(self._level).GetPlayerGameType(player) in (0, 1)
                and item_name(self._stations.carried(player) or {}) == HAMMER)

    def hit(self, args):
        player, dim = args["playerId"], args["dimensionId"]
        item = self._stations.carried(player)
        if args.get("cancel") or item_name(item or {}) != HAMMER:
            return
        args["cancel"] = True
        pos = tuple(int(v) for v in args["pos"]) if "pos" in args else (args["x"], args["y"], args["z"])
        if self._until.get(player, 0) > self._stations.tick or not self._valid(player, dim, pos):
            return
        expected = args.get("blockName", args.get("fullName"))
        if self._logistics.world.name(dim, pos) != expected:
            return
        self._until[player] = self._stations.tick + 8
        if wear(self._api, player, self._stations, item):
            distance = 0
            if expected in (CRYSTAL, DEVOURER, SPLITTER, PLACER):
                distance = self._factory.CreateEntityDefinitions(player).GetEntityFallDistance() or 0
            self._strike(dim, pos, expected, "hammer", max(0, int(distance)) + 1)

    def use(self, args):
        name = args["blockName"]
        if args.get("cancel") or name not in LOGISTICS + TABLES + MAGNETS:
            return False
        player, dim = args["playerId"], args["dimensionId"]
        if item_name(self._stations.carried(player) or {}) != HAMMER:
            return False
        args["cancel"] = True
        pos = args["x"], args["y"], args["z"]
        tick = self._stations.tick
        if (self._until.get(player, 0) > tick or not self._valid(player, dim, pos)
                or self._logistics.world.name(dim, pos) != name):
            return True
        if self._factory.CreatePlayer(player).isSneaking():
            self._press.pop(player, None)
            self._until[player] = tick + 8
            self._remove(dim, pos, name)
        elif name in CELLS:
            self._until[player] = tick + 8
            key = dim, pos
            record = self._stations.inventory.get(dim, pos)
            if key not in self._stations.busy and not record.get("transfer") and not record["items"]:
                self._stations.busy.add(key)
                try:
                    self._factory.CreateBlockInfo(self._level).SetBlockNew(
                        pos, {"name": CELLS[1 - CELLS.index(name)], "aux": 0}, 0, dim)
                finally:
                    self._stations.busy.remove(key)
        elif name in TABLES:
            self._until[player] = tick + 8
            if args.get("face") != 1:
                if name in ATTACHMENTS:
                    self._exchange(dim, pos, name, STAMP, [ATTACHMENTS[name]],
                                   lambda: self._stations.reset(player, dim, pos, name))
        elif name in LOGISTICS and name not in FIXED + (TRAP,):
            old = self._press.get(player)
            if old and old[0] == dim and old[1] == pos:
                old[5] = tick
            else:
                self._press[player] = [dim, pos, self._logistics.forms.block(dim, pos), args.get("face"), tick, tick]
        return True

    def _remove(self, dim, pos, name):
        record = self._stations.inventory.get(dim, pos)
        if (dim, pos) in self._stations.busy or record.get("transfer") or record.get("form_token"):
            return
        blocks = self._factory.CreateBlockInfo(self._level)
        liquid = blocks.GetLiquidBlock(pos, dim)
        target = liquid if liquid and liquid.get("name") in ("minecraft:water", "minecraft:flowing_water") else {
            "name": "minecraft:air", "aux": 0}
        drops = [chute_item(name) if name in LOGISTICS else name]
        if name in ATTACHMENTS:
            drops = [STAMP, ATTACHMENTS[name]]
        self._exchange(dim, pos, name, target["name"], drops, lambda: blocks.SetBlockNew(pos, target, 0, dim))

    def _exchange(self, dim, pos, name, target, drops, change):
        record = {"items": [{"newItemName": drop, "newAuxValue": 0, "count": 1} for drop in drops],
                  "before": name, "after": target}
        if self._returns.get(dim, pos).get("before") or not self._returns.write(dim, pos, record):
            return
        if self._logistics.world.name(dim, pos) != name or not change():
            self._returns.write(dim, pos, None)
            return
        self._refund(dim, pos, record)

    def _refund(self, dim, pos, record):
        if not self._factory.CreateChunkSource(self._level).CheckChunkState(dim, pos):
            return
        current = self._logistics.world.name(dim, pos)
        if current == record["before"]:
            self._returns.write(dim, pos, None)
        elif current == record["after"]:
            point = tuple(v + 0.5 for v in pos)
            self._refunds.commit([(dim, pos, None)], dim, [(point, item) for item in record["items"]])

    def advance(self, tick):
        if tick % 30 == 0:
            self._refunds.retry()
            for dim, pos, record in self._returns.scan(16):
                self._refund(dim, pos, record)
        for player, (dim, pos, block, face, start, last) in self._press.items():
            if tick - last < 6 and last - start < 10:
                continue
            del self._press[player]
            if not block or not self._valid(player, dim, pos) or self._logistics.forms.block(dim, pos) != block:
                continue
            allowed = ORDER[:-1] if block["name"] in ORDINARY_CHUTES else ORDER
            if block["name"] in HORIZONTAL:
                allowed = ORDER[1:-1]
            facing = self._logistics.world.facing(dim, pos)
            if last - start < 10:
                if block["name"] == COMPARE:
                    record = self._stations.inventory.get(dim, pos)
                    config = record.setdefault("config", {})
                    config["axis"] = not config.get("axis")
                    record["logistics"] = True
                    self._stations.inventory.write(dim, pos, record)
                elif block["name"] == OVERFLOW:
                    self._logistics.toggle_port(dim, pos, face)
                elif facing in allowed:
                    self._logistics.turn(dim, pos, allowed[(allowed.index(facing) + 1) % len(allowed)])
                continue
            token = "%032x" % getrandbits(128)
            self._menus[player] = (token, tick + 300, dim, pos, block, allowed)
            self._until[player] = tick + 12
            self._system.NotifyToClient(player, "HammerWheel", {
                "token": token, "allowed": list(allowed), "facing": facing})
        for player, menu in self._menus.items():
            if tick >= menu[1]:
                del self._menus[player]

    def choose(self, args):
        player, face = args.get("playerId"), args.get("face")
        if not isinstance(player, basestring) or type(face) not in (int, long):
            return
        menu = self._menus.get(player)
        if not menu or menu[0] != args.get("token"):
            return
        token, expires, dim, pos, block, allowed = self._menus.pop(player)
        if (face in allowed and self._stations.tick < expires and self._valid(player, dim, pos)
                and self._logistics.forms.block(dim, pos) == block):
            self._logistics.turn(dim, pos, face)
