# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""工业方块的类型、方向和采集区域。"""

DEVOURER = "anvilcraft:block_devourer"
CRATE = "anvilcraft:crate"
WIRE = "anvilcraft:redstone_wire"
PULSE = "anvilcraft:pulse_generator"
DETECTOR = "anvilcraft:item_detector"
COMPARE = "anvilcraft:block_comparator"
FILTER = "anvilcraft:filter"
CONTROLS = (PULSE, DETECTOR, COMPARE)
TRAP = "anvilcraft:crab_trap"
PLACER = "anvilcraft:block_placer"
CORE = "anvilcraft:magnetoelectric_core"
POWER = "anvilcraft:creative_generator"
POLE = "anvilcraft:transmission_pole"
MID = POLE + "_mid"
TOP = POLE + "_top"
POLES = (POLE, MID, TOP)
CRYSTAL = "anvilcraft:piezoelectric_crystal"
CHARGE = "anvilcraft:charge_collector"
PLATE = "anvilcraft:copper_pressure_plate"
CHARGER = "anvilcraft:charger"
DISCHARGER = "anvilcraft:discharger"
CELLS = (CHARGER, DISCHARGER)
EMPTY = "anvilcraft:capacitor_empty"
FULL = "anvilcraft:capacitor"
COLLECTOR = "anvilcraft:item_collector"
CRAFTER = "anvilcraft:batch_crafter"
CUTTER = "anvilcraft:batch_cutter"
BATCH = (CRAFTER, CUTTER)
PRODUCTION = BATCH + (COLLECTOR,)
ELECTRIC = POLES + CELLS + (POWER, CHARGE, CRYSTAL, PLATE, CORE)
HORIZONTAL = (PULSE, DETECTOR, TRAP)
MACHINES = (DEVOURER, CRATE, WIRE, TRAP, PLACER) + CONTROLS + ELECTRIC + PRODUCTION
NO_INVENTORY = (DEVOURER, WIRE, TRAP, PLACER) + CONTROLS + POLES + (POWER, CHARGE, CRYSTAL, PLATE, CORE)
FIXED = (CRATE, WIRE, COLLECTOR) + ELECTRIC
ACTIVE_MODELS = (DEVOURER, PLACER, TOP) + CONTROLS + CELLS + PRODUCTION
CUTTERS = ("minecraft:stonecutter_block", "minecraft:stonecutter")
CHAIN = ("minecraft:sand", "minecraft:red_sand", "minecraft:gravel")
SUPPRESSED = frozenset("minecraft:" + n for n in (
    "stone", "deepslate", "andesite", "diorite", "granite", "tuff", "netherrack", "basalt", "blackstone", "end_stone"))
PROTECTED = frozenset("minecraft:" + n for n in (
    "air", "bedrock", "barrier", "structure_block", "structure_void", "jigsaw", "allow", "deny", "border_block",
    "end_portal", "end_portal_frame", "end_gateway", "portal", "command_block", "chain_command_block",
    "repeating_command_block", "light_block", "moving_block", "movingblock", "piston_arm_collision",
    "sticky_piston_arm_collision", "water", "flowing_water", "lava", "flowing_lava", "reinforced_deepslate"))


def columns(pos, direction, radius):
    """返回朝向前一格的正方形各列，从顶部处理以免支撑消失。"""
    x, y, z = (p + d for p, d in zip(pos, direction))
    span = range(-radius, radius + 1)
    height = 0 if direction[1] else radius
    for dx in ([0] if direction[0] else span):
        for dz in ([0] if direction[2] else span):
            yield (x + dx, y + height, z + dz), height * 2 + 1
