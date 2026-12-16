# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""回放采集区域、落砧优先级、红石边沿和机器方向。"""

import unittest

from test_magnet_logistics import LogisticsFixture
from anvilcraft_scripts.common.industry import DEVOURER


class AutomationTests(LogisticsFixture, unittest.TestCase):
    def setUp(self):
        super(AutomationTests, self).setUp()
        self.machine = self.events._automation
        self.cell(self.pos, DEVOURER, aux=5)
        self.broken = []
        setter = self.world.SetBlockNew

        def destroy(pos, block, mode, dimension):
            name = self.world.cells.get((dimension, pos))
            if not setter(pos, block, mode, dimension):
                return False
            if mode == 1:
                self.broken.append(pos)
                entity = self.world.CreateEngineItemEntity(dict(newItemName=name, count=1), dimension,
                                                  tuple(v + 0.5 for v in pos))
                drop = self.world.drops[entity]
                drop.SetFootPos = lambda point: setattr(drop, "pos", point)
            return True
        self.world.SetBlockNew = destroy

    def test_cutter_wins_over_crushing_and_skips_bedrock(self):
        self.cell((0, 62, 0), "minecraft:stonecutter_block")
        for name in ("minecraft:cobblestone", "minecraft:bedrock"):
            self.cell(self.pos, name)
            self.events._process(0, self.pos, name, "gravity")
        self.assertEqual([self.pos], self.broken)
        self.assertEqual("minecraft:bedrock", self.world.cells[0, self.pos])

    def test_redstone_rising_edge_collects_into_rear_chest(self):
        box = (-1, 63, 0)
        self.box(box)
        target = (1, 63, 0)
        self.cell(target, "minecraft:cobblestone")
        self.world.power.add((0, self.pos))
        self.tick(self.pos)
        self.cell(target, "minecraft:cobblestone")
        self.tick(self.pos)
        self.assertEqual([target], self.broken)
        self.assertEqual(1, self.world.containers[0, box][0]["count"])
        self.assertFalse(self.world.drops)

    def test_resume_downward_move_after_destination_refused(self):
        self.cell(self.pos, DEVOURER)
        below = (0, 62, 0)
        self.world.refuse_cells.add((0, below))
        self.machine.impact(0, self.pos, DEVOURER, 1)
        self.world.refuse_cells.clear()
        self.bind()
        self.events._automation.advance(30)
        self.events._automation.advance(60)
        self.assertEqual(DEVOURER, self.world.cells[0, below])
        self.assertEqual("minecraft:air", self.world.cells[0, self.pos])

    def test_maximum_plane_chain_and_downward_motion(self):
        self.cell(self.pos, DEVOURER)
        for x in (0, 4, 5):
            self.cell((x, 62, 0), "minecraft:cobblestone")
        for y in range(63, 72):
            self.cell((4, y, 0), "minecraft:gravel")
        self.machine.impact(0, self.pos, DEVOURER, 9)
        self.assertEqual(10, len(self.broken))
        self.assertEqual(DEVOURER, self.world.cells[0, (0, 62, 0)])
        self.assertNotIn((4, 71, 0), self.broken)
        self.assertNotIn((5, 62, 0), self.broken)
