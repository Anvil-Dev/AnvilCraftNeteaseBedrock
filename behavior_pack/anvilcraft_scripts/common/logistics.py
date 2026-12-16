# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""物流方块、输入区域与六个输出方向。"""

from anvilcraft_scripts.common.industry import BATCH, COLLECTOR, CRATE, ELECTRIC, HORIZONTAL, MACHINES, POLE, POLES, PULSE, TRAP, WIRE

CHUTE = "anvilcraft:chute"
CHUTE_DOWN = "anvilcraft:chute_down"
SIMPLE_CHUTE = "anvilcraft:simple_chute"
SIMPLE_DOWN = "anvilcraft:simple_chute_down"
SIMPLE_TALL = "anvilcraft:simple_chute_tall"
SIMPLE_TALL_DOWN = "anvilcraft:simple_chute_tall_down"
CHUTES = (CHUTE, CHUTE_DOWN)
SIMPLE_CHUTES = (SIMPLE_CHUTE, SIMPLE_DOWN, SIMPLE_TALL, SIMPLE_TALL_DOWN)
ORDINARY_CHUTES = CHUTES + SIMPLE_CHUTES
DOWN_CHUTES = (CHUTE_DOWN, SIMPLE_DOWN, SIMPLE_TALL_DOWN)
MAGNETIC_CHUTE = "anvilcraft:magnetic_chute"
MAGNETIC_HEAD = "anvilcraft:magnetic_chute_head"
MAGNETIC_HEAD_DOWN = "anvilcraft:magnetic_chute_head_down"
MAGNETIC_HEAD_UP = "anvilcraft:magnetic_chute_head_up"
SIMPLE_MAGNETIC = "anvilcraft:simple_magnetic_chute"
SIMPLE_MAGNETIC_HEAD = "anvilcraft:simple_magnetic_chute_head"
SIMPLE_MAGNETIC_HEAD_DOWN = "anvilcraft:simple_magnetic_chute_head_down"
SIMPLE_MAGNETIC_HEAD_UP = "anvilcraft:simple_magnetic_chute_head_up"
FULL_MAGNETIC_CHUTES = (MAGNETIC_CHUTE, MAGNETIC_HEAD, MAGNETIC_HEAD_DOWN, MAGNETIC_HEAD_UP)
SIMPLE_MAGNETIC_CHUTES = (SIMPLE_MAGNETIC, SIMPLE_MAGNETIC_HEAD, SIMPLE_MAGNETIC_HEAD_DOWN,
                          SIMPLE_MAGNETIC_HEAD_UP)
