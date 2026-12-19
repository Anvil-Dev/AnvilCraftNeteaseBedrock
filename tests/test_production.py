# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""回放收集争用、批量配方选择、整批预检和中断恢复。"""

import unittest
from fixtures.logistics import LogisticsFixture, item
from fixtures.world import GroundItem
from anvilcraft_scripts.common.industry import COLLECTOR, CRAFTER, CUTTER, POWER
from anvilcraft_scripts.common.batch import recipe_plan


class RecipePlanTests(unittest.TestCase):
    def test_overlapping_ingredient_groups_reassign_early_choices(self):
        a, b, c = "minecraft:oak_log", "minecraft:birch_log", "minecraft:spruce_log"
        raw = {"ingredients": [{"item": names} for names in ([a, b], [a, c], [a, c])],
               "result": {"item": "minecraft:stick"}}
        stacks = [dict(newItemName=n, count=1) for n in (a, b, c)]
        self.assertEqual([1, 1, 1], recipe_plan(raw, stacks, None)[0])

    def test_shaped_template_requires_the_right_positions(self):
        raw = dict(pattern=["A ", " B"], key={"A": {"item": "minecraft:coal"}, "B": {"item": "minecraft:stick"}},
                   result={"item": "minecraft:torch", "count": 4})
        stacks = [item("coal", 5), item("stick", 7)]
        template = [None] * 9
        template[1], template[3] = stacks
        self.assertEqual([5, 5], recipe_plan(raw, stacks, None, layout=template)[0])
        template[4], template[3] = template[3], None
        self.assertIsNone(recipe_plan(raw, stacks, None, layout=template))


class ProductionTests(LogisticsFixture, unittest.TestCase):
    def setUp(self):
        super(ProductionTests, self).setUp()
        self.world.CreateRecipe = lambda level: self.world
        self.world.GetRecipesByInput = lambda *args: self.recipes
        self.recipes = [{"ingredients": [{"item": "minecraft:stone"}],
                         "result": {"item": "minecraft:stone_slab", "count": 2}}]
        self.source, self.dest = (-1, 63, 0), (1, 63, 0)
        self.cell(self.source, POWER)
        self.tick(self.source)
        self.cell(self.pos, CUTTER, aux=5)
        self.record(self.pos, self.item("stone", 35))
        self.world.power.add((0, self.pos))

    def test_simple_chute_rejects_two_stack_result_before_crafting(self):
        self.cell(self.dest, "anvilcraft:simple_chute", aux=5)
        self.stations.inventory.write(0, self.dest, dict(logistics=True, items=[], simple_first=False))
        self.tick(self.pos)
        self.assertFalse(self.contents(self.dest))
        self.assertEqual(35, self.contents(self.pos)[0]["count"])

    def test_capacity_is_checked_for_whole_batch_before_debit(self):
        self.box(self.dest, [None])
        self.tick(self.pos)
        self.assertEqual(35, self.contents(self.pos)[0]["count"])
        self.world.power.clear()
        self.tick(self.pos)
        self.box(self.dest, [None, None])
        self.world.power.add((0, self.pos))
        self.tick(self.pos, 10)
        self.assertFalse(self.contents(self.pos))
        self.assertEqual([64, 6], [s["count"] for s in self.world.containers[0, self.dest]])

    def test_unreadable_chest_does_not_consume_inputs(self):
        self.cell(self.dest, "minecraft:chest")
        self.tick(self.pos)
        self.assertEqual([self.item("stone", 35)], self.contents(self.pos))

    def test_rejected_output_reloads_without_recrafting(self):
        self.box(self.dest)
        self.world.refuse_container = True
        self.tick(self.pos)
        self.assertTrue(self.logistics.inventory.get(0, self.pos).get("dispatch"))
        self.bind()
        self.world.refuse_container = False
        self.tick(self.source)
        self.tick(self.pos, 3)
        self.assertEqual(70, sum(s["count"] for s in self.world.containers[0, self.dest] if s))
        self.assertFalse(self.contents(self.pos))

    def test_batch_uses_repeated_ingredients_and_keeps_leftover(self):
        self.cell(self.pos, CRAFTER, aux=5)
        self.recipes = [dict(pattern=["AA", "AA"], key={"A": {"item": ["minecraft:stone", "minecraft:granite"]}},
                             result={"item": "minecraft:stonebrick", "count": 4})]
        self.tick(self.pos)
        self.assertEqual(3, self.contents(self.pos)[0]["count"])
        self.assertEqual([32], [row.item["count"] for row in self.world.drops.values()])

    def test_immediate_collection_pauses_on_redstone_and_resumes_for_new_drops(self):
        self.cell(self.pos, COLLECTOR)
        self.record(self.pos, config={"interval": 0})
        self.tick(self.pos)
        machine = self.events._automation.production
        coal = GroundItem("minecraft:coal", 4, (0.5, 63.5, 1.0), 0)
        self.world.drops["coal"] = coal
        machine.spawned.add((0, (0, 63, 1), "coal"))
        machine.spawned_items()
        self.assertFalse(self.contents(self.pos))
        self.world.power.clear()
        stick = GroundItem("minecraft:stick", 2, (0.5, 63.5, 1.0), 0)
        self.world.drops["stick"] = stick
        machine.spawned.add((0, (0, 63, 1), "stick"))
        machine.spawned_items()
        self.assertEqual([stick.item], self.contents(self.pos))
        self.assertEqual({"coal": coal}, self.world.drops)

    def test_competing_collectors_capture_only_once_and_preserve_metadata(self):
        self.world.power.clear()
        near = (0, 63, 1)
        self.cell(self.pos, COLLECTOR)
        self.record(self.pos)
        self.cell(near, COLLECTOR)
        row = GroundItem("minecraft:coal", 4, (0.5, 63.5, 1.0), 0)
        row.item["extraId"] = "kept"
        self.world.drops["ground"] = row
        self.tick(self.pos)
        self.tick(near)
        self.assertFalse(self.world.drops)
        self.assertEqual([row.item], self.contents(self.pos) + self.contents(near))
