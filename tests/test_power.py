# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""回放网络合并、局部断网、跨维度隔离和充电续作。"""

import unittest
from fixtures.logistics import LogisticsFixture
from anvilcraft_scripts.common.power import Topology
from anvilcraft_scripts.common.industry import CHARGE, CRYSTAL, CHARGER, DISCHARGER, EMPTY, FULL, POLES, POWER


class TopologyTests(unittest.TestCase):
    def test_bridge_merge_split_and_chunk_unload(self):
        net = Topology()
        a, bridge, b = (0, (6, 0, 0)), (0, (16, 0, 0)), (0, (24, 0, 0))
        net.register(a, 2, 10)
        net.register(b, 0, -6)
        net.register((1, bridge[1]), 8, 0)
        self.assertFalse(net.working(b))
        net.register(bridge, 8, 0)
        self.assertTrue(net.working(b))
        net.remove(bridge)
        self.assertFalse(net.working(b))
        net.register(bridge, 8, 0)
        net.unload(0, 0, 0)
        self.assertFalse(net.working(b))


class PowerTests(LogisticsFixture, unittest.TestCase):
    def test_charge_pauses_and_resumes_after_reload(self):
        self.cell(self.pos, CHARGER)
        self.record(self.pos, dict(newItemName=EMPTY, count=1))
        self.tick(self.pos)
        self.assertTrue(self.world.block_data[0, self.pos]["active"])
        source = (1, 63, 0)
        self.cell(source, POWER)
        self.tick(source)
        self.tick(self.pos, 2)
        self.assertEqual(2, self.logistics.inventory.get(0, self.pos)["progress"])
        self.bind()
        self.tick(self.pos)
        self.assertEqual(2, self.logistics.inventory.get(0, self.pos)["progress"])
        self.tick(source)
        self.tick(self.pos, 1198)
        self.assertEqual(FULL, self.contents(self.pos)[0]["newItemName"])

    def test_no_energy_when_save_fails_or_active_cell_is_withdrawn(self):
        self.cell(self.pos, DISCHARGER)
        self.record(self.pos, dict(newItemName=FULL, count=1))
        self.world.allow_save = False
        self.tick(self.pos)
        self.assertEqual(0, self.events._automation.grid.net.power[0, self.pos])
        self.world.allow_save = True
        self.tick(self.pos)
        self.logistics.withdraw("player", 0, self.pos, self.logistics.inventory.get(0, self.pos))
        self.assertEqual(1, len(self.contents(self.pos)))
        self.assertFalse(self.world.player_inventory)

    def test_break_during_discharge_only_returns_empty_capacitor(self):
        self.cell(self.pos, DISCHARGER)
        self.record(self.pos, dict(newItemName=FULL, count=1))
        self.tick(self.pos)
        self.bind()
        self.tick(self.pos)
        self.assertEqual(64, self.events._automation.grid.net.power[0, self.pos])
        self.world.SetBlockNew(self.pos, {"name": "minecraft:air"}, 0, 0)
        self.logistics.advance(30)
        self.assertEqual([EMPTY], [row.item["newItemName"] for row in self.world.drops.values()])

    def test_pole_only_top_transmits_and_breaking_middle_removes_rest(self):
        self.cell(self.pos, POLES[0])
        self.tick(self.pos)
        top = (0, 65, 0)
        self.tick(top)
        grid = self.events._automation.grid.net
        grid.register((0, (-8, 65, 0)), 0, 10)
        edge, outside = (0, (8, 65, 0)), (0, (9, 65, 0))
        grid.register(edge, 0, -1)
        grid.register(outside, 0, -1)
        self.assertTrue(grid.working(edge))
        self.assertFalse(grid.working(outside))
        self.world.SetBlockNew((0, 64, 0), {"name": "minecraft:air"}, 0, 0)
        self.assertFalse(grid.working(edge))
        self.assertEqual(["minecraft:air"] * 3, [self.world.cells[0, (0, h, 0)] for h in range(63, 66)])

    def test_crystal_pressure_halves_and_duplicate_impact_is_ignored(self):
        self.cell(self.pos, CRYSTAL)
        self.cell((0, 62, 0), CRYSTAL)
        collector = (1, 63, 0)
        self.cell(collector, CHARGE)
        self.tick(collector)
        for _ in range(2):
            self.events._automation.impact(0, self.pos, CRYSTAL, 3)
        self.assertEqual(12, self.world.block_data[0, collector]["charge"])
        self.tick(collector, 9)
        self.assertEqual(1, self.events._automation.grid.net.power[0, collector])
