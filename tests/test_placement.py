# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""验证捕蟹笼进度、远距离放置和拒绝写入时的物品守恒。"""

import unittest
from test_magnet_logistics import LogisticsFixture
from anvilcraft_scripts.common.industry import PLACER, TRAP
from anvilcraft_scripts.common.logistics import DIRECTIONS, offset


class PlacementTests(LogisticsFixture, unittest.TestCase):
    def setUp(self):
        super(PlacementTests, self).setUp()
        self.m = self.events._automation
        self.world.GetBlockBasicInfo = lambda name: {"name": name} if name == "minecraft:stone" else None
        self.world.MayPlace = lambda *args: True
        self.world.GetBlockStatesFromAuxValue = lambda *args: {}
        self.cell(self.pos, PLACER, aux=5)
        self.cell((-1, 63, 0), PLACER, aux=5)
        self.box((-2, 63, 0), [self.item("stick", 1), self.item("stone", 3)])

    def test_range_and_occupied_target(self):
        for _ in range(2):
            self.m.impact(0, self.pos, PLACER, 6)
        self.assertEqual("minecraft:stone", self.world.cells[0, (5, 63, 0)])
        self.assertEqual(2, self.world.containers[0, (-2, 63, 0)][1]["count"])

    def test_rejected_target_reuses_reserved_item_on_reload(self):
        self.world.refuse_cells.add((0, (2, 63, 0)))
        self.m.impact(0, self.pos, PLACER, 0)
        self.assertEqual(1, self.contents(self.pos)[0]["count"])
        self.bind()
        self.world.refuse_cells.clear()
        self.events._automation.impact(0, self.pos, PLACER, 0)
        self.assertEqual(2, self.world.containers[0, (-2, 63, 0)][1]["count"])
        self.assertFalse(self.contents(self.pos))

    def test_reload_between_reservation_and_block_write(self):
        class InterruptedWrite(Exception):
            pass

        write = self.stations.inventory.write

        def interrupt(dim, pos, record):
            if record.get("transfer", {}).get("op") == "place":
                raise InterruptedWrite()
            return write(dim, pos, record)

        self.stations.inventory.write = interrupt
        with self.assertRaises(InterruptedWrite):
            self.m.impact(0, self.pos, PLACER, 0)
        self.bind()
        self.events._automation.impact(0, self.pos, PLACER, 0)
        self.assertEqual("minecraft:stone", self.world.cells[0, (2, 63, 0)])
        self.assertEqual(2, self.world.containers[0, (-2, 63, 0)][1]["count"])

    def test_removed_block_is_not_refunded_after_lost_placement_outcome(self):
        target = (2, 63, 0)
        write = self.world.SetBlockNew

        def lose_outcome(*args):
            result = write(*args)
            self.world.allow_save = False
            return result

        self.world.SetBlockNew = lose_outcome
        self.m.impact(0, self.pos, PLACER, 0)
        self.assertEqual("minecraft:stone", self.world.cells[0, target])
        write(target, {"name": "minecraft:air"}, 0, 0)
        self.world.allow_save = True
        self.world.SetBlockNew = write
        self.bind()
        self.events._automation.impact(0, self.pos, PLACER, 0)
        self.assertEqual("minecraft:air", self.world.cells[0, target])
        self.assertFalse(self.contents(self.pos))
        self.assertEqual(2, self.world.containers[0, (-2, 63, 0)][1]["count"])

    def test_wet_trap_progress_biome_and_collection_once(self):
        self.cell(self.pos, TRAP, aux=2)
        self.world.liquids[0, self.pos] = {"name": "minecraft:water"}
        self.world.CreateBiome = lambda level: self.world
        self.world.GetBiomeName = lambda pos, dim: "minecraft:river"
        for side in DIRECTIONS[:3]:
            self.cell(offset(self.pos, side), "minecraft:water")
        for _ in range(16):
            self.events._random_tick(dict(fullName=TRAP, posX=0, posY=63, posZ=0, dimensionId=0))
        self.bind()
        for _ in range(2):
            self.events._automation.impact(0, self.pos, TRAP, 3)
        names = [d.item["newItemName"] for d in self.world.drops.values()]
        self.assertEqual(15, names.count("minecraft:salmon"))
        self.assertGreaterEqual(names.count("anvilcraft:crab_claw"), 3)
        self.assertEqual(33, len(names))
