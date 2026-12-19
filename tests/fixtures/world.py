# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""模拟方块读写、实体、掉落物与可拒绝的存档写入。"""

import copy
import logging
import math

LOG = logging.getLogger("workshop-test")
LOG.addHandler(logging.NullHandler())


class GroundItem(object):

    def __init__(self, name, count, pos, dim, **data):
        self.item = dict(data, newItemName=name, newAuxValue=0, count=count)
        self.pos = pos
        self.dim = dim

    def GetEngineTypeStr(self):
        return "minecraft:item"

    def GetEntityDimensionId(self):
        return self.dim

    def GetFootPos(self):
        return self.pos


class Actor(object):

    def __init__(self, material):
        self.nbt = {"FallingBlock": {"name": material}}
        self.feet = (-0.5, 67, 1.5)

    def GetFootPos(self):
        return self.feet

    def GetEntityNBTTags(self):
        return self.nbt


class Engine(object):
    """只提供回放用到的引擎读数，事件顺序与射线命中由用例指定。"""

    class RayFilterType(object):
        OnlyBlocks = 2

    def __init__(self):
        self.callbacks = {}
        self.loaded = True
        self.actor = Actor("minecraft:anvil")
        self.cells = {(1, (-1, 63, 1)): "minecraft:cobblestone"}
        self.hit = {"identifier": "minecraft:cobblestone", "pos": (-1, 63, 1)}
        self.writes = []
        self.liquids = {}
        self.drops = {}
        self.save = {}
        self.states = {}
        self.refuse = set()
        self.allow_save = True
        self.allow_retract = True
        self.save_results = []
        self.new_ids = 0
        self.picked_up = None

    def CreateChunkSource(self, level):
        return self

    def CheckChunkState(self, dim, pos):
        return self.loaded

    def CreateExtraData(self, level):
        return self

    def ListenForEvent(self, namespace, system, name, listener, callback):
        if callback.im_self is not listener:
            raise ValueError("事件监听实例与回调所属实例不一致: %s" % name)
        self.callbacks[name] = callback

    def GetEngineCompFactory(self):
        return self

    def GetLevelId(self):
        return "level"

    def GetEngineNamespace(self):
        return "Minecraft"

    def GetEngineSystemName(self):
        return "Engine"

    def GetMinecraftEnum(self):
        return self

    def CreateBlockInfo(self, level):
        return self

    def CreateEntityDefinitions(self, entity):
        return self.actor

    def GetIntPos(self, pos):
        return tuple(int(math.floor(value)) for value in pos)

    def getEntitiesOrBlockFromRay(self, dimension, pos, direction, distance, through, kind):
        return [self.hit] if self.hit is not None else None

    def GetBlockNew(self, pos, dimension):
        return {"name": self.cells.get((dimension, pos), "minecraft:air")}

    def SetBlockNew(self, pos, block, mode, dimension, legacy=True, updateNeighbors=True):
        self.writes.append((dimension, pos, block["name"]))
        self.cells[dimension, pos] = block["name"]
        return True

    def GetLiquidBlock(self, pos, dimension):
        value = self.liquids.get((dimension, pos))
        return dict(value) if value else None

    def SetLiquidBlock(self, pos, block, dimension):
        self.liquids[dimension, pos] = dict(block)
        return True

    def CreateEngineType(self, entity):
        return self.drops.get(entity)

    def CreateBlock(self, level):
        return self

    def CreateBlockUseEventWhiteList(self, level):
        return self

    def AddBlockItemListenForUseEvent(self, name):
        return True

    def LookupBlocksByBlockTag(self, tag):
        return []

    def CreateDimension(self, entity):
        return self.drops.get(entity)

    def CreatePos(self, entity):
        return self.drops[entity] if entity in self.drops else self.actor

    def CreateGame(self, level):
        return self

    def CreateItem(self, level):
        return self

    def CreateBlockState(self, level):
        return self

    def GetExtraData(self, key):
        return copy.deepcopy(self.save.get(key))

    def SetExtraData(self, key, value, save):
        accepted = self.save_results.pop(0) if self.save_results else self.allow_save
        if accepted:
            self.save[key] = copy.deepcopy(value)
        return accepted

    def GetBlockStates(self, pos, dim):
        return self.states

    def GetEntitiesInSquareArea(self, entity, start, end, dim):
        return list(self.drops.keys())

    def GetDroppedItem(self, entity, get_user_data):
        if entity in self.drops:
            return copy.deepcopy(self.drops[entity].item)

    def DestroyEntity(self, entity):
        if entity not in self.drops or (entity.startswith("new") and not self.allow_retract):
            return False
        del self.drops[entity]
        if self.picked_up:
            self.drops.pop(self.picked_up, None)
            self.picked_up = None
        return True

    def CreateEngineItemEntity(self, item, dim, pos):
        if item["newItemName"] in self.refuse:
            return None
        self.new_ids += 1
        entity = "new" + str(self.new_ids)
        drop = GroundItem(item["newItemName"], item["count"], pos, dim)
        drop.item = copy.deepcopy(item)
        self.drops[entity] = drop
        return entity
