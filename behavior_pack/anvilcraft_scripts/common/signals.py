# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""红石脉冲相位、数量阈值和过滤器匹配。"""

import json
from anvilcraft_scripts.common.drop_recipes import item_name
from anvilcraft_scripts.common.industry import FILTER


def pulse(data, config, high):
    mode = config.get("mode", 0)
    previous = bool(data["high"])
    data["high"] = high
    phase, left = data["phase"] or 0, data["left"] or 0
    if mode == 2 and high:
        phase, left = 0, 0
    ended = phase == 2 and left == 1
    if phase and left:
        left -= 1
        if not left:
            phase = 2 if phase == 1 else 0
            left = config.get("duration", 2) if phase else 0
    start = (high and not previous, previous and not high, not high)[mode]
    if not phase and start and not (ended and mode == 2 and config.get("delay") == 0):
        phase, left = 1, config.get("delay", 2)
        if not left:
            phase, left = 2, config.get("duration", 2)
    if phase == 2 and not left:
        left = 1
    data["phase"], data["left"] = phase, left
    return 15 if (phase == 2) != bool(config.get("invert")) else 0


def strength(count, threshold):
    return 0 if count < threshold else min(15, 1 + (count - threshold) * 14 // (63 * threshold))


def content(item):
    extra = item.get("extraId", "")
    if not isinstance(extra, basestring) or not extra.startswith("acf:"):
        return {}
    try:
        value = json.loads(extra[4:])
    except ValueError:
        return {}
    if not isinstance(value, dict):
        return {}
    entries = value.get("entries", [])
    if not isinstance(entries, list) or len(entries) > 18 or any(
            not isinstance(row, list) or len(row) != 6 or not isinstance(row[0], basestring) for row in entries):
        return {}
    return value


def sample(item):
    return [item_name(item), item.get("newAuxValue", item.get("auxValue", 0)),
            item.get("extraId", ""), item.get("userData", {}), item.get("durability"), item.get("enchantData", [])]


def matches(rule, stack):
    if item_name(rule) != FILTER:
        return item_name(rule) == item_name(stack)
    config = content(rule)
    key = sample(stack)
    found = any((entry == key if config.get("precise") else entry[:1] == key[:1])
                for entry in config.get("entries", []) if isinstance(entry, list))
    return found != bool(config.get("deny"))


def detector(stacks, config):
    tests = config.get("samples", [])
    levels = [strength(sum(s["count"] for s in stacks if matches(rule, s)), max(1, rule["count"]))
              for rule in tests]
    if not levels:
        level = strength(sum(s["count"] for s in stacks), 1)
    elif config.get("all"):
        level = min(levels)
    else:
        level = min([v for v in levels if v] or [0])
    return (level, 0 if level else 15, 15 - level)[config.get("output", 0)]


def edit_filter(item, key, value):
    config = content(item)
    entries = config.setdefault("entries", [])
    if key == "remove":
        entries.pop(value)
    elif key == "add":
        if len(entries) < 18:
            entries.append(value)
    else:
        config[key] = not config.get(key)
    return dict(item, extraId="acf:" + json.dumps(config, separators=(",", ":")))
