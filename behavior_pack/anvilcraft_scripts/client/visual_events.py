# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""同步磁铁通电状态，并按实际朝向选择原仓库溜槽模型。"""

from collections import OrderedDict

from anvilcraft_scripts.common.industry import ACTIVE_MODELS, WIRE
from anvilcraft_scripts.common.logistics import CHUTE, OVERFLOW, PORT_FACES
from anvilcraft_scripts.common.magnets import MAGNETS, REQUEST_EVENT, STATE_EVENT


class VisualEvents(object):
    """在模型初始化后设置变量，并限量检查视野内方块的方向变化。"""

    def __init__(self, api):
        self._api = api
        self._factory = api.GetEngineCompFactory()
        self._level = api.GetLevelId()
        self._loaded = OrderedDict()
        self._tick = 0
        self._lit = {}
        self._ports = {}

    def listen(self, system):
        self._system = system
        for event, callback in (("ModBlockEntityLoadedClientEvent", self._load),
                                ("ModBlockEntityRemoveClientEvent", self._remove),
                                ("OnScriptTickClient", self._advance)):
            system.ListenForEvent(self._api.GetEngineNamespace(), self._api.GetEngineSystemName(),
                                  event, self, callback)
        system.ListenForEvent("AnvilCraft", "Impact", STATE_EVENT, self, self._state)

    def _key(self, args):
        return args["dimensionId"], (args["posX"], args["posY"], args["posZ"])

    def _load(self, args):
        if args["blockName"] in (CHUTE, OVERFLOW, WIRE) or args["blockName"] in MAGNETS + ACTIVE_MODELS:
            key = self._key(args)
            self._ports.pop(key, None)
            self._lit.pop(key, None)
            self._loaded[key] = None
            self._refresh(key)

    def _remove(self, args):
        key = self._key(args)
        self._loaded.pop(key, None)
        self._lit.pop(key, None)
        self._ports.pop(key, None)

    def _request(self, key):
        dim, pos = key
        if self._factory.CreateGame(self._level).GetCurrentDimension() != dim:
            return
        self._system.NotifyToServer(REQUEST_EVENT, {
            "dimensionId": dim, "pos": list(pos), "playerId": self._api.GetLocalPlayerId()})

    def _state(self, args):
        key = args["dimensionId"], tuple(args["pos"])
        if key in self._loaded:
            if "ports" in args:
                self._ports[key] = args["ports"]
                self._lit[key] = bool(args.get("lit"))
            else:
                self._lit[key] = bool(args["lit"])
            self._refresh(key)

    def _refresh(self, key):
        dim, pos = key
        if self._factory.CreateGame(self._level).GetCurrentDimension() != dim:
            return
        blocks = self._factory.CreateBlockInfo(self._level)
        current = blocks.GetBlock(pos)
        if current is None:
            return
        if current[0] in (OVERFLOW, WIRE):
            if key not in self._ports:
                self._request(key)
            elif current[1] in range(6):
                mask = self._ports[key]
                state = (current[1], mask, self._lit.get(key))
                if self._loaded[key] != state:
                    for index, face in enumerate(PORT_FACES[current[1]]):
                        value = float(bool(mask & (1 << face)))
                        if not blocks.SetBlockEntityMolangValue(pos, "variable.anvilcraft_port_%d" % index, value):
                            return
                    if current[0] == WIRE and not blocks.SetBlockEntityMolangValue(
                            pos, "variable.anvilcraft_lit", float(self._lit.get(key, False))):
                        return
                    self._loaded[key] = state
            return
        if current[0] in MAGNETS + ACTIVE_MODELS:
            if key not in self._lit:
                self._request(key)
            elif self._loaded[key] != self._lit[key]:
                if blocks.SetBlockEntityMolangValue(pos, "variable.anvilcraft_lit", float(self._lit[key])):
                    self._loaded[key] = self._lit[key]
            return
        if current[0] != CHUTE:
            self._loaded.pop(key, None)
            self._ports.pop(key, None)
            self._lit.pop(key, None)
            return
        down = current[1] == 0
        if self._loaded[key] != down:
            if blocks.SetBlockEntityMolangValue(pos, "variable.anvilcraft_down", float(down)):
                self._loaded[key] = down

    def _advance(self):
        self._tick += 1
        if self._tick % 15 or not self._loaded:
            return
        for _ in range(min(16, len(self._loaded))):
            key, previous = self._loaded.popitem(last=False)
            self._loaded[key] = previous
            self._refresh(key)
