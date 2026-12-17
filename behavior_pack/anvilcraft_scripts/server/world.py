# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""共享已加载方块的查询、破坏和模型状态更新。"""

from random import random

from anvilcraft_scripts.common.industry import PROTECTED, SUPPRESSED
from anvilcraft_scripts.common.magnets import STATE_EVENT


class WorldAccess(object):
    def __init__(self, api, system, forms, busy):
        self.api, self.system = api, system
        self.factory, self.level = api.GetEngineCompFactory(), api.GetLevelId()
        self.blocks = self.factory.CreateBlockInfo(self.level)
        self.forms, self.busy = forms, busy

    def name(self, dim, pos):
        block = self.forms.block(dim, pos)
        return block["name"] if block else None

    def facing(self, dim, pos):
        return self.forms.facing(dim, pos, self.name(dim, pos))

    def active(self, dim, pos, value, variant=None):
        data = self.forms.entity_data(dim, pos)
        variant = int(value) if variant is None else variant
        if data is None or data["active"] == value and data["model"] == variant:
            return
        data["active"], data["model"] = value, variant
        self.system.BroadcastToAllClient(STATE_EVENT, {"pos": list(pos), "dimensionId": dim, "lit": variant})

    def mine(self, dim, pos, name, suppress):
        if not name or name in PROTECTED or not name.startswith(("minecraft:", "anvilcraft:")):
            return False
        if self.name(dim, pos) != name or (dim, pos) in self.busy:
            return False
        # 销毁模式由引擎结算矿物、容器和关联方块的掉落，禁止再次手工生成方块物品。
        mode = 0 if suppress and name in SUPPRESSED and random() > 0.05 else 1
        return self.blocks.SetBlockNew(pos, {"name": "minecraft:air", "aux": 0}, mode, dim)
