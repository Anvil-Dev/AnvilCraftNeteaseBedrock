# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""保存机器物品与设置，方块替换和拆除期间仍可取回完整物品数据。"""

from copy import deepcopy

from anvilcraft_scripts.common.drop_recipes import item_name


def cell_key(dim, pos):
    return "%d:%d:%d:%d" % ((dim,) + tuple(pos))


def stack_equal(left, right):
    a, b = dict(left), dict(right)
    a.pop("count", None)
    b.pop("count", None)
    return a == b


def insert(items, item, slots, maximum, same_item_limit=False):
    """返回新库存和实际接收数量，附加数据不同的物品分别占槽。"""
    result = deepcopy(items)
    available = item["count"]
    if same_item_limit:
        available = min(available, max(0, maximum - sum(
            row["count"] for row in result if item_name(row) == item_name(item))))
    remaining = available
    for row in result:
        if stack_equal(row, item):
            take = min(remaining, max(0, maximum - row["count"]))
            row["count"] += take
            remaining -= take
    while remaining and len(result) < slots:
        row = deepcopy(item)
        row["count"] = min(remaining, maximum)
        result.append(row)
        remaining -= row["count"]
    return result, available - remaining


class Inventories(object):
    """以世界扩展数据为库存来源，保存失败时保留此前记录。"""

    KEY = "anvilcraft:machine_inventories_v1"

    def __init__(self, factory, level, log, key=None):
        self._factory, self._level, self._log = factory, level, log
        self._key = key or self.KEY
        self._store = None
        self._records = {}
        self._pages = {}
        self._versions = None
        self._keys = None
        self.outbox = []
        self._cursors = {}
        self._saving = False

    def load(self):
        if self._store is None:
            self._store = self._factory.CreateExtraData(self._level)
            data = dict(self._store.GetExtraData(self._key) or {})
            versions = data.pop("pages", None)
            pages = {}
            records = {}
            for page, version in (versions or {}).iteritems():
                key = self._page_key(page, version)
                values = self._store.GetExtraData(key)
                if not isinstance(values, dict):
                    self._store = None
                    raise ValueError("missing inventory page: " + key)
                pages[page] = values
                records.update(values)
            self.outbox = data.pop("outbox", [])
            self._records = records if versions is not None else data
            self._pages, self._versions = pages, versions

    def _page_key(self, page, version):
        return "%s_%s_%d" % (self._key, page, version)

    def _save_pages(self, changes, pending):
        # 只改写受影响页的备用副本。最后一次索引写入同时切换转出页、转入页和发放清单。
        versions = dict(self._versions or {})
        if self._versions is None:
            initial = dict(self._records)
            initial.update(changes)
            changes = initial
        staged = {}
        for key, value in changes.iteritems():
            dim, x, y, z = (int(part) for part in key.split(":"))
            page = str((dim * 7 + x * 31 + y * 17 + z * 13) % 64)
            if page not in staged:
                staged[page] = dict(self._pages.get(page, {}))
            if value is None:
                staged[page].pop(key, None)
            else:
                staged[page][key] = value
        for page, values in staged.iteritems():
            if not values:
                versions.pop(page, None)
                continue
            version = 1 - versions.get(page, 1)
            if not self._store.SetExtraData(self._page_key(page, version), values, True):
                self._log.error("[AnvilCraft] could not save inventory page=%s", page)
                return False
            versions[page] = version
        if not self._store.SetExtraData(self._key, {"pages": versions, "outbox": pending}, True):
            self._log.error("[AnvilCraft] could not switch inventory pages")
            return False
        self._versions = versions
        self._pages.update(staged)
        return True

    def get(self, dim, pos):
        self.load()
        return deepcopy(self._records.get(cell_key(dim, pos), {"items": []}))

    def scan(self, limit, channel="all"):
        self.load()
        if self._keys is None:
            self._keys = sorted(self._records)
        keys = self._keys
        if not keys:
            return []
        result = []
        cursor = self._cursors.get(channel, 0)
        for _ in range(min(limit, len(keys))):
            cursor %= len(keys)
            key = keys[cursor]
            cursor += 1
            values = [int(part) for part in key.split(":")]
            result.append((values[0], tuple(values[1:]), deepcopy(self._records[key])))
        self._cursors[channel] = cursor
        return result

    def write(self, dim, pos, record):
        return self.change([(dim, pos, record)])

    def change(self, updates, outbox=None):
        """将扣料与已确定的产物一同提交，待发物品独立于原机器的生命周期。"""
        self.load()
        if self._saving:
            self._log.warning("[AnvilCraft] deferred reentrant inventory save key=%s", self._key)
            return False
        changes = {cell_key(dim, pos): deepcopy(record) for dim, pos, record in updates}
        pending = self.outbox if outbox is None else deepcopy(outbox)
        self._saving = True
        try:
            size = len(self._records) + sum((value is not None) - (key in self._records)
                                            for key, value in changes.iteritems())
            if self._versions is not None or (self._key == self.KEY and size > 64):
                if not self._save_pages(changes, pending):
                    return False
            else:
                # 小存档和独立的磁铁、形态凭据保留原格式，仅复制改动记录。
                payload = dict(self._records)
                for key, value in changes.iteritems():
                    if value is None:
                        payload.pop(key, None)
                    else:
                        payload[key] = value
                if pending:
                    payload["outbox"] = pending
                if not self._store.SetExtraData(self._key, payload, True):
                    self._log.error("[AnvilCraft] could not save machine inventories key=%s", self._key)
                    return False
            for key, value in changes.iteritems():
                if value is None:
                    self._records.pop(key, None)
                    self._keys = None
                else:
                    if key not in self._records:
                        self._keys = None
                    self._records[key] = value
            self.outbox = pending
            return True
        finally:
            self._saving = False
