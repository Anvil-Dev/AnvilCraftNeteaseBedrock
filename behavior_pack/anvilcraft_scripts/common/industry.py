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
# 导线按贴附面定向，但不能用锤子旋转。其余固定朝向设备不注册朝向组件。
class Device(object):
    def __init__(self, name, facing="all", inventory=False, active=False, electric=False, inside=False):
        self.name, self.facing = name, facing
        self.inventory, self.active = inventory, active
        self.electric, self.inside = electric, inside


DEVICES = (
    Device(DEVOURER, active=True),
    Device(CRATE, "fixed", inventory=True),
    Device(WIRE, "attached"),
    Device(TRAP, "horizontal", inside=True),
    Device(PLACER, active=True, inside=True),
    Device(PULSE, "horizontal", active=True),
    Device(DETECTOR, "horizontal", active=True),
    Device(COMPARE, active=True),
    Device(POLE, "fixed", electric=True),
    Device(MID, "fixed", electric=True),
    Device(TOP, "fixed", active=True, electric=True),
    Device(CHARGER, "fixed", inventory=True, active=True, electric=True),
    Device(DISCHARGER, "fixed", inventory=True, active=True, electric=True),
    Device(POWER, "fixed", electric=True),
    Device(CHARGE, "fixed", electric=True),
    Device(CRYSTAL, "fixed", electric=True),
    Device(PLATE, "fixed", electric=True),
    Device(CORE, "fixed", electric=True),
    Device(CRAFTER, inventory=True, active=True),
    Device(CUTTER, inventory=True, active=True),
    Device(COLLECTOR, "fixed", inventory=True, active=True),
)
DEVICE_BY_NAME = {device.name: device for device in DEVICES}
MACHINES = tuple(d.name for d in DEVICES)
ELECTRIC = tuple(d.name for d in DEVICES if d.electric)
HORIZONTAL = tuple(d.name for d in DEVICES if d.facing == "horizontal")
NO_INVENTORY = tuple(d.name for d in DEVICES if not d.inventory)
FIXED = tuple(d.name for d in DEVICES if d.facing in ("fixed", "attached"))
ACTIVE_MODELS = tuple(d.name for d in DEVICES if d.active)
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


def configure(record, key, value):
    record["logistics"] = True
    if key == "template":
        slot, item = value
        layout = record.setdefault("layout", [None] * 9)
        layout[slot] = dict(item, count=1) if item and item.get("count") else None
        if not any(layout):
            del record["layout"]
        record["recipe"] = 0
    elif key in ("recipe", "filter"):
        record[key] = value
    else:
        adjust(record.setdefault("config", {}), key, value)


def adjust(config, key, value):
    if key == "supply":
        config[key] = max(-65536, min(65536, config.get(key, 8192) + value))
    elif key == "remove":
        config["samples"].pop(value)
    elif key == "add":
        config.setdefault("samples", []).append(value)
    elif key in ("delay", "duration"):
        other = "duration" if key == "delay" else "delay"
        config[key] = min(24000, max(0, config.get(key, 2) + value))
        if not config[key] and not config.get(other, 2):
            config[other] = 1
    elif key == "interval":
        config[key] = (config.get(key, 1) + 1) % value
    elif key == "range":
        config[key] = config.get(key, 1) % value + 1
    elif value is None:
        config[key] = not config.get(key)
    else:
        config[key] = (config.get(key, 0) + 1) % value
