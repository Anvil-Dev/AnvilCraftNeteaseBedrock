# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""将网易合成和切石配方解析为每一批的原料与产物，支持标签和同物异形。"""

from anvilcraft_scripts.common.drop_recipes import item_name


def aux(item):
    return item.get("newAuxValue", item.get("auxValue", 0))


def ingredient_matches(rule, stack, tags):
    if isinstance(rule, basestring):
        rule = {"item": rule}
    if not isinstance(rule, dict):
        return False
    if "tag" in rule:
        return rule["tag"] in tags(stack)
    options = rule.get("item", rule.get("name"))
    if isinstance(options, basestring):
        options = [options]
    return (item_name(stack) in (options or ()) and rule.get("data", -1) in (-1, 32767, aux(stack)))


def grid_rules(pattern, key, layout, tags):
    """将九格样板裁去空白边缘，允许镜像的有序配方。"""
    occupied = [i for i, entry in enumerate(layout) if entry]
    if not occupied:
        return
    top, bottom = min(occupied) // 3, max(occupied) // 3
    left, right = min(i % 3 for i in occupied), max(i % 3 for i in occupied)
    if len(pattern) != bottom - top + 1 or any(len(line) != right - left + 1 for line in pattern):
        return
    for mirrored in (False, True):
        rules = []
        for y, line in enumerate(pattern):
            for x, ch in enumerate(line[::-1] if mirrored else line):
                sample = layout[(top + y) * 3 + left + x]
                if ch == " " and not sample:
                    continue
                if not sample or ch == " " or not ingredient_matches(key[ch], sample, tags):
                    break
                rules.append({"item": item_name(sample), "data": aux(sample)})
            else:
                continue
            break
        else:
            return rules


def recipe_plan(raw, stacks, tags, cutter=False, layout=None):
    recipe = raw.get("minecraft:recipe_shaped", raw.get("minecraft:recipe_shapeless", raw))
    output = recipe.get("result", recipe.get("output"))
    if not output or not stacks:
        return
    if not isinstance(output, list):
        output = [output]
    rules = recipe.get("ingredients", recipe.get("input", []))
    pattern = recipe.get("pattern")
    if pattern:
        key = recipe.get("key", {})
        if any(ch != " " and ch not in key for row in pattern for ch in row):
            return
        rules = [key[ch] for row in pattern for ch in row if ch != " "]
        if layout:
            rules = grid_rules(pattern, key, layout, tags)
            if not rules:
                return
    if layout and not pattern:
        samples = [dict(row, count=1) for row in layout if row]
        if not samples or not recipe_plan(raw, samples, tags, cutter):
            return
    if not isinstance(rules, list):
        rules = [rules]
    if not rules or len(rules) > 9 or cutter and len(rules) != 1:
        return
    # 同类原料可由一个物流堆叠供给多个格子，先分配候选最少的原料。
    demands = []
    for rule in rules:
        indices = [i for i, stack in enumerate(stacks) if ingredient_matches(rule, stack, tags)]
        count = rule.get("count", 1) if isinstance(rule, dict) else 1
        if not indices or not 1 <= count <= 64:
            return
        demands.append((indices, count))
    if set(i for indices, _ in demands for i in indices) != set(range(len(stacks))):
        return
    demands.sort(key=lambda pair: len(pair[0]))
    # 二分整批次数。候选冲突时回溯并缓存失败状态，最多九个配方格。
    def allocate(times):
        used = [0] * len(stacks)
        rejected = set()

        def assign(depth):
            if depth == len(demands):
                return True
            state = depth, tuple(used)
            if state in rejected:
                return False
            indices, count = demands[depth]
            for index in indices:
                if (used[index] + count) * times > stacks[index]["count"]:
                    continue
                used[index] += count
                if assign(depth + 1):
                    return True
                used[index] -= count
            rejected.add(state)
            return False

        return used if assign(0) else None

    times, uses = 0, None
    bound = max(item["count"] for item in stacks)
    while times < bound:
        candidate = (times + bound + 1) // 2
        allocation = allocate(candidate)
        if allocation is None:
            bound = candidate - 1
        else:
            times, uses = candidate, allocation
    if not uses:
        return
    result = []
    for row in output:
        if isinstance(row, basestring):
            row = {"item": row}
        if not isinstance(row, dict) or not isinstance(row.get("item"), basestring) or row.get("count", 1) <= 0:
            return
        result.append(dict(newItemName=row["item"], newAuxValue=row.get("data", 0), count=row.get("count", 1) * times))
    for stack, count in zip(stacks, uses):
        if count and item_name(stack) in ("minecraft:milk_bucket", "minecraft:water_bucket", "minecraft:lava_bucket"):
            result.append(dict(newItemName="minecraft:bucket", count=count * times, newAuxValue=0))
        if count and item_name(stack) == "minecraft:honey_bottle":
            result.append(dict(newItemName="minecraft:glass_bottle", count=count * times, newAuxValue=0))
    return [n * times for n in uses], result
