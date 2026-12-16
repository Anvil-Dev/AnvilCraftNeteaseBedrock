# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""回放溢流口连接、均分、铁砧落地和库存恢复。"""

import unittest

from test_magnet_logistics import LogisticsFixture
from anvilcraft_scripts.common.logistics import (
    CHUTE, DIRECTIONS, MAGNETIC_CHUTE, OVERFLOW, SIMPLE_CHUTE, SIMPLE_MAGNETIC, SPLITTER,
)
from anvilcraft_scripts.server.hammer import HAMMER


class DistributionTests(LogisticsFixture, unittest.TestCase):
    def machine(self, name, count=0, facing=5):
        self.cell(self.pos, name, aux=facing)
        if count:
            self.record(self.pos, self.item("stone", count))

    def click(self, name, face):
        self.stations.tick += 12
        self.events._tick = self.stations.tick
        args = dict(blockName=name, dimensionId=0, x=0, y=63, z=0, face=face, playerId="player")
        self.world.callbacks["ServerBlockUseEvent"](args)
        self.events._hammer.advance(self.stations.tick + 6)
        return args.get("cancel")

    def ports(self, *faces):
        self.world.carried = dict(newItemName=HAMMER, count=1)
        for face in faces:
            self.click(OVERFLOW, face)
        self.world.carried = None

    def test_placement_uses_look_and_opposing_pipes_only_reject_overflow(self):
        for face, vector in enumerate(DIRECTIONS):
            self.world.look = vector
            for sneak in (False, True):
                self.world.sneaking = sneak
                for block in (OVERFLOW, SPLITTER):
                    self.assertEqual(face ^ int(sneak), self.placing(block, 2)["auxData"])
        self.cell((-1, 63, 0), MAGNETIC_CHUTE, aux=5)
        self.cell((1, 63, 0), OVERFLOW, aux=4)
        self.assertTrue(self.placing(OVERFLOW, 2)["cancel"])
        self.assertFalse(self.placing(SPLITTER, 2)["cancel"])

    def test_ports_reject_conflict_restore_and_follow_main_rotation(self):
        self.machine(OVERFLOW, 7)
        north, south = (0, 63, -1), (0, 63, 1)
        self.cell(north, CHUTE, aux=4)
        self.cell(south, MAGNETIC_CHUTE, aux=2)
        self.ports(2, 3, 4, 5)
        self.assertEqual([2], self.logistics._forms.ports(0, self.pos, 5))
        self.assertEqual(SIMPLE_CHUTE, self.logistics._forms.update(0, north))
        self.cell(south, MAGNETIC_CHUTE, aux=5)
        self.ports(3)
        self.assertEqual(SIMPLE_MAGNETIC, self.logistics._forms.update(0, south))
        self.bind()
        self.events._magnets.request_visual(dict(dimensionId=0, playerId="player", pos=list(self.pos)))
        self.assertEqual(12, self.world.messages[-1][2]["ports"])
        self.logistics.turn(0, self.pos, 2)
        self.logistics.turn(0, self.pos, 5)
        self.assertEqual([], self.logistics._forms.ports(0, self.pos, 5))
        self.assertEqual(7, self.contents(self.pos)[0]["count"])

    def test_main_first_and_powered_overflow_reallocates_blocked_share(self):
        self.machine(OVERFLOW, 11)
        self.ports(0, 1, 2)
        self.box((1, 63, 0))
        self.tick(self.pos)
        self.assertEqual(11, self.world.containers[0, (1, 63, 0)][0]["count"])
        self.world.power.add((0, self.pos))
        self.cell((0, 62, 0), "minecraft:stone")
        self.box((-1, 63, 0), [self.item("coal", 9)])
        self.tick(self.pos, 8)
        self.assertEqual(9, self.contents(self.pos)[0]["count"])
        self.tick(self.pos, 8)
        self.assertEqual([], self.contents(self.pos))
        self.assertEqual([4, 5], sorted(row.item["count"] for row in self.world.drops.values()))
        self.assertEqual({(0, 0, 0)}, set(self.world.motions.values()))

    def test_split_mixed_inventory_keeps_remainder_and_stops_at_gap(self):
        self.machine(SPLITTER)
        self.record(self.pos, self.item("coal", 2), self.item("stone", 9, extraId="custom"))
        for x in (1, 2, 4):
            self.box((x, 63, 0))
        self.tick(self.pos)
        self.assertEqual([2, 3], [s["count"] for s in self.world.containers[0, (1, 63, 0)] if s])
        self.assertEqual(5, self.world.containers[0, (2, 63, 0)][0]["count"])
        self.assertFalse(any(self.world.containers[0, (4, 63, 0)]))
        self.assertEqual([self.item("stone", 1, extraId="custom")], self.contents(self.pos))

    def test_full_target_and_no_anvil_bypass_when_front_is_container(self):
        self.machine(SPLITTER, 13)
        self.box((1, 63, 0), [self.item("coal", 64)])
        self.box((2, 63, 0))
        self.tick(self.pos)
        self.logistics.split_space(0, self.pos, 2)
        self.assertFalse(self.world.drops)
        self.assertEqual(7, self.contents(self.pos)[0]["count"])
        self.assertEqual(6, self.world.containers[0, (2, 63, 0)][0]["count"])

    def test_fall_uses_original_share_count_and_skips_blocked_cells(self):
        self.machine(SPLITTER, 14)
        for x in range(1, 17):
            if x not in (2, 9):
                self.cell((x, 63, 0), "minecraft:stone")
        self.events._falls.start(0, "7", "minecraft:anvil", (0, 67, 0), 1)
        for _ in range(2):
            self.events._settle(0, 7, "minecraft:anvil", (0, 64, 0), "gravity")
        self.assertEqual([2.5, 9.5], sorted(drop.pos[0] for drop in self.world.drops.values()))
        self.assertEqual([3, 3], [drop.item["count"] for drop in self.world.drops.values()])
        self.assertEqual(8, self.contents(self.pos)[0]["count"])

    def test_unknown_container_boundary_waits_for_chunk(self):
        self.machine(SPLITTER, 8)
        for x in (1, 2):
            self.box((x, 63, 0))
        self.world.unloaded.add((0, (2, 63, 0)))
        self.tick(self.pos)
        self.assertEqual(8, self.contents(self.pos)[0]["count"])
        self.world.unloaded.clear()
        self.tick(self.pos, 8)
        self.assertEqual([4, 4], [self.world.containers[0, (x, 63, 0)][0]["count"] for x in (1, 2)])

    def test_failed_backpack_and_spawn_recovered_once_after_restart(self):
        self.machine(SPLITTER, 5)
        self.world.refuse_hand = True
        self.world.refuse.add("minecraft:stone")
        self.click(SPLITTER, 2)
        self.assertFalse(self.world.drops)
        self.world.refuse.clear()
        for _ in range(2):
            self.bind()
            self.events._drop_work.tick(30)
        self.assertEqual([1], [drop.item["count"] for drop in self.world.drops.values()])
        self.assertEqual(4, self.contents(self.pos)[0]["count"])

    def test_withdraw_one_or_stack_and_full_backpack(self):
        self.machine(SPLITTER, 8)
        self.world.carried = self.item("coal", 1)
        self.assertFalse(self.click(SPLITTER, 2))
        self.world.carried = None
        self.click(SPLITTER, 2)
        self.assertEqual(1, self.world.player_inventory[-1]["count"])
        self.world.sneaking = True
        self.world.refuse_hand = True
        self.click(SPLITTER, 2)
        self.assertEqual([7], [drop.item["count"] for drop in self.world.drops.values()])
        self.assertFalse(self.contents(self.pos))