MAGNETIC_CHUTES = FULL_MAGNETIC_CHUTES + SIMPLE_MAGNETIC_CHUTES
FIXED_DOWN = DOWN_CHUTES + (MAGNETIC_HEAD_DOWN, SIMPLE_MAGNETIC_HEAD_DOWN)
FIXED_UP = (MAGNETIC_HEAD_UP, SIMPLE_MAGNETIC_HEAD_UP)
SIMPLE_FORMS = SIMPLE_CHUTES + SIMPLE_MAGNETIC_CHUTES
OVERFLOW = "anvilcraft:overflow_chute"
SPLITTER = "anvilcraft:item_splitter"
PIPES = ORDINARY_CHUTES + MAGNETIC_CHUTES + (OVERFLOW,)
LOGISTICS = PIPES + (SPLITTER,) + MACHINES
# 模型朝北时的下、上、西、东四个侧口，随主口旋转后各自对应的世界面。
PORT_FACES = ((3, 2, 4, 5), (2, 3, 4, 5), (0, 1, 4, 5), (0, 1, 5, 4), (0, 1, 3, 2), (0, 1, 2, 3))
COLLECTION_AREA = "anvilcraft:collection_area"
EJECTION_AREA = "anvilcraft:ejection_area"
COOLDOWN_KEY = "anvilcraft:chute_cooldown"
DIRECTIONS = ((0, -1, 0), (0, 1, 0), (0, 0, -1), (0, 0, 1), (-1, 0, 0), (1, 0, 0))
CHUTE_BOXES = {
    OVERFLOW: (((3, 3, 0), (13, 13, 8)), ((2, 2, 8), (14, 14, 16))),
    CHUTE: (((2, 8, 2), (14, 12, 14)), ((4, 4, 0), (12, 12, 12)), ((0, 12, 0), (16, 16, 16))),
    CHUTE_DOWN: (((0, 12, 0), (16, 16, 16)), ((2, 0, 2), (14, 12, 14))),
    SIMPLE_CHUTE: (((4, 4, 0), (12, 12, 12)),),
    SIMPLE_DOWN: (((2, 0, 2), (14, 12, 14)),),
    SIMPLE_TALL: (((4, 4, 0), (12, 12, 12)), ((2, 8, 2), (14, 16, 14))),
    SIMPLE_TALL_DOWN: (((2, 0, 2), (14, 16, 14)),),
    MAGNETIC_CHUTE: (((4, 4, 0), (12, 12, 8)), ((0, 0, 8), (16, 16, 16))),
    MAGNETIC_HEAD_DOWN: (((4, 0, 4), (12, 8, 12)), ((0, 8, 0), (16, 16, 16))),
    MAGNETIC_HEAD_UP: (((4, 8, 4), (12, 16, 12)), ((0, 0, 0), (16, 8, 16))),
    SIMPLE_MAGNETIC: (((4, 4, 0), (12, 12, 12)),),
    SIMPLE_MAGNETIC_HEAD: (((4, 4, 0), (12, 12, 12)), ((2, 10, 2), (14, 16, 14))),
    SIMPLE_MAGNETIC_HEAD_DOWN: (((4, 0, 4), (12, 12, 12)),),
    SIMPLE_MAGNETIC_HEAD_UP: (((4, 4, 4), (12, 16, 12)),),
}
CHUTE_BOXES[MAGNETIC_HEAD] = CHUTE_BOXES[MAGNETIC_CHUTE]
CONTAINERS = frozenset(("minecraft:chest", "minecraft:trapped_chest", "minecraft:barrel",
                        "minecraft:hopper", "minecraft:dropper", "minecraft:dispenser",
                        "minecraft:undyed_shulker_box") + tuple("minecraft:" + colour + "_shulker_box" for colour in (
                            "white", "orange", "magenta", "light_blue", "yellow", "lime", "pink", "gray",
                            "light_gray", "cyan", "purple", "blue", "brown", "green", "red", "black")))


def offset(pos, direction):
    return tuple(pos[i] + direction[i] for i in range(3))


def chute_item(name):
    """从内部形态还原玩家可获得的物品。"""
    if name in POLES:
        return POLE
    if name in (OVERFLOW, SPLITTER) + MACHINES:
        return name
    return MAGNETIC_CHUTE if name in MAGNETIC_CHUTES else CHUTE


def placement_facing(name, face, sneaking, look, neighbours):
    """按 Java 放置规则选择输出面，入口两端相互对冲时返回 None 拒绝放置。"""
    def points(index, direction):
        block, facing = neighbours[index]
        return block in PIPES and facing == direction

    if name in HORIZONTAL:
        face = max(range(2, 6), key=lambda i: sum(a * b for a, b in zip(look, DIRECTIONS[i])))
        return face ^ int(name in (PULSE, TRAP))
    if name in (CRATE, COLLECTOR) + ELECTRIC:
        return 0
    if name == WIRE:
        return face ^ 1
    if name in ORDINARY_CHUTES:
        facing = face if sneaking else face ^ 1
        if facing < 2:
            facing = 0
        for side in range(6):
            if not points(side, side ^ 1):
                continue
            if side == 0 and facing == 0:
                return None
            if side >= 2:
                if facing == side:
                    facing ^= 1
                if points(facing, facing ^ 1):
                    return None
        return facing
    facing = max(range(6), key=lambda index: sum(look[i] * DIRECTIONS[index][i] for i in range(3)))
    if bool(sneaking) != (name in BATCH):
        facing ^= 1
    if name in (SPLITTER,) + MACHINES:
        return facing
    if name in MAGNETIC_CHUTES and neighbours[face ^ 1][0] in MAGNETIC_CHUTES and points(face ^ 1, face):
        facing = face
    if points(facing, facing ^ 1):
        facing ^= 1
    return None if points(facing ^ 1, facing) and points(facing, facing ^ 1) else facing


