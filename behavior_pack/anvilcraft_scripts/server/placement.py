# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""捕蟹笼按湿度积累收获，放置器按落差从背面取用一个方块。"""

from random import choice, randrange

from anvilcraft_scripts.common.drop_recipes import item_name
from anvilcraft_scripts.common.industry import PLACER, TRAP
from anvilcraft_scripts.common.logistics import COLLECTION_AREA, DIRECTIONS, offset


FISH = (("ocean cold_ocean deep_ocean deep_cold_ocean frozen_ocean deep_frozen_ocean", "cod kelp nautilus_shell ink_sac"),
        ("warm_ocean lukewarm_ocean deep_lukewarm_ocean", "tropical_fish pufferfish ink_sac"),
        ("river frozen_river", "salmon"), ("swamp mangrove_swamp", "waterlily"),
        ("jungle sparse_jungle bamboo_jungle", "bamboo cocoa_beans"))
WATER = ("minecraft:water", "minecraft:flowing_water")


def wet(m, dim, pos):
    return m.name(dim, pos) in WATER or (m.blocks.GetLiquidBlock(pos, dim) or {}).get("name") in WATER


def fish(m, args):
    if args.get("fullName") != TRAP:
        return
    dim, pos = args["dimensionId"], (args["posX"], args["posY"], args["posZ"])
    if (dim, pos) in m.busy or m.name(dim, pos) != TRAP or not wet(m, dim, pos):
        return
    if sum(wet(m, dim, offset(pos, side)) for side in DIRECTIONS) >= 3:
        record = m.flow._record(dim, pos)
        if record.get("fishing", 0) < 15:
            record.update(logistics=True, fishing=record.get("fishing", 0) + 1)
            m.stations.inventory.write(dim, pos, record)


