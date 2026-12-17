# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""处理设备放置、容器贴附和放置后的邻居更新。"""

from copy import deepcopy

from anvilcraft_scripts.common.drop_recipes import TABLES, item_name
from anvilcraft_scripts.common.industry import POLE, WIRE
from anvilcraft_scripts.common.logistics import (
    CONTAINERS, DIRECTIONS, LOGISTICS, ORDINARY_CHUTES, PORT_FACES, SIMPLE_FORMS,
    chute_form, chute_item, offset, placement_facing,
)


class DevicePlacement(object):
    def __init__(self, world, stations, log, used):
        self._api, self._factory, self._level = world.api, world.factory, world.level
        self._name, self._forms, self._busy = world.name, world.forms, world.busy
        self._stations, self._log, self._used = stations, log, used
        self.wire_axes = {}
        self.changed = set()

    def load(self):
        whitelist = self._factory.CreateBlockUseEventWhiteList(self._level)
        for name in sorted(CONTAINERS):
            if not whitelist.AddBlockItemListenForUseEvent(name):
                self._log.warning("[AnvilCraft] could not register chute placement on %s", name)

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
                    self.queue(dim, target)
            if not placed and game_type == 0:
                refund = deepcopy(item)
                refund["count"] = 1
                self._stations.send(dim, self._factory.CreatePos(player).GetFootPos(), [refund])
        finally:
            self._busy.remove(key)
        return True

    def queue(self, dim, pos):
        self.changed.add((dim, pos))
        self.changed.update((dim, offset(pos, direction)) for direction in DIRECTIONS)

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
