# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""模拟玩家、方块实体、容器、红石和磁铁交互。"""

import copy

from fixtures.world import Engine, GroundItem
from anvilcraft_scripts.common.logistics import LOGISTICS
from anvilcraft_scripts.common.magnets import NODE


class Player(object):
    feet = (0.5, 63, 0.5)
    dim = 0

    def GetFootPos(self):
        return self.feet

    def GetEntityDimensionId(self):
        return self.dim


class Machines(Engine):

    class ItemPosType(object):
        CARRIED = 2

    def __init__(self):
        super(Machines, self).__init__()
        self.player = Player()
        self.carried = None
        self.refuse_hand = False
        self.refuse_block = False

    def CreatePos(self, entity):
        return self.player if entity == "player" else super(Machines, self).CreatePos(entity)

    def CreateDimension(self, entity):
        return self.player if entity == "player" else super(Machines, self).CreateDimension(entity)

    def GetPlayerItem(self, kind, slot, user_data):
        return copy.deepcopy(self.carried)

    def SpawnItemToPlayerCarried(self, item, player):
        if self.refuse_hand:
            return False
        self.carried = copy.deepcopy(item) if item["count"] else None
        return True

    def GetItemBasicInfo(self, name, aux=0):
        return {"maxStackSize": 1 if any(word in name for word in (
            "helmet", "chestplate", "leggings", "boots", "sword", "shulker_box")) else 64}

    def SetBlockNew(self, pos, block, mode, dimension, legacy=True, updateNeighbors=True):
        if self.refuse_block:
            return False
        old = self.cells.get((dimension, pos))
        if old and old.startswith("anvilcraft:"):
            self.callbacks["BlockRemoveServerEvent"](dict(
                fullName=old, dimension=dimension, x=pos[0], y=pos[1], z=pos[2]))
        return super(Machines, self).SetBlockNew(pos, block, mode, dimension, legacy, updateNeighbors)


class Motion(object):
    def __init__(self, world, entity):
        self.world, self.entity = world, entity

    def SetMotion(self, motion):
        if self.world.refuse_motion:
            return False
        self.world.motions[self.entity] = motion
        return True


class EntityData(dict):

    def __missing__(self, key):
        return None


class Factory(Machines):

    class ItemPosType(Machines.ItemPosType):
        INVENTORY = 0

    def __init__(self):
        super(Factory, self).__init__()
        self.durability = 255
        self.aux = {}
        self.cell_states = {}
        self.power = set()
        self.containers = {}
        self.refuse_container = False
        self.after_native_write = None
        self.refuse_cells = set()
        self.unloaded = set()
        self.motions = {}
        self.sneaking = False
        self.refuse_motion = False
        self.messages = []
        self.look = (0, 0, 1)
        self.game_type = 0
        self.may_place = True
        self.block_data = {}
        self.player_inventory = {}

    def CreateBlockEntityData(self, level):
        return self

    def GetBlockEntityData(self, dim, pos):
        return self.block_data.setdefault((dim, pos), EntityData())

    def GetPlayerItem(self, kind, slot, user_data):
        if kind == self.ItemPosType.INVENTORY:
            return copy.deepcopy(self.player_inventory.get(slot))
        return super(Factory, self).GetPlayerItem(kind, slot, user_data)

    def SpawnItemToPlayerInv(self, item, player, slot=-1):
        if self.refuse_hand:
            return False
        self.player_inventory[slot] = copy.deepcopy(item)
        return True

    def BroadcastToAllClient(self, name, data):
        self.messages.append((None, name, copy.deepcopy(data)))

    def NotifyToClient(self, player, name, data):
        self.messages.append((player, name, copy.deepcopy(data)))

    def CreateRedStone(self, level):
        return self

    def CreatePlayer(self, player):
        return self

    def CreateRot(self, entity):
        return self

    def GetRot(self):
        return 0, 0

    def GetDirFromRot(self, rotation):
        return self.look

    def GetPlayerGameType(self, player):
        return self.game_type

    def MayPlaceOn(self, name, aux, pos, facing):
        return self.may_place

    def isSneaking(self):
        return self.sneaking

    def CreateActorMotion(self, entity):
        return Motion(self, entity)

    def GetStrength(self, pos, dim):
        return 15 if (dim, pos) in self.power else 0

    def GetBlockPoweredState(self, pos, dim):
        return (dim, pos) in self.power

    def CheckChunkState(self, dim, pos):
        return self.loaded and (dim, tuple(pos)) not in self.unloaded

    def GetBlockCollision(self, pos, dim, getAll=False):
        return {"collision": {"min": [0, 0, 0], "max": [1, 1, 1]}}

    def GetBlockNew(self, pos, dim):
        return {"name": self.cells.get((dim, tuple(pos)), "minecraft:air"),
                "aux": self.aux.get((dim, tuple(pos)), 0)}

    def SetBlockNew(self, pos, block, mode, dimension, legacy=True, updateNeighbors=True):
        if (dimension, pos) in self.refuse_cells:
            return False
        result = super(Factory, self).SetBlockNew(pos, block, mode, dimension, legacy, updateNeighbors)
        if result:
            self.aux[dimension, pos] = block.get("aux", 0)
            self.cell_states.pop((dimension, pos), None)
            self.block_data.pop((dimension, pos), None)
            self.liquids.pop((dimension, pos), None)
        return result

    def GetBlockStates(self, pos, dim):
        default = ({"facing_direction": self.aux.get((dim, pos), 0)}
                   if self.cells.get((dim, pos)) in LOGISTICS else {})
        return copy.deepcopy(self.cell_states.get((dim, pos), default))

    def SetBlockStates(self, pos, states, dim):
        self.cell_states[dim, pos] = copy.deepcopy(states)
        if "facing_direction" in states:
            self.aux[dim, pos] = states["facing_direction"]
        return True

    def GetContainerSize(self, pos, dim):
        return len(self.containers[dim, pos]) if (dim, pos) in self.containers else -1

    def GetContainerItem(self, pos, slot, dim, user_data):
        return copy.deepcopy(self.containers[dim, pos][slot])

    def SpawnItemToContainer(self, item, slot, pos, dim):
        if self.refuse_container:
            return False
        self.containers[dim, pos][slot] = copy.deepcopy(item) if item and item.get("count", 0) else None
        if self.after_native_write:
            self.after_native_write()
        return True

    def GetItemDurability(self, kind, slot):
        return self.durability

    def SetItemDurability(self, kind, slot, value):
        self.durability = value
        return True

    def CreateEngineEntityByTypeStr(self, kind, pos, rot, dim):
        self.drops["node"] = Movable(kind, 1, pos, dim)
        return "node"


class Movable(GroundItem):
    def GetEngineTypeStr(self):
        return self.item["newItemName"] if self.item["newItemName"] in (NODE, "minecraft:xp_orb") else "minecraft:item"

    def SetFootPos(self, point):
        self.pos = point
        return True