def chute_form(name, facing, neighbours):
    """根据指向本格的出口选择普通、简易及高接头形态，保留既有简易溜槽的方向。"""
    if name in (OVERFLOW, SPLITTER) + MACHINES:
        return name, facing
    incoming = [side for side, (other, direction) in enumerate(neighbours)
                if other in PIPES and direction == side ^ 1]
    if name in MAGNETIC_CHUTES:
        head = 1 in incoming and neighbours[1][0] in ORDINARY_CHUTES
        simple = any(neighbours[side][0] in MAGNETIC_CHUTES + (OVERFLOW,) for side in incoming)
        if not head:
            return (SIMPLE_MAGNETIC if simple else MAGNETIC_CHUTE), facing
        # 竖直出口与向上的接头分别旋转，固定模型不使用原生朝向附加值。
        if facing == 0:
            return (SIMPLE_MAGNETIC_HEAD_DOWN if simple else MAGNETIC_HEAD_DOWN), 0
        if facing == 1:
            return (SIMPLE_MAGNETIC_HEAD_UP if simple else MAGNETIC_HEAD_UP), 0
        return (SIMPLE_MAGNETIC_HEAD if simple else MAGNETIC_HEAD), facing
    # 普通溜槽仅在上方为完整磁力溜槽时省去高接头。
    tall = 1 in incoming and neighbours[1][0] not in FULL_MAGNETIC_CHUTES
    if name in CHUTES:
        for side in incoming:
            if side == 0 and facing == 0:
                return None
            if side >= 2:
                if facing == side:
                    facing ^= 1
                other, direction = neighbours[facing]
                if other in PIPES and direction == facing ^ 1:
                    return None
    if not incoming:
        return (CHUTE_DOWN if facing == 0 else CHUTE), facing
    if facing == 0:
        return (SIMPLE_TALL_DOWN if tall else SIMPLE_DOWN), 0
    return (SIMPLE_TALL if tall else SIMPLE_CHUTE), facing


def touches_chute(name, facing, pos, feet):
    """只收集与原版槽体碰撞盒相交的掉落物，避免从管道旁边的空隙吸入。"""
    x, y, z = (16 * (feet[i] - pos[i]) for i in range(3))
    if name == OVERFLOW and facing < 2:
        # 掉落物的纵向范围是脚底到顶端，不能直接交换 y、z 坐标。
        y, z = z - 2, y + 2 if facing == 0 else 14 - y
    if name in MAGNETIC_CHUTES and facing < 2:
        if name in SIMPLE_MAGNETIC_CHUTES:
            name = SIMPLE_MAGNETIC_HEAD_UP if facing else SIMPLE_MAGNETIC_HEAD_DOWN
        else:
            name = MAGNETIC_HEAD_UP if facing else MAGNETIC_HEAD_DOWN
    if name not in FIXED_DOWN and name not in FIXED_UP:
        if facing == 3:
            x, z = 16 - x, 16 - z
        elif facing == 4:
            x, z = 16 - z, x
        elif facing == 5:
            x, z = z, 16 - x
    return any(x + 2 > low[0] and x - 2 < high[0]
               and y + 4 > low[1] and y < high[1]
               and z + 2 > low[2] and z - 2 < high[2]
               for low, high in CHUTE_BOXES[name])
