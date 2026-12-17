# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""统一原版容器快照、模组库存接收规则与批量输出预检。"""

from copy import deepcopy

from anvilcraft_scripts.common.drop_recipes import TABLES, item_name
from anvilcraft_scripts.common.industry import CELLS, CHARGER, CRATE, CUTTER, EMPTY, FULL, NO_INVENTORY
from anvilcraft_scripts.common.logistics import CONTAINERS, LOGISTICS, OVERFLOW, SIMPLE_FORMS, SPLITTER
from anvilcraft_scripts.common.signals import matches
from anvilcraft_scripts.server.inventory import insert, stack_equal


class ContainerAccess(object):
    def __init__(self, factory, level, name, maximum, inventory, transfer):
        self._factory, self._level = factory, level
        self._name, self.maximum = name, maximum
        self._inventory, self.transfer = inventory, transfer

    @staticmethod
    def is_native(name):
        return name in CONTAINERS or bool(name and name.endswith("_shulker_box"))

    @staticmethod
    def is_machine(name):
        return name in TABLES + LOGISTICS and name not in NO_INVENTORY

    def contains(self, dim, pos):
        name = self._name(dim, pos)
        return self.is_machine(name) or self.is_native(name)

    def native(self, dim, pos):
        name = self._name(dim, pos)
        if not self.is_native(name):
            return None
        items = self._factory.CreateItem(self._level)
        count = items.GetContainerSize(pos, dim)
        if not count or not 0 < count <= 108:
            return None
        contents = []
        for slot in range(count):
            item = items.GetContainerItem(pos, slot, dim, True)
            contents.append(item if item and item.get("count", 0) > 0 else None)
        return name, contents

    def volume(self, item):
        maximum = self.maximum(item)
        return ((63 + maximum) // maximum) * item["count"]

    def accept(self, record, name, item):
        if record.get("transfer") or record.get("form_token") or record.get("dispatch"):
            return record["items"], 0
        if record.get("layout"):
            allowed = [s for s in record["layout"] if s and item_name(s) == item_name(item)
                       and s.get("newAuxValue", 0) == item.get("newAuxValue", 0)]
            if not allowed:
                return record["items"], 0
        if name == CUTTER:
            return insert(record["items"], item, 1, self.maximum(item))
        if name in SIMPLE_FORMS:
            if record.get("simple_first", bool(record["items"])) or len(record["items"]) >= 9:
                return record["items"], 0
            payload = deepcopy(item)
            payload["count"] = min(item["count"], self.maximum(item))
            return [payload] + record["items"], payload["count"]
        if name in CELLS:
            if record["items"] or item_name(item) != (EMPTY if name == CHARGER else FULL):
                return record["items"], 0
            return [dict(item, count=1)], 1
        if name == CRATE:
            maximum = self.maximum(item)
            used = sum(self.volume(row) for row in record["items"])
            fit = max(0, (2048 - used) // ((63 + maximum) // maximum))
            contents, taken = insert(record["items"], dict(item, count=min(item["count"], fit)), 2048, maximum)
            if record.get("dispose") and not item.get("eternal"):
                taken = item["count"]
            return contents, taken
        if name in (OVERFLOW, SPLITTER):
            return insert(record["items"], item, 1 if name == OVERFLOW else 16, self.maximum(item))
        wanted = record.get("filter")
        variant = item.get("newAuxValue", item.get("auxValue", 0))
        if isinstance(wanted, dict):
            if not matches(wanted, item):
                return record["items"], 0
        elif wanted and wanted != [item_name(item), variant]:
            return record["items"], 0
        return insert(record["items"], item, 8 if name in TABLES else 9,
                      self.maximum(item), name in TABLES)

    def next_slot(self, slots, item):
        maximum = self.maximum(item)
        for slot, existing in enumerate(slots):
            if existing and not stack_equal(existing, item):
                continue
            count = existing["count"] if existing else 0
            take = min(item["count"], maximum - count)
            if take > 0:
                return slot, dict(existing or item, count=count + take), take

    def fits(self, dim, pos, stacks):
        name = self._name(dim, pos)
        if self.is_native(name):
            snapshot = self.native(dim, pos)
            if not snapshot:
                return False
            slots = snapshot[1]
            for stack in stacks:
                rest = dict(stack)
                while rest["count"]:
                    plan = self.next_slot(slots, rest)
                    if not plan:
                        return False
                    slot, slots_after, take = plan
                    slots[slot] = slots_after
                    rest["count"] -= take
            return True
        if not self.is_machine(name):
            return False
        record = self._inventory.get(dim, pos)
        for stack in stacks:
            record["items"], take = self.accept(record, name, stack)
            if take != stack["count"]:
                return False
            if name in SIMPLE_FORMS:
                record["simple_first"] = True
        return True

    def exchange(self, dim, pos, native_pos, snapshot, slot, after, record, receipt):
        name, items = snapshot
        receipt.update(native=list(native_pos), name=name, slot=slot, before=items[slot], after=after)
        record["transfer"] = receipt
        record["logistics"] = True
        if not self._inventory.write(dim, pos, record):
            return False
        current = self.native(dim, native_pos)
        if current != snapshot:
            self.transfer.recover(dim, pos, False)
            return False
        component = self._factory.CreateItem(self._level)
        success = component.SpawnItemToContainer(after or {}, slot, native_pos, dim)
        applied = True if success else None
        if not success:
            current = self.native(dim, native_pos)
            if current == snapshot:
                applied = False
        self.transfer.recover(dim, pos, applied)
        return applied is True

    @staticmethod
    def debit(record, name, index, take):
        record["items"][index]["count"] -= take
        if index == 0 and record["items"][index]["count"] == 0 and name in SIMPLE_FORMS:
            record["simple_first"] = False
        record["items"] = [item for item in record["items"] if item["count"]]
