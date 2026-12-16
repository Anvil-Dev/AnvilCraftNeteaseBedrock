# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""生成磁铁物流方块，并转换相应的上游合成配方。"""

import argparse
import json
import os
import sys

from build_machine_assets import ROOT, write
from java_models import resource_config

sys.path.insert(0, os.path.join(ROOT, "behavior_pack"))
from anvilcraft_scripts.common.logistics import (
    CHUTE_BOXES, FIXED_DOWN, FIXED_UP, LOGISTICS, ORDINARY_CHUTES,
    SIMPLE_FORMS, chute_item,
)

from anvilcraft_scripts.common.industry import ELECTRIC, POLES

MATERIALS = (
    ("capacitor_empty", u"空电容器"),
    ("capacitor", u"电容器"),
    ("crab_claw", u"螃蟹钳"),
    ("filter", u"过滤器"),
    ("wood_fiber", u"木纤维"), ("resin", u"树脂"), ("hardend_resin", u"硬化树脂"),
    ("copper_nugget", u"铜粒"), ("circuit_board", u"电路板"),
)
BLOCKS = (
    ("item_collector", u"物品收集器"),
    ("batch_crafter", u"批量合成机"),
    ("batch_cutter", u"批量切石机"),
    ("magnetoelectric_core", u"磁电核心"),
    ("creative_generator", u"创造发电机"),
    ("charge_collector", u"集电器"),
    ("piezoelectric_crystal", u"压电水晶"),
    ("transmission_pole", u"输电杆"),
    ("transmission_pole_mid", u"输电杆"),
    ("transmission_pole_top", u"输电杆"),
    ("charger", u"充电器"),
    ("discharger", u"放电器"),
    ("copper_pressure_plate", u"铜制压力板"),
    ("crab_trap", u"捕蟹笼"),
    ("block_placer", u"方块放置器"),
    ("pulse_generator", u"脉冲发生器"),
    ("item_detector", u"物品探测器"),
    ("block_comparator", u"方块比较器"),
    ("crate", u"板条箱"), ("redstone_wire", u"红石导线"),
    ("block_devourer", u"方块吞噬器"),
    ("overflow_chute", u"溢流溜槽"), ("item_splitter", u"物品分配器"),
    ("magnet_block", u"磁铁块"), ("hollow_magnet_block", u"空心磁铁块"),
    ("ferrite_core_magnet_block", u"铁芯磁铁块"),
    ("held_anvil", u"铁砧"), ("held_chipped_anvil", u"开裂的铁砧"),
    ("held_damaged_anvil", u"损坏的铁砧"), ("chute", u"溜槽"), ("magnetic_chute", u"磁力溜槽"),
    ("magnetic_chute_head", u"磁力溜槽"), ("magnetic_chute_head_down", u"磁力溜槽"),
    ("magnetic_chute_head_up", u"磁力溜槽"), ("simple_magnetic_chute", u"简易磁力溜槽"),
    ("simple_magnetic_chute_head", u"简易磁力溜槽"),
    ("simple_magnetic_chute_head_down", u"简易磁力溜槽"),
    ("simple_magnetic_chute_head_up", u"简易磁力溜槽"),
    ("chute_down", u"溜槽"), ("simple_chute", u"简易溜槽"), ("simple_chute_down", u"简易溜槽"),
    ("simple_chute_tall", u"简易溜槽"), ("simple_chute_tall_down", u"简易溜槽"),
)
RECIPES = (
    "item_collector", "batch_crafter", "batch_cutter",
    "magnetoelectric_core", "charge_collector", "piezoelectric_crystal", "piezoelectric_crystal_amethyst", "transmission_pole", "charger", "capacitor_empty", "copper_pressure_plate_from_copper_ingot",
    "crab_trap", "block_placer",
    "pulse_generator", "item_detector", "block_comparator", "filter",
    "crate", "redstone_wire", "copper_nugget", "circuit_board",
    "block_devourer",
    "overflow_chute", "item_splitter",
    "ferrite_core_magnet_block", "magnet", "anvil_hammer",
    "chute", "magnetic_chute", "magnet_block", "hollow_magnet_block",
    "magnet_block_from_hollow_magnet_block", "hollow_magnet_block_from_magnet_block",
    "magnet_ingot_from_block", "magnet_ingot_from_hollow_block",
)


