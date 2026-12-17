# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""验证脉冲相位、物品阈值、比较轴和输出方向。"""

import unittest
from fixtures.devices import EntityData
from fixtures.logistics import LogisticsFixture, item
from anvilcraft_scripts.common.industry import COMPARE, DETECTOR, PULSE
from anvilcraft_scripts.common.signals import pulse, detector


class SignalRuleTests(unittest.TestCase):
    def test_edge_and_loop_stop(self):
        data = EntityData()
        self.assertEqual([0, 0, 15, 15, 0, 0], [pulse(data, {}, True) for _ in range(6)])
        loop = dict(mode=2, delay=1, duration=2)
        self.assertEqual([0, 15, 0, 0, 15], [pulse(data, loop, bit) for bit in (0, 0, 1, 0, 0)])

    def test_zero_phases_keep_both_edges_observable(self):
        for config in (dict(mode=2, delay=0, duration=2), dict(mode=2, delay=1, duration=0)):
            data = EntityData()
            self.assertEqual({0, 15}, {pulse(data, config, False) for _ in range(6)})

    def test_detector_any_all_and_inverted_strength(self):
        config = dict(samples=[item("coal", 2), item("stick", 1)])
        stacks = [item("coal", 64)]
        self.assertEqual(7, detector(stacks, config))
        config["all"] = True
        self.assertEqual(0, detector(stacks, config))
        config["output"] = 2
        self.assertEqual(15, detector(stacks, config))


class SignalTests(LogisticsFixture, unittest.TestCase):
    def test_container_detection_and_directional_output(self):
        self.cell(self.pos, DETECTOR, aux=5)
        self.box((1, 63, 0), [self.item("stone", 64)])
        self.tick(self.pos)
        wires = self.events._automation.wires
        self.assertEqual([15, 0], [wires.signal(0, self.pos, side) for side in (4, 5)])

    def test_precise_comparison_distinguishes_same_block_different_state(self):
        self.cell(self.pos, COMPARE, aux=2)
        self.cell((1, 63, 0), "minecraft:wool", aux=3)
        self.cell((-1, 63, 0), "minecraft:wool", aux=4)
        self.tick(self.pos, 2)
        data = self.world.block_data[0, self.pos]
        self.assertEqual(15, data["power"])
        self.events._menu.open("player", 0, self.pos, COMPARE)
        self.events._menu.choose(dict(playerId="player", token=self.world.messages[-1][2]["token"], index=0))
        self.tick(self.pos, 2)
        self.assertEqual(0, data["power"])
