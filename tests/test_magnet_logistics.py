# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""回放磁铁循环、跨容器物流与中断恢复，核对数量和附加数据。"""

import copy
import unittest

from fixtures.logistics import LogisticsFixture
from fixtures.world import GroundItem
from anvilcraft_scripts.common.drop_recipes import CRUSH, STAMP
from anvilcraft_scripts.common.logistics import (
    CHUTE, CHUTE_DOWN, DIRECTIONS, MAGNETIC_CHUTE, offset,
)
from anvilcraft_scripts.common.magnets import HELD, MAGNETS, REQUEST_EVENT, STATE_EVENT


class MechanismTests(LogisticsFixture, unittest.TestCase):
    def test_chute_placement_matches_clicked_face_and_sneaking_including_downward(self):
        for sneaking in (False, True):
            self.world.sneaking = sneaking
            for face in range(6):
                event = self.placing(CHUTE, face)
                expected = face if sneaking else face ^ 1
                self.assertEqual(0 if expected < 2 else expected, event["auxData"])
                self.assertFalse(event["cancel"])

    def test_magnetic_placement_supports_six_look_directions_and_extends_existing_output(self):
        vectors = ((0, -1, 0), (0, 1, 0), (0, 0, -1), (0, 0, 1), (-1, 0, 0), (1, 0, 0))
        for sneaking in (False, True):
            self.world.sneaking = sneaking
            for direction, vector in enumerate(vectors):
                self.world.look = vector
                self.assertEqual(direction ^ int(sneaking), self.placing(MAGNETIC_CHUTE, 1)["auxData"])
        self.cell((-1, 63, 0), MAGNETIC_CHUTE)
        self.world.cell_states[0, (-1, 63, 0)] = {"facing_direction": 5}
        self.world.look, self.world.sneaking = (0, 0, -1), False
        self.assertEqual(5, self.placing(MAGNETIC_CHUTE, 5)["auxData"])

    def test_incoming_chute_reverses_new_output_and_opposing_sandwich_cancels_placement(self):
        self.cell((-1, 63, 0), CHUTE)
        self.world.cell_states[0, (-1, 63, 0)] = {"facing_direction": 5}
        self.assertEqual(5, self.placing(CHUTE, 5)["auxData"])
        self.cell((1, 63, 0), MAGNETIC_CHUTE)
        self.world.cell_states[0, (1, 63, 0)] = {"facing_direction": 4}
        self.assertTrue(self.placing(CHUTE, 5)["cancel"])
        self.world.look = (-1, 0, 0)
        self.assertTrue(self.placing(MAGNETIC_CHUTE, 5)["cancel"])

    def test_items_inside_both_chute_bodies_are_collected_and_old_upward_chute_is_corrected(self):
        for name in (CHUTE, MAGNETIC_CHUTE):
            self.cell(self.pos, name)
            self.world.cell_states[0, self.pos] = {"facing_direction": 1}
            self.world.drops.clear()
            self.stations.inventory.write(0, self.pos, None)
            drop = GroundItem("minecraft:diamond", 7, (0.5, 63.625, 0.5), 0, extraId="ground")
            entity = "input_" + name
            self.world.drops[entity] = drop
            self.tick(self.pos, 8)
            self.assertNotIn(entity, self.world.drops)
            self.assertEqual("ground", self.contents(self.pos)[0]["extraId"])
            if name == CHUTE:
                self.assertEqual(0, self.world.GetBlockStates(self.pos, 0)["facing_direction"])

    def test_chute_item_use_allows_chain_placement_without_consuming_it_as_inventory(self):
        self.cell(self.pos, CHUTE)
        self.world.carried = dict(newItemName=CHUTE, newAuxValue=0, count=4)
        for sneaking in (False, True):
            self.world.sneaking = sneaking
            self.stations.tick += 10
            event = dict(blockName=CHUTE, playerId="player", dimensionId=0, x=0, y=63, z=0, face=5)
            self.world.callbacks["ServerBlockUseEvent"](event)
            self.assertFalse(event.get("cancel", False))
            self.assertEqual([], self.contents(self.pos))
            self.assertEqual(4, self.world.carried["count"])

    def test_chute_does_not_pull_from_a_neighbour_whose_output_points_away(self):
        self.cell(self.pos, CHUTE)
        above = (0, 64, 0)
        self.cell(above, CHUTE)
        self.world.cell_states[0, above] = {"facing_direction": 5}
        self.record(above, self.item("diamond", 7))
        self.tick(self.pos)
        self.assertEqual([], self.contents(self.pos))
        self.assertEqual(7, self.contents(above)[0]["count"])

    def test_normal_top_placement_collects_ground_item_and_outputs_downward(self):
        event = self.placing(CHUTE, 1)
        self.cell(self.pos, CHUTE)
        self.world.SetBlockStates(self.pos, {"facing_direction": event["auxData"]}, 0)
        below = (0, 62, 0)
        self.box(below)
        self.world.drops["input"] = GroundItem("minecraft:diamond", 7, (0.5, 64, 0.5), 0)
        self.tick(self.pos)
        self.assertNotIn("input", self.world.drops)
        self.tick(self.pos, 8)
        self.assertEqual([], self.contents(self.pos))
        self.assertEqual(7, self.world.containers[0, below][0]["count"])

    def test_magnetic_six_faces_collect_opposite_ground_items_and_deliver_to_container(self):
        for facing, direction in enumerate(DIRECTIONS):
            self.world.cells.clear()
            self.world.containers.clear()
            self.world.drops.clear()
            self.world.look = direction
            event = self.placing(MAGNETIC_CHUTE, 1)
            self.cell(self.pos, MAGNETIC_CHUTE)
            self.world.SetBlockStates(self.pos, {"facing_direction": event["auxData"]}, 0)
            self.box(offset(self.pos, direction))
            source = offset(self.pos, DIRECTIONS[facing ^ 1])
            entity = "input_%d" % facing
            self.world.drops[entity] = GroundItem("minecraft:iron_sword", 1,
                tuple(value + 0.5 for value in source), 0, extraId=entity, userData={"Damage": 91})
            self.tick(self.pos, 8)
            self.assertNotIn(entity, self.world.drops)
            self.tick(self.pos, 8)
            received = self.world.containers[0, offset(self.pos, direction)][0]
            self.assertEqual((entity, {"Damage": 91}), (received["extraId"], received["userData"]))
            self.assertEqual([], self.contents(self.pos))

    def test_body_collection_keeps_original_on_failed_save_and_returns_remainder(self):
        self.cell(self.pos, CHUTE)
        self.world.power.add((0, self.pos))
        self.world.drops["input"] = GroundItem("minecraft:diamond", 7, (0.5, 63.625, 0.5), 0)
        self.tick(self.pos)
        self.assertIn("input", self.world.drops)
        self.world.power.clear()
        self.world.allow_save = False
        self.world.refuse.add("minecraft:diamond")
        self.tick(self.pos, 8)
        self.bind()
        self.assertEqual([], self.contents(self.pos))
        self.assertEqual(7, self.world.drops["input"].item["count"])
        self.world.refuse.clear()
        self.world.allow_save = True
        self.record(self.pos, *([self.item("diamond", 64)] * 8 + [self.item("diamond", 63)]))
        self.box((0, 62, 0), [self.item("stone", 64)])
        self.tick(self.pos, 8)
        self.assertEqual(64 * 9, sum(row["count"] for row in self.contents(self.pos)))
        self.assertEqual(6, sum(row.item["count"] for row in self.dropped("diamond")))

    def test_body_collision_collects_between_idle_ticks_and_does_not_reset_cooldown_twice(self):
        self.cell(self.pos, CHUTE)
        self.tick(self.pos)
        self.world.drops["input"] = GroundItem("minecraft:diamond", 7, (0.5, 63.625, 0.5), 0)
        event = dict(blockName=self.world.cells[0, self.pos], blockX=0, blockY=63, blockZ=0,
                     entityId="input")
        self.world.callbacks["OnEntityInsideBlockServerEvent"](event)
        self.world.callbacks["OnEntityInsideBlockServerEvent"](event)
        self.assertEqual(7, self.contents(self.pos)[0]["count"])
        self.assertNotIn("input", self.world.drops)
        self.assertEqual([], self.dropped("diamond"))

    def test_container_use_places_chute_toward_chest_and_preserves_container_inventory(self):
        self.box(self.pos, [self.item("diamond", 51)])
        self.world.carried = dict(newItemName=CHUTE, newAuxValue=0, count=3)
        event = dict(blockName="minecraft:chest", playerId="player", dimensionId=0, x=0, y=63, z=0, face=5)
        self.world.callbacks["ServerBlockUseEvent"](event)
        self.assertTrue(event["cancel"])
        self.assertEqual(CHUTE, self.world.cells[0, (1, 63, 0)])
        self.assertEqual(4, self.world.aux[0, (1, 63, 0)])
        self.assertEqual(2, self.world.carried["count"])
        self.assertEqual(51, self.world.containers[0, self.pos][0]["count"])
        self.world.callbacks["ServerBlockUseEvent"](dict(event, cancel=False))
        self.assertEqual(2, self.world.carried["count"])

    def test_container_attachment_respects_collision_game_mode_and_failed_write_refunds(self):
        self.box(self.pos)
        event = dict(blockName="minecraft:chest", playerId="player", dimensionId=0, x=0, y=63, z=0, face=5)
        item = dict(newItemName=CHUTE, newAuxValue=0, count=3, extraId="refund")
        self.world.carried = copy.deepcopy(item)
        self.world.may_place = False
        self.world.callbacks["ServerBlockUseEvent"](event)
        self.assertNotIn((0, (1, 63, 0)), self.world.cells)
        self.assertEqual(item, self.world.carried)
        self.stations.tick += 10
        self.world.may_place = True
        self.world.refuse_cells.add((0, (1, 63, 0)))
        self.world.callbacks["ServerBlockUseEvent"](dict(event, cancel=False))
        refund = [row.item for row in self.world.drops.values() if row.item["newItemName"] == CHUTE]
        self.assertEqual([dict(item, count=1)], refund)
        self.assertEqual(2, self.world.carried["count"])
        self.stations.tick += 10
        self.world.refuse_cells.clear()
        self.world.game_type = 1
        self.world.callbacks["ServerBlockUseEvent"](dict(event, cancel=False))
        self.assertEqual(2, self.world.carried["count"])
        self.assertEqual(CHUTE, self.world.cells[0, (1, 63, 0)])

    def test_container_attachment_preserves_external_changes_during_hand_update(self):
        self.box(self.pos)
        target = (1, 63, 0)
        original = self.world.SpawnItemToPlayerCarried
        for replacement in ("minecraft:stone", CHUTE):
            self.cell(target, "minecraft:air")
            self.world.drops.clear()
            self.world.carried = dict(newItemName=CHUTE, newAuxValue=0, count=3, extraId="refund")
            def change_target(item, player):
                result = original(item, player)
                self.cell(target, replacement)
                return result
            self.world.SpawnItemToPlayerCarried = change_target
            self.stations.tick += 10
            self.world.callbacks["ServerBlockUseEvent"](dict(
                blockName="minecraft:chest", playerId="player", dimensionId=0, x=0, y=63, z=0, face=5))
            self.assertEqual(replacement, self.world.cells[0, target])
            refund = [row.item for row in self.world.drops.values() if row.item["newItemName"] == CHUTE]
            self.assertEqual([dict(newItemName=CHUTE, newAuxValue=0, count=1, extraId="refund")], refund)
            self.assertEqual(2, self.world.carried["count"])

    def test_both_magnets_sync_power_and_late_join_without_client_control_of_state(self):
        for name in MAGNETS:
            self.cell(self.magnet, name)
            self.world.power.add((0, self.magnet))
            self.tick(self.magnet)
            self.assertTrue(self.world.messages[-1][2]["lit"])
            event = dict(playerId="player", dimensionId=0, pos=list(self.magnet), lit=False)
            self.world.callbacks[REQUEST_EVENT](event)
            self.assertEqual(("player", STATE_EVENT), self.world.messages[-1][:2])
            self.assertTrue(self.world.messages[-1][2]["lit"])
            count = len(self.world.messages)
            self.world.player.dim = 1
            self.world.callbacks[REQUEST_EVENT](event)
            self.world.callbacks[REQUEST_EVENT](dict(event, dimensionId=None))
            self.assertEqual(count, len(self.world.messages))
            self.world.player.dim = 0
            self.world.power.clear()
            self.tick(self.magnet)
            self.assertTrue(self.world.messages[-1][2]["lit"])
            self.tick(self.magnet, 3)
            self.assertFalse(self.world.messages[-1][2]["lit"])

    def test_power_return_cancels_magnet_off_delay_and_keeps_anvil_released(self):
        self.cell(self.magnet, MAGNETS[0])
        self.world.power.add((0, self.magnet))
        self.tick(self.magnet)
        self.world.power.clear()
        self.cell((0, 64, 0), "minecraft:anvil")
        self.tick(self.magnet, 2)
        self.assertEqual("minecraft:anvil", self.world.cells[0, (0, 64, 0)])
        self.world.power.add((0, self.magnet))
        self.tick(self.magnet, 5)
        self.assertEqual("minecraft:anvil", self.world.cells[0, (0, 64, 0)])
        self.world.power.clear()
        self.tick(self.magnet, 4)
        self.assertEqual(HELD["minecraft:anvil"], self.world.cells[0, (0, 67, 0)])

    def test_removed_magnet_refunds_once_when_held_position_is_blocked(self):
        self.cell(self.magnet, MAGNETS[0])
        source, held = (0, 64, 0), (0, 67, 0)
        self.cell(source, "minecraft:chipped_anvil", aux=2)
        self.world.refuse_cells.add((0, held))
        self.tick(self.magnet)
        self.world.refuse_cells.clear()
        self.cell(held, "minecraft:stone")
        self.cell(self.magnet, "minecraft:air")
        self.bind()
        self.magnets.advance(30)
        self.bind()
        self.magnets.advance(60)
        self.assertEqual("minecraft:stone", self.world.cells[0, held])
        self.assertEqual([2], [d.item["newAuxValue"] for d in self.dropped("chipped_anvil")])
        self.assertNotIn("phase", self.magnets._data.get(0, self.magnet))

    def test_failed_held_placement_does_not_block_powered_appearance(self):
        self.cell(self.magnet, MAGNETS[0])
        self.cell((0, 64, 0), "minecraft:anvil")
        self.world.refuse_cells.add((0, (0, 67, 0)))
        self.tick(self.magnet)
        self.assertEqual("placing", self.magnets._data.get(0, self.magnet)["phase"])
        self.world.power.add((0, self.magnet))
        self.world.callbacks["BlockStrengthChangedServerEvent"](dict(
            blockName=MAGNETS[0], dimensionId=0, posX=0, posY=68, posZ=0, newStrength=15))
        self.assertTrue(self.world.messages[-1][2]["lit"])
        self.world.power.clear()
        self.tick(self.magnet, 4)
        self.assertFalse(self.world.messages[-1][2]["lit"])

    def test_magnet_lifts_holds_and_releases_original_damage_and_orientation(self):
        self.cell(self.magnet, MAGNETS[0])
        self.cell((0, 64, 0), "minecraft:chipped_anvil", aux=2)
        self.tick(self.magnet)
        held = (0, 67, 0)
        self.assertEqual("minecraft:air", self.world.cells[0, (0, 64, 0)])
        self.assertEqual(HELD["minecraft:chipped_anvil"], self.world.cells[0, held])
        self.bind()
        self.tick(self.magnet)
        self.assertEqual(HELD["minecraft:chipped_anvil"], self.world.cells[0, held])
        self.world.power.add((0, self.magnet))
        self.tick(self.magnet)
        self.assertEqual({"name": "minecraft:chipped_anvil", "aux": 2}, self.world.GetBlockNew(held, 0))
        self.assertNotIn("phase", self.magnets._data.get(0, self.magnet))

    def test_power_obstructions_unloaded_cells_and_failed_save_do_not_consume_anvils(self):
        self.cell(self.magnet, MAGNETS[0])
        source = (0, 64, 0)
        self.cell(source, "minecraft:anvil")
        self.cell((0, 66, 0), "minecraft:stone")
        self.tick(self.magnet)
        self.assertEqual("minecraft:anvil", self.world.cells[0, source])
        self.cell((0, 66, 0), "minecraft:air")
        self.world.power.add((0, self.magnet))
        self.tick(self.magnet)
        self.assertEqual("minecraft:anvil", self.world.cells[0, source])
        self.world.power.clear()
        self.world.unloaded.add((0, source))
        self.tick(self.magnet)
        self.assertEqual("minecraft:anvil", self.world.cells[0, source])
        self.world.unloaded.clear()
        self.world.allow_save = False
        self.tick(self.magnet)
        self.assertEqual("minecraft:anvil", self.world.cells[0, source])

    def test_interrupted_magnet_placement_recovers_and_breaking_magnet_releases(self):
        self.cell(self.magnet, MAGNETS[1])
        source, held = (0, 64, 0), (0, 67, 0)
        self.cell(source, "minecraft:damaged_anvil", aux=3)
        self.world.refuse_cells.add((0, held))
        self.tick(self.magnet)
        self.assertEqual("placing", self.magnets._data.get(0, self.magnet)["phase"])
        self.assertEqual("minecraft:air", self.world.cells[0, source])
        self.bind()
        self.world.refuse_cells.clear()
        self.tick(self.magnet)
        self.cell(self.magnet, "minecraft:air")
        self.magnets.advance(30)
        self.assertEqual("minecraft:damaged_anvil", self.world.cells[0, held])
        self.assertEqual(3, self.world.aux[0, held])

    def test_nested_magnet_events_cannot_claim_one_anvil_twice(self):
        self.cell(self.magnet, MAGNETS[0])
        other = (0, 66, 0)
        self.cell(other, MAGNETS[0])
        self.cell((0, 63, 0), "minecraft:anvil")
        original = self.world.SetExtraData
        fired = [False]
        def save(key, records, sync):
            if key == "anvilcraft:magnet_holds_v1" and not fired[0]:
                fired[0] = True
                self.magnets.step(0, other)
            return original(key, records, sync)
        self.world.SetExtraData = save
        self.magnets.step(0, other)
        self.magnets.step(0, self.magnet)
        self.assertEqual(1, sum(name in HELD.values() for name in self.world.cells.values()))

    def test_mined_source_during_prepare_does_not_create_a_second_anvil(self):
        self.cell(self.magnet, MAGNETS[0])
        source = (0, 64, 0)
        self.cell(source, "minecraft:anvil")
        original = self.world.SetExtraData
        fired = [False]
        def save(key, records, sync):
            if key == "anvilcraft:magnet_holds_v1" and not fired[0]:
                fired[0] = True
                self.cell(source, "minecraft:air")
                self.world.CreateEngineItemEntity(self.item("anvil", 1), 0, (0.5, 64, 0.5))
            return original(key, records, sync)
        self.world.SetExtraData = save
        self.tick(self.magnet)
        self.assertEqual(1, self.dropped("anvil")[0].item["count"])
        self.assertEqual(0, sum(name in HELD.values() for name in self.world.cells.values()))

    def test_replacement_at_consumed_source_is_preserved_and_new_obstruction_stops_recovery(self):
        self.cell(self.magnet, MAGNETS[0])
        source, target = (0, 64, 0), (0, 67, 0)
        self.cell(source, "minecraft:anvil")
        self.world.refuse_cells.add((0, target))
        self.tick(self.magnet)
        self.assertEqual("placing", self.magnets._data.get(0, self.magnet)["phase"])
        self.cell(source, "minecraft:anvil")
        self.cell((0, 66, 0), "minecraft:stone")
        self.world.refuse_cells.clear()
        self.bind()
        self.tick(self.magnet)
        self.assertEqual("minecraft:air", self.world.cells.get((0, target), "minecraft:air"))
        self.cell((0, 66, 0), "minecraft:air")
        self.tick(self.magnet)
        self.assertEqual("minecraft:anvil", self.world.cells[0, source])
        self.assertEqual(HELD["minecraft:anvil"], self.world.cells[0, target])

    def test_held_anvil_removed_during_release_prepare_is_refunded_once(self):
        self.cell(self.magnet, MAGNETS[0])
        self.cell((0, 64, 0), "minecraft:anvil")
        self.tick(self.magnet)
        original = self.world.SetExtraData
        fired = [False]
        def save(key, records, sync):
            if key == "anvilcraft:magnet_holds_v1" and not fired[0] and any(
                    row.get("phase") == "releasing" for row in records.values()):
                fired[0] = True
                self.cell((0, 67, 0), "minecraft:air")
                self.magnets.remove(dict(fullName=HELD["minecraft:anvil"], dimension=0, x=0, y=67, z=0))
            return original(key, records, sync)
        self.world.SetExtraData = save
        self.world.power.add((0, self.magnet))
        self.tick(self.magnet)
        self.tick(self.magnet)
        self.assertEqual(1, sum(drop.item["count"] for drop in self.dropped("anvil")))
        self.assertNotIn("phase", self.magnets._data.get(0, self.magnet))

    def test_lightning_rod_converts_only_nearby_iron_blocks_once(self):
        self.cell((0, 64, 0), "minecraft:lightning_rod")
        self.cell((0, 63, 0), "minecraft:iron_block")
        self.cell((2, 63, 0), "minecraft:iron_block")
        event = dict(id="lightning", engineTypeStr="minecraft:lightning_bolt", dimensionId=0,
                     posX=0.5, posY=65, posZ=0.5)
        self.world.callbacks["AddEntityServerEvent"](event)
        self.world.callbacks["AddEntityServerEvent"](event)
        self.assertEqual(MAGNETS[1], self.world.cells[0, (0, 63, 0)])
        self.assertEqual("minecraft:iron_block", self.world.cells[0, (2, 63, 0)])

    def test_chute_collects_items_then_inserts_into_chest_with_all_metadata(self):
        self.cell(self.pos, CHUTE)
        below = (0, 62, 0)
        self.box(below)
        data = self.item("iron_sword", 1, userData={"Damage": 75}, enchantData=[(9, 3)], extraId="kept")
        drop = GroundItem("minecraft:iron_sword", 1, (0.5, 64.2, 0.5), 0)
        drop.item = data
        self.world.drops["input"] = drop
        self.tick(self.pos)
        self.assertEqual(data, self.contents(self.pos)[0])
        self.tick(self.pos, 8)
        self.assertEqual([], self.contents(self.pos))
        self.assertEqual(data, self.world.containers[0, below][0])

    def test_full_output_and_redstone_pause_keep_input_then_resume(self):
        self.cell(self.pos, CHUTE)
        below, above = (0, 62, 0), (0, 64, 0)
        self.box(below, [self.item("iron_ingot", 64)])
        self.box(above, [self.item("iron_ingot", 8)])
        self.record(self.pos, self.item("iron_ingot", 12))
        self.world.power.add((0, self.pos))
        self.tick(self.pos)
        self.assertEqual(12, self.contents(self.pos)[0]["count"])
        self.world.power.clear()
        self.tick(self.pos, 8)
        self.assertEqual(20, self.contents(self.pos)[0]["count"])
        self.assertEqual(64, self.world.containers[0, below][0]["count"])
        self.world.containers[0, below][0] = None
        self.tick(self.pos, 8)
        self.assertEqual(20, self.world.containers[0, below][0]["count"])
        self.assertEqual([], self.contents(self.pos))

    def test_missing_page_retries_loading_previous_outbox_before_new_delivery(self):
        store = self.stations.inventory
        self.world.save[store.KEY] = {"pages": {"0": 0}, "outbox": [
            [0, list(self.pos), self.item("paper", 2)]]}
        self.assertRaises(ValueError, self.events._drop_work.tick, 30)
        self.world.save[store.KEY + "_0_0"] = {"0:0:63:0": {"items": [self.item("diamond", 7)]}}
        self.cell(self.pos, CHUTE_DOWN)
        self.tick(self.pos)
        self.events._drop_work.tick(60)
        self.assertEqual([7], [d.item["count"] for d in self.dropped("diamond")])
        self.assertEqual([2], [d.item["count"] for d in self.dropped("paper")])

    def test_legacy_inventory_migration_and_page_switch_failures_keep_both_ends(self):
        store = self.stations.inventory
        source, target = (0, 63, 0), (1, 63, 0)
        stack = self.item("diamond", 7, extraId="pages")
        records = {"0:%d:63:0" % i: {"items": []} for i in range(100)}
        records["0:0:63:0"]["items"] = [stack]
        records["outbox"] = [[0, list(target), self.item("paper", 2)]]
        self.world.save[store.KEY] = records
        updates = [(0, source, {"items": []}), (0, target, {"items": [stack]})]
        self.world.save_results = [True, False]
        self.assertFalse(store.change(updates))
        self.bind()
        self.assertEqual([stack], self.contents(source))
        self.assertTrue(self.stations.inventory.change(updates))
        for failures in ([True, False], [True, True, False]):
            self.world.save_results = list(failures)
            self.assertFalse(self.stations.inventory.change([(0, source, {"items": [stack]}),
                                                             (0, target, {"items": []})]))
            self.bind()
            self.assertEqual([], self.contents(source))
            self.assertEqual([stack], self.contents(target))
            self.assertEqual(records["outbox"], self.stations.inventory.outbox)
        self.assertTrue(self.stations.inventory.write(0, target, None))
        self.bind()
        self.assertFalse(self.contents(target))
        self.assertEqual(99, len(self.stations.inventory.scan(120)))

    def test_inventory_to_inventory_transfer_is_atomic_and_feeds_processing_table(self):
        self.cell(self.pos, MAGNETIC_CHUTE)
        target = (1, 63, 0)
        self.cell(target, STAMP)
        self.world.cell_states[0, self.pos] = {"facing_direction": 5}
        self.record(self.pos, self.item("sugar_cane", 5, extraId="transport"))
        self.world.allow_save = False
        self.tick(self.pos)
        self.assertEqual(5, self.contents(self.pos)[0]["count"])
        self.assertEqual([], self.contents(target))
        self.world.allow_save = True
        self.tick(self.pos, 8)
        self.assertEqual([], self.contents(self.pos))
        self.assertEqual("transport", self.contents(target)[0]["extraId"])
        self.stations.process(STAMP, 0, target)
        self.assertEqual(5, self.dropped("paper")[0].item["count"])

    def test_native_push_saved_receipt_completes_once_after_reload(self):
        self.cell(self.pos, CHUTE_DOWN)
        below = (0, 62, 0)
        self.box(below)
        self.record(self.pos, self.item("diamond", 7))
        self.world.save_results = [True, True, False]
        self.tick(self.pos)
        self.assertEqual(7, self.world.containers[0, below][0]["count"])
        self.assertIn("transfer", self.stations.inventory.get(0, self.pos))
        self.world.after_native_write = None
        self.world.allow_save = True
        self.bind()
        self.tick(self.pos)
        self.assertEqual(7, self.world.containers[0, below][0]["count"])
        self.assertNotIn("transfer", self.stations.inventory.get(0, self.pos))

    def test_native_pull_saved_receipt_completes_once_and_failed_write_keeps_source(self):
        self.cell(self.pos, CHUTE)
        above = (0, 64, 0)
        self.box(above, [self.item("gold_ingot", 11)])
        self.world.refuse_container = True
        self.tick(self.pos)
        self.assertEqual(11, self.world.containers[0, above][0]["count"])
        self.assertEqual([], self.contents(self.pos))
        self.world.refuse_container = False
        self.world.save_results = [True, True, False]
        self.tick(self.pos, 8)
        self.assertIsNone(self.world.containers[0, above][0])
        self.world.allow_save = True
        self.world.after_native_write = None
        self.bind()
        self.logistics.transfer.recover(0, self.pos)
        self.assertEqual(11, self.contents(self.pos)[0]["count"])
        self.logistics.transfer.recover(0, self.pos)
        self.assertEqual(11, self.contents(self.pos)[0]["count"])

    def test_unknown_transfer_never_refunds_after_player_takes_identical_snapshot(self):
        self.cell(self.pos, CHUTE)
        below = (0, 62, 0)
        self.box(below)
        self.record(self.pos, self.item("diamond", 7))
        self.world.after_native_write = lambda: setattr(self.world, "allow_save", False)
        self.tick(self.pos)
        self.assertEqual(7, self.world.containers[0, below][0]["count"])
        self.world.containers[0, below][0] = None
        self.world.after_native_write = None
        self.world.allow_save = True
        self.tick(self.pos, 8)
        self.assertIsNone(self.world.containers[0, below][0])
        self.assertEqual([], self.contents(self.pos))
        self.record(self.pos, self.item("diamond", 7))
        self.world.after_native_write = lambda: setattr(self.world, "allow_save", False)
        self.tick(self.pos, 8)
        self.world.containers[0, below][0] = None
        self.world.after_native_write = None
        self.world.allow_save = True
        self.bind()
        self.tick(self.pos)
        self.assertIsNone(self.world.containers[0, below][0])
        self.assertEqual([], self.contents(self.pos))
        self.assertIn("transfer", self.stations.inventory.get(0, self.pos))

    def test_refused_native_write_with_foreign_changes_keeps_an_unresolved_reservation(self):
        self.cell(self.pos, CHUTE)
        below = (0, 62, 0)
        self.box(below)
        self.record(self.pos, self.item("diamond", 7))
        def refuse(item, slot, pos, dim):
            self.world.containers[dim, pos][slot] = self.item("diamond", 7)
            return False
        self.world.SpawnItemToContainer = refuse
        self.tick(self.pos)
        record = self.stations.inventory.get(0, self.pos)
        self.assertEqual([self.item("diamond", 7)], record["transfer"]["reserved"])
        self.assertNotIn("outcome", record["transfer"])
        self.assertEqual(7, self.world.containers[0, below][0]["count"])
        self.stations.inventory.write(0, self.pos, dict(items=[self.item("diamond", 7)], logistics=True))
        self.world.containers[0, below] = [self.item("iron_ingot", 64)] * 27 + [None] * 27
        def shrink(item, slot, pos, dim):
            self.world.containers[dim, pos] = self.world.containers[dim, pos][:27]
            return False
        self.world.SpawnItemToContainer = shrink
        self.tick(self.pos, 8)
        self.assertIn("transfer", self.stations.inventory.get(0, self.pos))

    def test_unrelated_chutes_cannot_overwrite_inventory_during_nested_save(self):
        other = (5, 63, 0)
        self.cell(self.pos, CHUTE)
        self.cell(other, CHUTE)
        self.record(self.pos, self.item("diamond", 7))
        self.record(other, self.item("gold_ingot", 9))
        original = self.world.SetExtraData
        fired = [False]
        def save(key, records, sync):
            if key == "anvilcraft:machine_inventories_v1" and not fired[0]:
                fired[0] = True
                self.tick(other)
            return original(key, records, sync)
        self.world.SetExtraData = save
        self.tick(self.pos)
        self.assertEqual(7, self.dropped("diamond")[0].item["count"])
        self.assertEqual([], self.dropped("gold_ingot"))
        self.assertEqual(9, self.contents(other)[0]["count"])
        self.tick(other, 8)
        self.assertEqual(9, self.dropped("gold_ingot")[0].item["count"])
        self.assertEqual([], self.contents(other))

    def test_partial_capture_and_break_retry_return_each_item_once(self):
        self.cell(self.pos, CHUTE)
        self.box((0, 62, 0), [self.item("stone", 64)])
        self.record(self.pos, *([self.item("diamond", 64)] * 8 + [self.item("diamond", 63)]))
        self.world.drops["input"] = GroundItem("minecraft:diamond", 7, (0.5, 63.625, 0.5), 0)
        destroy = self.world.DestroyEntity

        def interrupt(entity):
            taken = destroy(entity)
            # 允许保存收取结果，拒绝随后两次库存与余量的联合写入。
            self.world.save_results = [True, False, False]
            return taken

        self.world.DestroyEntity = interrupt
        self.tick(self.pos)
        self.world.SetBlockNew(self.pos, {"name": "minecraft:air"}, 0, 0)
        self.bind()
        self.logistics.advance(30)
        self.events._drop_work.tick(30)
        self.assertEqual(575 + 7, sum(row.item["count"] for row in self.dropped("diamond")))
        self.assertFalse(self.contents(self.pos))

    def test_break_refund_is_locked_and_unknown_transfer_keeps_only_its_reservation(self):
        self.cell(self.pos, CHUTE)
        self.record(self.pos, self.item("diamond", 7))
        original = self.world.SetExtraData
        fired = [False]
        event = dict(fullName=CHUTE, dimension=0, x=0, y=63, z=0)
        def save(key, records, sync):
            if key == "anvilcraft:machine_inventories_v1" and not fired[0]:
                fired[0] = True
                self.logistics.remove(event)
            return original(key, records, sync)
        self.world.SetExtraData = save
        self.logistics.remove(event)
        self.assertEqual(7, sum(drop.item["count"] for drop in self.dropped("diamond")))
        below = (0, 62, 0)
        self.box(below)
        self.record(self.pos, self.item("diamond", 7), self.item("gold_ingot", 3))
        self.world.after_native_write = lambda: setattr(self.world, "allow_save", False)
        self.tick(self.pos)
        self.world.after_native_write = None
        self.world.allow_save = True
        self.cell(self.pos, "minecraft:air")
        self.cell(below, "minecraft:air")
        self.bind()
        self.logistics.advance(30)
        self.assertEqual(3, self.dropped("gold_ingot")[0].item["count"])
        record = self.stations.inventory.get(0, self.pos)
        self.assertEqual([], record["items"])
        self.assertEqual([self.item("diamond", 7)], record["transfer"]["original"])

    def test_ejected_stack_survives_failure_to_spawn_and_save_again(self):
        self.cell(self.pos, CHUTE_DOWN)
        self.record(self.pos, self.item("diamond", 7))
        self.world.refuse.add("minecraft:diamond")
        self.world.save_results = [True, False]
        self.tick(self.pos)
        self.assertFalse(self.contents(self.pos))
        self.bind()
        self.world.refuse.clear()
        self.events._drop_work.tick(30)
        self.events._drop_work.tick(60)
        self.assertEqual([7], [d.item["count"] for d in self.dropped("diamond")])

    def test_refused_motion_retracts_entity_and_retries_original_delivery_once(self):
        self.cell(self.pos, MAGNETIC_CHUTE)
        self.world.cell_states[0, self.pos] = {"facing_direction": 1}
        self.record(self.pos, self.item("diamond", 7))
        self.world.refuse_motion = True
        self.tick(self.pos)
        self.assertEqual([], self.dropped("diamond"))
        self.assertEqual(1, len(self.events._drop_work._machines.pending))
        self.world.refuse_motion = False
        self.events._drop_work.tick(30)
        self.assertEqual(7, self.dropped("diamond")[0].item["count"])
        self.assertEqual([], self.events._drop_work._machines.pending)

    def test_filter_direction_configuration_does_not_consume_items_and_ignores_remote_player(self):
        self.cell(self.pos, MAGNETIC_CHUTE)
        self.world.sneaking = True
        self.world.carried = self.item("iron_ingot", 3)
        event = dict(blockName=MAGNETIC_CHUTE, playerId="player", dimensionId=0, x=0, y=63, z=0, face=1)
        self.world.callbacks["ServerBlockUseEvent"](event)
        self.assertEqual(3, self.world.carried["count"])
        self.assertEqual(["minecraft:iron_ingot", 0], self.stations.inventory.get(0, self.pos)["filter"])
        self.world.carried = None
        self.stations.tick += 10
        self.logistics.use(event)
        self.assertEqual(1, self.world.GetBlockStates(self.pos, 0)["facing_direction"])
        self.stations.tick += 10
        self.world.player.dim = 1
        event["face"] = 5
        self.logistics.use(event)
        self.assertEqual(1, self.world.GetBlockStates(self.pos, 0)["facing_direction"])
        self.world.player.dim = 0
        self.world.drops["filtered"] = GroundItem("minecraft:gold_ingot", 3, (0.5, 62.2, 0.5), 0)
        self.tick(self.pos)
        self.assertIn("filtered", self.world.drops)
        self.assertEqual([], self.contents(self.pos))

    def test_magnetic_upward_ejection_preserves_motion_when_delivery_is_deferred(self):
        self.cell(self.pos, MAGNETIC_CHUTE)
        self.world.cell_states[0, self.pos] = {"facing_direction": 1}
        self.record(self.pos, self.item("iron_ingot", 4))
        self.world.refuse.add("minecraft:iron_ingot")
        self.tick(self.pos)
        self.assertEqual([], self.contents(self.pos))
        self.bind()
        self.world.refuse.clear()
        self.events._drop_work.load()
        self.events._drop_work.tick(30)
        drop = self.dropped("iron_ingot")[0]
        self.assertEqual(4, drop.item["count"])
        self.assertIn((0, 0.25, 0), self.world.motions.values())

    def test_break_refund_retries_and_unloaded_output_never_moves_items(self):
        self.cell(self.pos, CHUTE)
        below = (0, 62, 0)
        self.box(below)
        self.record(self.pos, self.item("diamond", 9, extraId="restore"))
        self.world.unloaded.add((0, below))
        self.tick(self.pos)
        self.assertEqual(9, self.contents(self.pos)[0]["count"])
        self.cell(self.pos, "minecraft:air")
        self.world.allow_save = False
        self.logistics.remove(dict(fullName=CHUTE, dimension=0, x=0, y=63, z=0))
        self.world.allow_save = True
        self.bind()
        self.logistics.advance(30)
        self.assertEqual([], self.contents(self.pos))
        self.assertEqual("restore", self.dropped("diamond")[0].item["extraId"])

    def test_magnet_release_two_processing_cycles_and_chute_collection(self):
        self.cell(self.pos, CRUSH)
        self.cell(self.magnet, MAGNETS[0])
        source = (0, 64, 0)
        chute, box = (0, 61, 0), (0, 60, 0)
        self.cell(chute, CHUTE)
        self.box(box)
        for index in range(2):
            self.cell(source, "minecraft:anvil")
            self.world.power.clear()
            self.tick(self.magnet, 4)
            self.world.power.add((0, self.magnet))
            self.tick(self.magnet)
            self.record(self.pos, self.item("bone", 1))
            self.world.callbacks["HeavyBlockStartFallingServerEvent"](dict(
                dimensionId=0, fallingBlockId=str(index), blockName="minecraft:anvil", blockX=0, blockY=67, blockZ=0))
            self.world.callbacks["FallingBlockReturnHeavyBlockServerEvent"](dict(
                dimensionId=0, fallingBlockId=str(index), heavyBlockName="minecraft:anvil", blockX=0, blockY=64, blockZ=0))
            for drop in self.dropped("bone_meal"):
                drop.pos = (0.5, 62.2, 0.5)
            self.cell((0, 67, 0), "minecraft:air")
            self.tick(chute, 16)
        self.assertEqual(12, self.world.containers[0, box][0]["count"])

    def test_unpowered_magnet_waits_for_native_landing_processing_before_lifting(self):
        self.cell(self.pos, CRUSH)
        self.cell(self.magnet, MAGNETS[0])
        self.record(self.pos, self.item("bone", 1))
        self.world.hit = {"identifier": CRUSH, "pos": self.pos}
        self.world.callbacks["AddEntityServerEvent"](dict(
            id="fall", engineTypeStr="minecraft:falling_block", dimensionId=0,
            posX=0.5, posY=67, posZ=0.5))
        self.world.actor.feet = (0.5, 64, 0.5)
        self.world.callbacks["OnGroundServerEvent"](dict(id="fall"))
        self.world.callbacks["EntityRemoveEvent"](dict(id="fall"))
        self.cell((0, 64, 0), "minecraft:anvil")
        self.tick(self.magnet)
        self.assertEqual("minecraft:anvil", self.world.cells[0, (0, 64, 0)])
        self.world.callbacks["OnScriptTickServer"]()
        self.assertEqual(6, self.dropped("bone_meal")[0].item["count"])
        self.tick(self.magnet)
        self.assertEqual(HELD["minecraft:anvil"], self.world.cells[0, (0, 67, 0)])


if __name__ == "__main__":
    unittest.main()
