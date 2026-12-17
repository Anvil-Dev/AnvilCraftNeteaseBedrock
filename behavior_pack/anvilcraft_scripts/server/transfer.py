# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""在修改外部库存或实体前保存凭据，按已确认的结果结算一次。"""


class ItemTransfer(object):
    def __init__(self, drops, log):
        self._drops = drops
        self._inventory = drops.inventory
        self._log = log
        self._reported = set()
        self._decisions = {}

    def capture(self, dim, pos, record, drop, area, source, tick, contents, take, simple=False):
        rest = dict(drop.item, count=drop.item["count"] - take)
        record["transfer"] = dict(op="capture", point=list(drop.pos), result=contents,
                                  reserved=[drop.item], change=[rest] if rest["count"] else [], simple=simple)
        if not self._inventory.write(dim, pos, record):
            return False
        taken = self._drops.take(drop, area, dim, source, tick)
        return self.recover(dim, pos, taken) and taken

    def outcome(self, dim, pos, receipt):
        return receipt.get("outcome", self._decisions.get((dim, pos)))

    def recover(self, dim, pos, applied=None):
        record = self._inventory.get(dim, pos)
        receipt = record.get("transfer")
        if not receipt:
            return True
        key = (dim, pos)
        if applied is None:
            applied = self.outcome(dim, pos, receipt)
        # 目标可能已被其他玩家拆装，不能从当前方块推断上次写入的结果。
        if applied is None:
            if key not in self._reported:
                self._log.error("[AnvilCraft] transfer needs reconciliation dim=%s pos=%s receipt=%r",
                                dim, pos, receipt)
                self._reported.add(key)
            return False
        self._decisions[key] = applied
        if "outcome" not in receipt:
            receipt["outcome"] = applied
            if not self._inventory.write(dim, pos, record):
                return False
        if applied and receipt["op"] in ("pull", "capture"):
            record["items"] = receipt["result"]
            if receipt.get("simple"):
                record["simple_first"] = True
        elif not applied and receipt["op"] in ("push", "place"):
            record["items"] = receipt["original"]
            if "simple_first" in receipt:
                record["simple_first"] = receipt["simple_first"]
        del record["transfer"]
        if applied and receipt["op"] == "place" and receipt.get("bucket"):
            empty = dict(newItemName="minecraft:bucket", newAuxValue=0, count=1)
            saved = self._drops.commit(dim, pos, record, [(tuple(receipt["point"]), empty)])
        elif applied and receipt["op"] == "capture":
            saved = self._drops.commit(dim, pos, record, [(tuple(receipt["point"]), stack)
                                                         for stack in receipt["change"]])
        elif not applied and receipt["op"] == "withdraw":
            saved = self._drops.commit(dim, pos, record, [(tuple(receipt["point"]), receipt["reserved"][0])])
        else:
            saved = self._inventory.write(dim, pos, record)
        if saved:
            self._decisions.pop(key, None)
            self._reported.discard(key)
        return saved
