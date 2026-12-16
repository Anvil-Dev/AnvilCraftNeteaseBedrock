# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""回放换芯、随机磁化、手持磁铁的冷却和节点生命周期。"""

import unittest

from test_drop_work import GroundItem, LOG
from test_magnet_logistics import Factory
from anvilcraft_scripts.common.logistics import DIRECTIONS, offset
from anvilcraft_scripts.common.magnets import MAGNETS, HAND_MAGNET, NODE, HELD
from anvilcraft_scripts.server.impact_events import ImpactEvents


class Movable(GroundItem):
    def GetEngineTypeStr(self):
        return self.item["newItemName"] if self.item["newItemName"] in (NODE, "minecraft:xp_orb") else "minecraft:item"

    def SetFootPos(self, point):
        self.pos = point
        return True


class MagneticWorld(Factory):
    def __init__(self):
        super(MagneticWorld, self).__init__()
        self.durability = 255

    def GetItemDurability(self, kind, slot):
        return self.durability

    def SetItemDurability(self, kind, slot, value):
        self.durability = value
        return True

    def CreateEngineEntityByTypeStr(self, kind, pos, rot, dim):
        self.drops["node"] = Movable(kind, 1, pos, dim)
        return "node"


class MagneticToolsTests(unittest.TestCase):
    def setUp(self):
        self.world = MagneticWorld()
        self.pos = (0, 65, 0)
        self.bind()

    def bind(self):
        self.events = ImpactEvents(self.world, LOG)
        self.events.listen(self.world)

    def use(self, name):
        self.events._stations.tick += 10
        self.world.callbacks["ServerBlockUseEvent"](dict(blockName=name, dimensionId=0, playerId="player",
                                                        x=0, y=65, z=0, face=2))

    def test_core_exchange_preserves_held_anvil_and_returns_correct_material(self):
        w = self.world
        w.cells[0, self.pos] = MAGNETS[1]
        w.cells[0, (0, 62, 0)] = "minecraft:chipped_anvil"
        self.events._magnets.step(0, self.pos)
        w.carried = dict(newItemName="minecraft:iron_ingot", count=1)
        self.use(MAGNETS[1])
        self.assertEqual(MAGNETS[2], w.cells[0, self.pos])
        self.assertIsNone(w.carried)
        w.sneaking = True
        self.use(MAGNETS[2])
        self.assertEqual(MAGNETS[1], w.cells[0, self.pos])
        self.assertEqual("minecraft:iron_ingot", w.player_inventory[-1]["newItemName"])
        self.assertEqual(HELD["minecraft:chipped_anvil"], w.cells[0, (0, 64, 0)])

    def test_surrounded_core_magnetizes_and_stays_powered(self):
        w = self.world
        w.cells[0, self.pos] = MAGNETS[2]
        w.power.add((0, self.pos))
        for side in DIRECTIONS:
            w.cells[0, offset(self.pos, side)] = MAGNETS[0]
        w.callbacks["BlockRandomTickServerEvent"](dict(fullName=MAGNETS[2], dimensionId=0, posX=0, posY=65, posZ=0))
        self.assertEqual(MAGNETS[0], w.cells[0, self.pos])
        self.assertTrue(w.messages[-1][2]["lit"])

    def test_pull_limits_dimension_distance_and_durability(self):
        w = self.world
        w.carried = dict(newItemName=HAND_MAGNET, count=1)
        for key, dim, x in (("item", 0, 6), ("far", 0, 10), ("other", 1, 2), ("xp", 0, -4)):
            w.drops[key] = Movable("minecraft:xp_orb" if key == "xp" else "minecraft:diamond", 4, (x, 63, 0), dim)
        for _ in range(2):
            w.callbacks["ServerItemTryUseEvent"](dict(playerId="player", itemDict=w.carried))
        self.events._hand.advance(1)
        self.assertEqual(254, w.durability)
        self.assertEqual(w.player.feet, w.drops["xp"].pos)
        self.assertEqual(w.player.feet, w.drops["item"].pos)
        self.assertEqual(10, w.drops["far"].pos[0])
        self.assertEqual(2, w.drops["other"].pos[0])

    def test_node_survives_reload_and_disappears_with_support(self):
        w = self.world
        w.carried = dict(newItemName=HAND_MAGNET, count=1)
        w.sneaking = True
        w.cells[0, self.pos] = "minecraft:stone"
        w.callbacks["ServerItemUseOnEvent"](dict(entityId="player", itemDict=w.carried, dimensionId=0,
                                                 x=0, y=65, z=0, blockName="minecraft:stone"))
        self.bind()
        w.drops["item"] = Movable("minecraft:diamond", 1, (0.2, 66, 0.3), 0)
        self.events._hand.advance(1)
        self.assertEqual((0.5, 66, 0.5), w.drops["item"].pos)
        self.assertEqual((0, 0, 0), w.motions["item"])
        w.cells[0, self.pos] = "minecraft:air"
        destroy = w.DestroyEntity
        w.DestroyEntity = lambda entity: False
        self.events._hand.advance(2)
        w.DestroyEntity = destroy
        self.bind()
        self.events._hand.advance(4)
        self.assertNotIn("node", w.drops)