def main(upstream):
    with open(os.path.join(ROOT, "resource_pack", "blocks.json"), "rb") as handle:
        resources = json.load(handle)
    names = [u"item.anvilcraft:magnet_ingot.name=磁铁锭", u"item.anvilcraft:magnet.name=手持磁铁",
             u"item.anvilcraft:anvil_hammer.name=铁砧锤"]
    for name, title in MATERIALS:
        identifier = "anvilcraft:" + name
        names.append(u"item." + identifier + u".name=" + title)
        write("behavior_pack/netease_items_beh/" + name + ".json", {
            "format_version": "1.10", "minecraft:item": {
                "description": {"identifier": identifier, "category": "items"},
                "components": {"minecraft:max_stack_size": 1 if name == "filter" else 64}}})
    for name, title in BLOCKS:
        identifier = "anvilcraft:" + name
        held = name.startswith("held_")
        chute = identifier in LOGISTICS
        base = chute_item(identifier) if chute else identifier
        hidden = held or identifier != base
        description = {"identifier": identifier, "category": "none" if hidden else "construction"}
        components = {
            "minecraft:destroy_time": 5.0,
            "minecraft:explosion_resistance": 6.0,
            "minecraft:loot": "loot_tables/blocks/" + name + ".json",
            "netease:listen_block_remove": {"value": True},
            "netease:block_entity": {"tick": not held, "movable": False},
            "minecraft:block_light_absorption": 0,
        }
        if name.endswith("magnet_block"):
            components["netease:tier"] = {"digger": "pickaxe", "destroy_special": True, "level": 1}
        if name == "ferrite_core_magnet_block":
            components["netease:random_tick"] = {"enable": True, "tick_to_script": True}
        if chute or not held:
            components["netease:redstone"] = {"type": "consumer"}
        if chute:
            if identifier not in FIXED_UP + FIXED_DOWN:
                components["netease:face_directional"] = {"type": "facing_direction"}
            if name == "item_splitter":
                components["netease:tier"] = {"digger": "pickaxe", "destroy_special": True, "level": 1}
                components["minecraft:block_light_absorption"] = 15
                del components["netease:redstone"]
            else:
                components["netease:on_entity_inside"] = {"send_python_event": True}
            components["netease:neighborchanged_sendto_script"] = {"value": True}
        if name in ("pulse_generator", "item_detector", "block_comparator"):
            components.pop("netease:on_entity_inside", None)
            components["netease:solid"] = {"value": False}
            components["minecraft:destroy_time"] = 0.0
            if name == "block_comparator":
                components["netease:water_source"] = {"value": True}
                components["netease:water_destory"] = {"value": False}
            else:
                box = {"min": [0, 0, 0], "max": [1, 0.25, 1]}
                components["netease:aabb"] = {"collision": box, "clip": box}
        if name in ("item_collector", "batch_crafter", "batch_cutter"):
            components.pop("netease:on_entity_inside", None)
            components["netease:tier"] = {"digger": "pickaxe", "level": 1, "destroy_special": True}
            if name == "item_collector":
                components.pop("netease:face_directional", None)
        if identifier in ELECTRIC:
            components.pop("netease:face_directional", None)
            components.pop("netease:on_entity_inside", None)
            components["netease:tier"] = {"digger": "pickaxe", "level": 1, "destroy_special": True}
            shapes = {"transmission_pole": [(0, 0, 16, 4), (3, 4, 13, 10), (6, 10, 10, 16)],
                      "transmission_pole_mid": [(6, 0, 10, 16)],
                      "transmission_pole_top": [(6, 0, 10, 5), (3, 5, 13, 16)],
                      "creative_generator": [(0, 0, 16, 4)], "charge_collector": [(0, 0, 16, 4)],
                      "copper_pressure_plate": [(1, 0, 15, 1)],
                      "piezoelectric_crystal": [(0, 0, 16, 2), (2, 2, 14, 14), (0, 14, 16, 16)]}
            if name in shapes:
                boxes = [{"min": [a / 16., b / 16., a / 16.], "max": [c / 16., d / 16., c / 16.]}
                         for a, b, c, d in shapes[name]]
                components["netease:aabb"] = {"collision": boxes, "clip": boxes}
                components["netease:solid"] = {"value": False}
        if name == "crab_trap":
            components["netease:random_tick"] = {"enable": True, "tick_to_script": True}
            components["netease:water_source"] = {"value": True}
            components["netease:water_destory"] = {"value": False}
            components["netease:solid"] = {"value": False}
        if name == "block_placer":
            components["netease:solid"] = {"value": False}
            boxes = [{"min": [0, y / 16.0, z / 16.0], "max": [1, high / 16.0, 1]}
                     for y, z, high in ((0, 4, 3), (3, 6, 13), (13, 4, 16))]
            components["netease:aabb"] = {"collision": boxes, "clip": boxes}
        if name == "crate":
            for key in ("netease:face_directional", "netease:on_entity_inside", "netease:redstone"):
                components.pop(key, None)
            components["minecraft:destroy_time"] = 2.0
            components["minecraft:explosion_resistance"] = 3.0
        if name == "redstone_wire":
            components.pop("netease:on_entity_inside", None)
            components["minecraft:destroy_time"] = 0.0
            components["netease:solid"] = {"value": False}
            components["netease:aabb"] = {"collision": {"min": [0, 0, 0], "max": [0, 0, 0]},
                                        "clip": {"min": [0, 0, 0], "max": [1, 1, 0.125]}}
        if name == "block_devourer":
            components.pop("netease:on_entity_inside", None)
            components["minecraft:explosion_resistance"] = 1200
            components["netease:tier"] = {"digger": "pickaxe", "destroy_special": True, "level": 1}
            components["netease:solid"] = {"value": False}
            box = {"min": [0, 0, 0.5], "max": [1, 1, 1]}
            components["netease:aabb"] = {"collision": box, "clip": box}
        if identifier in CHUTE_BOXES:
            boxes = [{"min": [value / 16.0 for value in low],
                      "max": [value / 16.0 for value in high]}
                     for low, high in CHUTE_BOXES[identifier]]
            components["netease:aabb"] = {"collision": boxes, "clip": boxes}
            components["netease:solid"] = {"value": False}
            components["netease:tier"] = {"digger": "pickaxe", "destroy_special": True, "level": 0}
        if identifier in SIMPLE_FORMS:
            components["netease:water_source"] = {"value": True}
            components["netease:water_destory"] = {"value": False}
            components["netease:can_built_over"] = {"value": False}
        if held:
            components["netease:face_directional"] = {"type": "direction"}
            components["netease:aabb"] = {
                "collision": {"min": [0.125, 0, 0], "max": [0.875, 1, 1]},
                "clip": {"min": [0.125, 0, 0], "max": [0.875, 1, 1]}}
        elif name == "hollow_magnet_block":
            boxes = [{"min": [0, 0, 0], "max": [0.3125, 1, 1]},
                     {"min": [0.6875, 0, 0], "max": [1, 1, 1]},
                     {"min": [0.3125, 0, 0], "max": [0.6875, 1, 0.3125]},
                     {"min": [0.3125, 0, 0.6875], "max": [0.6875, 1, 1]}]
            components["netease:aabb"] = {"collision": boxes, "clip": {"min": [0, 0, 0], "max": [1, 1, 1]}}
            components["netease:water_source"] = {"value": True}
            components["netease:water_destory"] = {"value": False}
            components["netease:solid"] = {"value": False}
        if held:
            particle = "anvilcraft_block_anvil"
        elif name.endswith("magnet_block"):
            particle = "anvilcraft_block_magnet_block_side"
        elif identifier in SIMPLE_FORMS and name != "simple_chute_down":
            particle = "anvilcraft_block_simple_chute"
        elif name == "overflow_chute":
            particle = "anvilcraft_block_overflow_chute"
        elif name == "item_splitter":
            particle = "anvilcraft_block_item_splitter_back"
        elif identifier in ORDINARY_CHUTES:
            particle = "anvilcraft_block_chute"
        else:
            particle = "anvilcraft_block_magnetic_chute_bottom"
        resources[identifier] = resource_config(
            name, particle, base.split(":")[1] if chute else None)
        write("behavior_pack/netease_blocks/" + name + ".json", {
            "format_version": "1.10.0", "minecraft:block": {
                "description": description, "components": components}})
        write("behavior_pack/loot_tables/blocks/" + name + ".json", {"pools": [] if held else [
            {"rolls": 1, "entries": [{"type": "item",
                                     "name": base,
                                     "weight": 1}]}]})
        names.append(u"tile." + identifier + u".name=" + title)
    write("resource_pack/blocks.json", resources)
    write("behavior_pack/netease_items_beh/magnet_ingot.json", {
        "format_version": "1.10", "minecraft:item": {
            "description": {"identifier": "anvilcraft:magnet_ingot", "category": "items"},
            "components": {"minecraft:max_stack_size": 64}}})
    write("resource_pack/netease_items_res/magnet_ingot.json", {
        "format_version": "1.10", "minecraft:item": {
            "description": {"identifier": "anvilcraft:magnet_ingot"},
            "components": {"minecraft:icon": "anvilcraft_magnet_ingot"}}})
    for name in RECIPES:
        path = os.path.join(upstream, "src", "generated", "resources", "data", "anvilcraft", "recipe", name + ".json")
        with open(path, "rb") as handle:
            original = json.load(handle)
        shaped = original["type"] == "minecraft:crafting_shaped"
        recipe = {"description": {"identifier": "anvilcraft:" + name}, "tags": ["crafting_table"]}
        if name == "batch_cutter":
            original["key"]["B"] = {"item": "minecraft:stonecutter_block"}
        if name == "block_devourer":
            original["key"]["B"] = {"item": "minecraft:skull", "data": 5}
        if name == "ferrite_core_magnet_block":
            original["key"]["B"] = {"item": "minecraft:iron_ingot"}
        aliases = {"c:nuggets/copper": "anvilcraft:copper_nugget", "c:ingots/copper": "minecraft:copper_ingot",
                   "c:dusts/redstone": "minecraft:redstone", "c:ingots/iron": "minecraft:iron_ingot",
                   "c:plates/copper": "anvilcraft:copper_pressure_plate", "c:glass_panes": "minecraft:glass_pane"}
        for key, value in original.get("key", {}).items():
            if value.get("tag") in aliases:
                original["key"][key] = {"item": aliases[value["tag"]]}
        if shaped:
            recipe.update(pattern=original["pattern"], key=original["key"])
        else:
            recipe["ingredients"] = original["ingredients"]
        recipe["result"] = {"item": original["result"]["id"], "count": original["result"].get("count", 1)}
        write("behavior_pack/recipes/" + name + ".json", {
            "format_version": "1.12.0",
            "minecraft:recipe_shaped" if shaped else "minecraft:recipe_shapeless": recipe})
    path = os.path.join(ROOT, "resource_pack", "texts", "zh_CN.lang")
    with open(path, "rb") as handle:
        lines = handle.read().decode("utf-8").splitlines()
    prefixes = tuple(line.split("=", 1)[0] + "=" for line in names)
    lines = [line for line in lines if not line.startswith(prefixes)]
    with open(path, "wb") as handle:
        handle.write((u"\n".join(lines + names) + u"\n").encode("utf-8"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anvilcraft", default=os.path.join(ROOT, "..", "AnvilCraft"))
    main(parser.parse_args().anvilcraft)
