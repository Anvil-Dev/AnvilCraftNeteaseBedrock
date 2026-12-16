# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""服务端移动原掉落物和经验球，磁化节点依附在方块的碰撞面上。"""

from math import floor

from anvilcraft_scripts.common.drop_recipes import item_name
from anvilcraft_scripts.common.magnets import HAND_MAGNET, NODE
from anvilcraft_scripts.server.inventory import Inventories


def wear(api, player, stations, item):
    """只消耗当前实际持有工具的耐久，创造模式免消耗。"""
    if stations.carried(player) != item:
        return False
    factory = api.GetEngineCompFactory()
    mode = factory.CreateGame(api.GetLevelId()).GetPlayerGameType(player)
    if mode == 1:
        return True
    if mode != 0:
        return False
    component = factory.CreateItem(player)
    kind = api.GetMinecraftEnum().ItemPosType.CARRIED
    remaining = component.GetItemDurability(kind, 0)
    if remaining is None or remaining <= 0:
        return False
    if remaining == 1:
        return stations.replace_carried(player, item, 1)
    return component.SetItemDurability(kind, 0, remaining - 1)


class HandMagnet(object):
    """共用五游戏刻冷却，节点以维度与支撑坐标去重并持久化。"""

    def __init__(self, api, system, log, stations):
        self._api, self._system, self._stations = api, system, stations
        self._factory, self._level = api.GetEngineCompFactory(), api.GetLevelId()
        self._nodes = Inventories(self._factory, self._level, log, "anvilcraft:magnetic_nodes_v1")
        self._until = {}
        self._pulls = {}

    def _near(self, dim, center, radius, types):
        low = tuple(int(floor(v - radius)) - 1 for v in center)
        high = tuple(int(floor(v + radius)) + 1 for v in center)
        game = self._factory.CreateGame(self._level)
        for entity in game.GetEntitiesInSquareArea(None, low, high, dim) or ():
            kind = self._factory.CreateEngineType(entity)
            if not kind or kind.GetEngineTypeStr() not in types:
                continue
            if self._factory.CreateDimension(entity).GetEntityDimensionId() != dim:
                continue
            pos = self._factory.CreatePos(entity).GetFootPos()
            if pos and all(abs(pos[i] + (0.125 if i == 1 else 0) - center[i]) < radius + 0.125
                           for i in range(3)):
                yield entity

    def use(self, args):
        if item_name(args.get("itemDict") or {}) != HAND_MAGNET:
            return
        player = args.get("playerId") or args.get("entityId")
        sneaking = self._factory.CreatePlayer(player).isSneaking()
        if "blockName" in args:
            args["ret"] = True
        elif sneaking:
            return
        else:
            args["cancel"] = True
        item = self._stations.carried(player)
        if (not item or item_name(item) != HAND_MAGNET or self._until.get(player, 0) > self._stations.tick):
            return
        dim = self._factory.CreateDimension(player).GetEntityDimensionId()
        self._until[player] = self._stations.tick + 8
        if sneaking:
            pos = args["x"], args["y"], args["z"]
            if dim == args["dimensionId"] and self._stations.reachable(player, dim, pos):
                self._toggle(dim, pos)
            return
        # 使用事件结束后再修改耐久，避免引擎把旧手持栈写回。
        self._pulls[player] = (dim, item)

    def _pull(self, player, dim, item):
        if self._factory.CreateDimension(player).GetEntityDimensionId() != dim:
            return
        feet = self._factory.CreatePos(player).GetFootPos()
        if feet and wear(self._api, player, self._stations, item):
            for entity in self._near(dim, feet, 8, ("minecraft:item", "minecraft:xp_orb", "minecraft:experience_orb")):
                self._factory.CreatePos(entity).SetFootPos(feet)

    def _toggle(self, dim, pos):
        record = self._nodes.get(dim, pos)
        if "point" in record:
            self._remove(dim, pos, record)
            return
        blocks = self._factory.CreateBlockInfo(self._level)
        name = (blocks.GetBlockNew(pos, dim) or {}).get("name")
        if not name or name == "minecraft:air":
            return
        shape = blocks.GetBlockCollision(pos, dim, True) or {}
        boxes = shape.get("collision", [])
        if isinstance(boxes, dict):
            boxes = [boxes]
        heights = [box["max"][1] for box in boxes if all(
            box["min"][i] <= 0.5 <= box["max"][i] for i in (0, 2))]
        if not heights or max(heights) <= 0:
            return
        point = [pos[0] + 0.5, pos[1] + max(heights), pos[2] + 0.5]
        if self._nodes.write(dim, pos, {"items": [], "support": name, "point": point}):
            self._show(dim, point)

    def _show(self, dim, point):
        if not list(self._markers(dim, point)):
            self._system.CreateEngineEntityByTypeStr(NODE, tuple(point), (0, 0), dim)

    def _markers(self, dim, point):
        for entity in self._near(dim, point, 0.2, (NODE,)):
            feet = self._factory.CreatePos(entity).GetFootPos()
            if feet and all(abs(a - b) < 0.001 for a, b in zip(feet, point)):
                yield entity

    def _remove(self, dim, pos, record):
        if not record.get("removing"):
            record["removing"] = True
            if not self._nodes.write(dim, pos, record):
                return
        for entity in self._markers(dim, record["point"]):
            if not self._system.DestroyEntity(entity):
                return
        self._nodes.write(dim, pos, None)

    def advance(self, tick):
        pulls, self._pulls = self._pulls, {}
        for player, (dim, item) in pulls.iteritems():
            self._pull(player, dim, item)
        if tick % 3 == 0:
            return
        for dim, pos, record in self._nodes.scan(64):
            if not self._factory.CreateChunkSource(self._level).CheckChunkState(dim, pos):
                continue
            current = self._factory.CreateBlockInfo(self._level).GetBlockNew(pos, dim)
            if not current:
                continue
            name, old = current["name"], record["support"]
            if record.get("removing") or (name != old and not (name.endswith("cauldron") and old.endswith("cauldron"))):
                self._remove(dim, pos, record)
                continue
            if tick % 30 == 1:
                self._show(dim, record["point"])
            center = tuple(v + 0.5 for v in pos)
            for entity in self._near(dim, center, 0.51, ("minecraft:item",)):
                self._factory.CreatePos(entity).SetFootPos(tuple(record["point"]))
                self._factory.CreateActorMotion(entity).SetMotion((0, 0, 0))
