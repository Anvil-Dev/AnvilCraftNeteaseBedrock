# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""验证配方链、按堆叠折算的板条箱和跨格信号。"""

import unittest
from fixtures.logistics import LogisticsFixture
from anvilcraft_scripts.common.industry import CRATE, WIRE
from anvilcraft_scripts.common.drop_recipes import CRUSH, Drop, match_drops, products


class MaterialTests(LogisticsFixture, unittest.TestCase):
    def test_log_makes_fibre_and_resin(self):
        batch = match_drops(CRUSH, [Drop(0, self.pos, self.item("oak_log", 3))])
        self.assertEqual({"anvilcraft:wood_fiber": 3, "anvilcraft:resin": 3},
                         {item["newItemName"]: item["count"] for item in products(batch)})

    def test_sword_consumes_one_full_stack_of_crate_capacity(self):
        self.cell(self.pos, CRATE)
        self.record(self.pos, *([self.item("stone", 64)] * 31))
        menu = self.events._menu
        self.world.carried = self.item("iron_sword", 1)
        menu.open("player", 0, self.pos, CRATE)
        menu.choose(dict(playerId="player", token=self.world.messages[-1][2]["token"], index=0))
        self.assertFalse(self.world.carried)
        self.world.carried = self.item("coal", 1)
        menu.open("player", 0, self.pos, CRATE)
        menu.choose(dict(playerId="player", token=self.world.messages[-1][2]["token"], index=0))
        self.assertEqual(self.item("coal", 1), self.world.carried)
        self.assertEqual(32, len(self.contents(self.pos)))

    def test_idle_crate_refreshes_before_accepting_another_withdrawal(self):
        self.cell(self.pos, CRATE)
        self.record(self.pos, self.item("emerald", 11))
        menu = self.events._menu
        menu.open("player", 0, self.pos, CRATE)
        stale = dict(playerId="player", token=self.world.messages[-1][2]["token"], index=1)
        self.world.GetPlayerList = lambda: ["player"]
        self.events._tick = 1199
        self.events._advance()
        self.record(self.pos, self.item("diamond", 5))
        menu.choose(stale)
        fresh = self.world.messages[-1][2]
        self.assertNotEqual(stale["token"], fresh["token"])
        self.assertIn("diamond", fresh["labels"][1])
        menu.choose(stale)
        self.assertEqual([self.item("diamond", 5)], self.contents(self.pos))
        menu.choose(dict(stale, token=fresh["token"]))
        self.assertFalse(self.contents(self.pos))

    def test_changed_hand_invalidates_selection_and_consumes_token(self):
        self.cell(self.pos, CRATE)
        menu = self.events._menu
        self.world.carried = self.item("iron_sword", 1)
        menu.open("player", 0, self.pos, CRATE)
        stale = dict(playerId="player", token=self.world.messages[-1][2]["token"], index=0)
        self.world.carried = self.item("diamond", 20)
        menu.choose(stale)
        self.assertFalse(self.contents(self.pos))
        self.world.carried = self.item("iron_sword", 1)
        menu.choose(stale)
        self.assertFalse(self.contents(self.pos))
        self.world.carried = self.item("diamond", 20)
        menu.choose(dict(playerId="player", token=self.world.messages[-1][2]["token"], index=0))
        self.assertEqual([self.item("diamond", 20)], self.contents(self.pos))
        self.assertFalse(self.world.carried)

    def test_disabled_wall_port_disconnects_in_both_update_orders(self):
        wall = (1, 62, 0)
        self.cell(self.pos, WIRE)
        self.cell(wall, WIRE, aux=4)
        self.cell((0, 62, 0), "minecraft:stone")
        self.cell((-1, 63, 0), "minecraft:redstone_block")
        self.world.power.add((0, (-1, 63, 0)))
        data = self.world.GetBlockEntityData(0, wall)
        self.tick(self.pos)
        self.assertEqual(15, data["power"])
        data["disabled"] = 2
        for first, second in ((self.pos, wall), (wall, self.pos)):
            self.tick(first)
            self.events._automation.wires.tick(0, second)
            self.assertEqual(0, data["power"])

    def test_no_attenuation_and_removed_input(self):
        for x in range(17):
            self.cell((x, 63, 0), WIRE)
            self.cell((x, 62, 0), "minecraft:stone")
        self.cell((-1, 63, 0), "minecraft:redstone_block")
        self.world.power.add((0, (-1, 63, 0)))
        self.tick(self.pos)
        self.assertEqual(15, self.world.block_data[0, (16, 63, 0)]["power"])
        self.world.power.clear()
        self.tick(self.pos)
        self.assertEqual(0, self.world.block_data[0, (16, 63, 0)]["power"])
