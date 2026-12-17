# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""铁砧锤敲击、附件还原、拆除与轮盘授权回放。"""

import unittest

from fixtures.devices import Factory
from fixtures.world import LOG
from anvilcraft_scripts.server.impact_events import ImpactEvents
from anvilcraft_scripts.common.drop_recipes import STAMP, CRUSH
from anvilcraft_scripts.common.logistics import CHUTE, MAGNETIC_CHUTE, SPLITTER
from anvilcraft_scripts.server.hammer import HAMMER


class HammerTests(unittest.TestCase):
    def setUp(self):
        self.w = Factory()
        self.e = ImpactEvents(self.w, LOG)
        self.e.listen(self.w)
        self.pos = (0, 63, 0)
        self.w.carried = dict(newItemName=HAMMER, count=1)
        self.e._stations.tick = 10

    def click(self, name, face=2):
        self.e._hammer.use(dict(playerId="player", blockName=name, x=0, y=63, z=0, dimensionId=0, face=face))

    def test_short_rotation_and_long_press_choose_only_once(self):
        w = self.w
        w.cells[0, self.pos] = MAGNETIC_CHUTE
        self.click(MAGNETIC_CHUTE)
        self.e._hammer.advance(16)
        self.assertEqual(2, w.aux[0, self.pos])
        for tick in range(20, 31):
            self.e._stations.tick = tick
            self.click(MAGNETIC_CHUTE)
            self.e._hammer.advance(tick)
        event = dict(w.messages[-1][2], playerId="player", face=1)
        self.e._hammer.choose(event)
        self.e._hammer.choose(dict(event, face=5))
        self.assertEqual(1, w.aux[0, self.pos])

    def test_changed_target_refuses_delayed_rotation(self):
        self.w.cells[0, self.pos] = CHUTE
        self.w.aux[0, self.pos] = 2
        self.click(CHUTE)
        self.w.cells[0, self.pos] = MAGNETIC_CHUTE
        self.e._hammer.advance(20)
        self.assertEqual(2, self.w.aux[0, self.pos])

    def test_reset_preserves_contents_and_dismantling_returns_each_stack_once(self):
        w = self.w
        w.cells[0, self.pos] = CRUSH
        self.e._stations.inventory.write(0, self.pos, {"items": [dict(newItemName="minecraft:stone", count=4)]})
        self.click(CRUSH)
        self.assertEqual(STAMP, w.cells[0, self.pos])
        self.assertEqual(4, self.e._stations.inventory.get(0, self.pos)["items"][0]["count"])
        w.sneaking = True
        self.e._stations.tick += 10
        self.click(STAMP)
        self.assertEqual("minecraft:air", w.cells[0, self.pos])
        self.assertItemsEqual([STAMP, "minecraft:grindstone", "minecraft:stone"],
                              [drop.item["newItemName"] for drop in w.drops.values()])
        self.assertEqual(HAMMER, w.carried["newItemName"])

    def test_rejected_change_returns_nothing(self):
        self.w.cells[0, self.pos] = CRUSH
        self.w.SetBlockNew = lambda *args: False
        self.click(CRUSH)
        self.e._hammer.advance(30)
        self.assertFalse(self.w.drops)
        self.assertFalse(self.e._hammer._returns.get(0, self.pos).get("before"))

    def test_failed_attachment_spawn_survives_reload_once(self):
        w = self.w
        w.cells[0, self.pos] = CRUSH
        spawn = w.CreateEngineItemEntity
        w.CreateEngineItemEntity = lambda *args: None
        self.click(CRUSH)
        self.assertEqual(STAMP, w.cells[0, self.pos])
        w.CreateEngineItemEntity = spawn
        for _ in range(2):
            events = ImpactEvents(w, LOG)
            events.listen(w)
            events._hammer.advance(30)
        self.assertEqual(["minecraft:grindstone"], [drop.item["newItemName"] for drop in w.drops.values()])

    def test_splitter_uses_players_fall_distance_on_hammer_hit(self):
        w = self.w
        w.cells[0, self.pos] = SPLITTER
        w.aux[0, self.pos] = 5
        w.CreateEntityDefinitions = lambda player: w
        w.GetEntityFallDistance = lambda: 2.75
        self.e._stations.inventory.write(0, self.pos, dict(logistics=True, items=[
            dict(newItemName="minecraft:stone", count=10)]))
        w.callbacks["StartDestroyBlockServerEvent"](dict(playerId="player", dimensionId=0,
            pos=self.pos, blockName=SPLITTER))
        self.assertEqual([3, 3, 3], [row.item["count"] for row in w.drops.values()])
        self.assertEqual(1, self.e._stations.inventory.get(0, self.pos)["items"][0]["count"])

    def test_hit_and_destroy_callbacks_only_charge_once(self):
        self.w.cells[0, self.pos] = "minecraft:cobblestone"
        self.w.callbacks["StartDestroyBlockServerEvent"](dict(playerId="player", dimensionId=0,
            pos=self.pos, blockName="minecraft:cobblestone"))
        self.w.callbacks["ServerPlayerTryDestroyBlockEvent"](dict(playerId="player", dimensionId=0,
            x=0, y=63, z=0, fullName="minecraft:gravel"))
        self.assertEqual("minecraft:gravel", self.w.cells[0, self.pos])
        self.assertEqual(254, self.w.durability)