def harvest(m, dim, pos, impact):
    key = dim, pos
    if key in m.busy or m.name(dim, pos) != TRAP:
        return
    record = m.flow._record(dim, pos)
    progress = record.get("fishing", 0)
    if not progress:
        return
    biome = (m.factory.CreateBiome(m.level).GetBiomeName(pos, dim) or "").split(":")[-1]
    extra = next((items.split() for group, items in FISH if biome in group.split()), [])
    direction = DIRECTIONS[m.flow._facing(dim, pos)]
    point = tuple(v + 0.5 + (d * 0.5 if impact else 0) for v, d in zip(pos, direction))
    point = point[0], pos[1] + (1.1 if impact else 1.5), point[2]
    catches = ["anvilcraft:crab_claw"] * (progress // 5)
    for _ in range(progress):
        catches.append("minecraft:seagrass" if randrange(16) else "anvilcraft:crab_claw")
        if extra:
            catches.append("minecraft:" + choice(extra))
    m.busy.add(key)
    try:
        record["fishing"] = 0
        m.flow._drops.commit(dim, pos, record, [(point, dict(newItemName=n, newAuxValue=0, count=1),
                                                (0, 0 if impact else 0.2, 0)) for n in catches])
    finally:
        m.busy.remove(key)
        m.flow._orphan(dim, pos)


def placement(m, dim, target, facing, item):
    name = item_name(item)
    if not name or not item.get("count"):
        return
    if name == "minecraft:powder_snow_bucket":
        name = "minecraft:powder_snow"
    if not m.blocks.GetBlockBasicInfo(name):
        return
    old = m.name(dim, target)
    state = m.factory.CreateBlockState(m.level)
    if old == name and (name in ("minecraft:turtle_egg", "minecraft:sea_pickle") or name.endswith("candle")):
        values = state.GetBlockStates(target, dim) or {}
        for prop in ("candles", "cluster_count", "turtle_egg_count"):
            if prop not in values:
                continue
            count = values[prop]
            if isinstance(count, basestring):
                sizes = ("one_egg", "two_egg", "three_egg", "four_egg")
                if count not in sizes[:-1]:
                    return
                values[prop] = sizes[sizes.index(count) + 1]
            elif count < 3:
                values[prop] += 1
            else:
                return
            return {"name": name, "aux": state.GetBlockAuxValueFromStates(name, values)}
        return
    if old not in WATER + ("minecraft:air", "minecraft:short_grass", "minecraft:tallgrass", "minecraft:snow_layer",
                           "minecraft:flowing_lava", "minecraft:lava", "minecraft:fire", "minecraft:vine"):
        return
    if not m.blocks.MayPlace(name, target, facing, dim):
        return
    aux = item.get("newAuxValue", item.get("auxValue", 0))
    values = state.GetBlockStatesFromAuxValue(name, aux) or {}
    if "facing_direction" in values:
        values["facing_direction"] = facing ^ 1
    if "pillar_axis" in values:
        values["pillar_axis"] = ("y", "z", "x")[facing // 2]
    if values:
        aux = state.GetBlockAuxValueFromStates(name, values)
    if aux is not None and aux >= 0:
        return {"name": name, "aux": aux}


def place(m, dim, pos, facing, distance):
    key = dim, pos
    if key in m.busy or m.name(dim, pos) != PLACER:
        return
    target = tuple(v + distance * d for v, d in zip(pos, DIRECTIONS[facing]))
    before = m.forms.block(dim, target)
    if not before or (dim, target) in m.busy:
        return
    source = pos
    for _ in range(7):
        source = offset(source, DIRECTIONS[facing ^ 1])
        if m.name(dim, source) != PLACER or m.flow._facing(dim, source) != facing:
            break
    else:
        return
    if m.name(dim, source) is None or (dim, source) in m.busy:
        return
    m.busy.update((key, (dim, source)))
    try:
        if not m.flow._recover(dim, pos):
            return
        record = m.flow._record(dim, pos)
        native = m.flow._native(dim, source)
        source_record = m.flow._record(dim, source)
        if source_record.get("transfer") or source_record.get("form_token") or source_record.get("dispatch"):
            return
        ground = None
        if not record["items"]:
            if native:
                items = native[1]
            elif m.flow._container_at(dim, source):
                items = source_record["items"]
            else:
                ground = m.flow._drops.snapshot(COLLECTION_AREA, dim, source)
                items = [d.item for d in ground]
            for index, item in enumerate(items):
                if item and placement(m, dim, target, facing, item):
                    break
            else:
                return
            one = dict(item, count=1)
            rest = dict(item, count=item["count"] - 1)
            record["logistics"] = True
            if native:
                receipt = dict(op="pull", result=[one], reserved=[one])
                if not m.flow._native_exchange(dim, pos, source, native, index, rest if rest["count"] else None,
                                               record, receipt):
                    return
            elif ground is not None:
                drop = ground[index]
                record["transfer"] = dict(op="capture", result=[one], reserved=[item], point=list(drop.pos),
                                          change=[rest] if rest["count"] else [])
                if not m.stations.inventory.write(dim, pos, record):
                    return
                taken = m.flow._drops.take(drop, COLLECTION_AREA, dim, source, m.stations.tick)
                if not m.flow._recover(dim, pos, taken) or not taken:
                    return
            else:
                m.flow._debit(source_record, m.name(dim, source), index, 1)
                record["items"] = [one]
                if not m.stations.inventory.change([(dim, pos, record), (dim, source, source_record)]):
                    return
        record = m.flow._record(dim, pos)
        if record.get("transfer") or not record["items"] or m.name(dim, pos) != PLACER:
            return
        stack = record["items"][0]
        block = placement(m, dim, target, facing, stack)
        if not block or before != m.forms.block(dim, target):
            return
        record["transfer"] = dict(op="place", original=record["items"], reserved=[stack], target=list(target),
                                  before=before, after=block, point=[v + 0.5 for v in source],
                                  bucket=item_name(stack) == "minecraft:powder_snow_bucket")
        record["items"] = []
        if not m.stations.inventory.write(dim, pos, record):
            return
        placed = before == m.forms.block(dim, target) and m.blocks.SetBlockNew(target, block, 0, dim, True)
        m.flow._recover(dim, pos, bool(placed))
    finally:
        m.busy.difference_update((key, (dim, source)))
        m.flow._orphan(dim, pos)
        m.flow._orphan(dim, source)
