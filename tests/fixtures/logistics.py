# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""共用物流场景与物品构造方法。"""

import copy

from fixtures.devices import Factory
from fixtures.world import LOG
from anvilcraft_scripts.common.logistics import LOGISTICS
from anvilcraft_scripts.server.impact_events import ImpactEvents


def item(name, count, **tags):
    return dict(tags, newItemName="minecraft:" + name, newAuxValue=0, count=count)


class LogisticsFixture(object):

    def setUp(self):
        self.world = Factory()
        self.pos = (0, 63, 0)
        self.magnet = (0, 68, 0)
        self.bind()

    def bind(self):
        self.events = ImpactEvents(self.world, LOG)
        self.events.listen(self.world)
        self.stations = self.events._stations
        self.logistics = self.events._logistics
        self.magnets = self.events._magnets

    def cell(self, pos, name, dim=0, aux=0):
        self.world.cells[dim, pos] = name
        self.world.aux[dim, pos] = aux
        self.world.cell_states.pop((dim, pos), None)

    def record(self, pos, *items, **settings):
        record = dict(settings, items=list(items))
        if self.world.cells[0, pos] in LOGISTICS:
            record["logistics"] = True
        self.stations.inventory.write(0, pos, record)

    item = staticmethod(item)

    def tick(self, pos, times=1):
        self.frame([pos], times)

    def frame(self, positions=None, count=1):
        for _ in range(count):
            self.events._tick += 2
            self.stations.tick = self.events._tick
            for pos in positions or [self.pos]:
                self.world.callbacks["ServerBlockEntityTickEvent"](dict(
                    blockName=self.world.cells[0, pos], dimension=0, posX=pos[0], posY=pos[1], posZ=pos[2]))

    def contents(self, pos):
        return self.stations.inventory.get(0, pos)["items"]

    def box(self, pos, items=None, name="chest"):
        self.cell(pos, "minecraft:" + name)
        self.world.containers[0, pos] = copy.deepcopy(items or [None] * 3)

    def dropped(self, name):
        return [row for row in self.world.drops.values() if row.item["newItemName"] == "minecraft:" + name]

    def placing(self, name, face):
        event = dict(fullName=name, auxData=1, face=face, entityId="player", dimensionId=0,
                     x=self.pos[0], y=self.pos[1], z=self.pos[2], cancel=False)
        self.world.callbacks["ServerEntityTryPlaceBlockEvent"](event)
        return event
