# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""红石控制器按游戏刻更新，检测物品时对跨格实体去重。"""

from anvilcraft_scripts.common.industry import COMPARE, DETECTOR, PULSE
from anvilcraft_scripts.common.logistics import COLLECTION_AREA, DIRECTIONS, offset
from anvilcraft_scripts.common.signals import detector, pulse


def control_tick(m, name, dim, pos, facing, data):
    config = m.flow.inventory.get(dim, pos).get("config", {})
    if name == PULSE:
        signal = m.wires.signal(dim, offset(pos, DIRECTIONS[facing]), facing ^ 1)
        power = pulse(data, config, signal > 0)
    elif name == DETECTOR:
        seen, stacks, target = set(), [], pos
        for _ in range(config.get("range", 1)):
            target = offset(target, DIRECTIONS[facing])
            if m.name(dim, target) is None:
                return
            for drop in m.flow.drops.snapshot(COLLECTION_AREA, dim, target):
                if drop.entity not in seen:
                    stacks.append(drop.item)
                    seen.add(drop.entity)
            native = m.flow.containers.native(dim, target)
            if native:
                stacks.extend(s for s in native[1] if s)
            elif m.flow.containers.is_native(m.name(dim, target)):
                return
            elif m.flow.containers.is_machine(m.name(dim, target)):
                stacks.extend(m.flow.inventory.get(dim, target)["items"])
        power = detector(stacks, config)
    elif name == COMPARE:
        axes = [axis for axis in (4, 2, 0) if axis != (facing & ~1)]
        side = axes[int(bool(config.get("axis")))]
        left, right = [m.forms.block(dim, offset(pos, DIRECTIONS[d])) for d in (side, side + 1)]
        if left is None or right is None:
            return
        same = left == right if config.get("precise") else left["name"] == right["name"]
        if data["pending"] != same:
            data["pending"] = same
            return
        power = 15 if same else 0
    else:
        return
    data["power"] = power
    variant = int(bool(power))
    if name == COMPARE:
        variant += 2 * int(bool(config.get("precise"))) + 4 * int(bool(config.get("axis")))
    m.world.active(dim, pos, bool(power), variant)
